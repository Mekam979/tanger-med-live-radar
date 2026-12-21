"""
Tanger Med Live Radar - Etape 3 : Validation Bronze -> Silver / Quarantaine
Lit le contrat dynamique (contracts/contract.yaml) : AUCUNE regle en dur ici.
- Evenement conforme  -> data/silver/date=.../hour=.../silver.jsonl (aplatis, noms Silver)
- Evenement non conforme -> data/quarantine/date=.../hour=.../quarantine.jsonl (+ raisons)
- Doublons (meme id) -> quarantaine, raison "duplicate_id"

Installation : pip install pyyaml
Lancement    : python consumer/validate.py
Partition    : python consumer/validate.py --date YYYY-MM-DD --hour HH
"""
import glob
import json
import os
import sys
from collections import Counter

if __package__:
    from .partition import parse_partition_args, partition_glob
else:
    from partition import parse_partition_args, partition_glob

try:
    import yaml
except ImportError:
    print("Module 'yaml' manquant. Lance : pip install pyyaml")
    sys.exit(1)

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CONTRACT_PATH = os.path.join(ROOT, "contracts", "contract.yaml")
BRONZE_DIR = os.path.join(ROOT, "data", "bronze")
BRONZE_GLOB = partition_glob(BRONZE_DIR, "events.jsonl", None)
SILVER_DIR = os.path.join(ROOT, "data", "silver")
QUAR_DIR = os.path.join(ROOT, "data", "quarantine")

# Conteneur declare dans le contrat en plus des champs d'enveloppe
EXTRA_ROOT_KEYS = {"message"}


def type_ok(value, type_name):
    if type_name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if type_name == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if type_name == "string":
        return isinstance(value, str)
    if type_name == "boolean":
        return isinstance(value, bool)
    if type_name == "list":
        return isinstance(value, list)
    if type_name == "timestamp":
        return isinstance(value, str) and "T" in value
    return True


def rule_ok(rule, field_name, value):
    """Evalue une regle simple du contrat, ex. '-90 <= lat <= 90' ou 'Valid == true'."""
    expr = rule.replace("true", "True").replace("false", "False")
    try:
        return bool(eval(expr, {"__builtins__": {}}, {field_name: value}))
    except Exception:
        return False


def check_fields(record, field_defs, scope, reasons):
    """Verifie presence, type et regles pour un niveau (enveloppe ou message)."""
    declared = {f["name"] for f in field_defs}
    for key in record.keys():
        if key not in declared and not (scope == "envelope" and key in EXTRA_ROOT_KEYS):
            reasons.append(f"unknown_field:{scope}.{key}")
    for f in field_defs:
        name = f["name"]
        if name not in record:
            if f.get("required"):
                reasons.append(f"missing_required:{scope}.{name}")
            continue
        value = record[name]
        if not type_ok(value, f["type"]):
            reasons.append(f"wrong_type:{scope}.{name} expected {f['type']}")
            continue
        if "allowed" in f and value not in f["allowed"]:
            reasons.append(f"value_not_allowed:{scope}.{name}={value}")
        if "rule" in f and not rule_ok(f["rule"], name, value):
            reasons.append(f"rule_violation:{scope}.{name}={value} ({f['rule']})")


def to_silver(event, contract):
    """Aplatit un evenement valide avec les noms Silver du contrat."""
    msg = event.get("message") or {}
    heading = msg.get("TrueHeading")
    if heading == 511:  # piege AIS : 511 = non disponible
        heading = None
    silver = {
        "event_id": event.get("id"),
        "event_time": event.get("time"),
        "source": event.get("source"),
        "ingestion_source": event.get("ingestion_source", "live"),
        "mmsi": event.get("mmsi"),
        "msg_type": event.get("msg_type"),
        "lat": event.get("lat"),
        "lon": event.get("lon"),
        "sog_knots": msg.get("Sog"),
        "cog_deg": msg.get("Cog"),
        "heading_deg": heading,
        "nav_status": msg.get("NavigationalStatus"),
        "contract_version": contract["version"],
    }
    core_fields = set(silver)
    contract_fields = {}
    for scope, record in (
        ("envelope", event),
        ("message_position", msg),
    ):
        for field in contract.get(scope, []):
            source_name = field["name"]
            silver_name = field.get("silver_name")
            if (
                silver_name
                and silver_name not in core_fields
                and source_name in record
            ):
                contract_fields[silver_name] = record[source_name]
    silver["contract_fields"] = contract_fields
    return silver


def main(partition=None):
    with open(CONTRACT_PATH, encoding="utf-8") as f:
        contract = yaml.safe_load(f)
    print(f"Contrat charge : version {contract['version']} ({CONTRACT_PATH})")

    bronze_glob = (
        partition_glob(BRONZE_DIR, "events.jsonl", partition)
        if partition
        else BRONZE_GLOB
    )
    files = sorted(glob.glob(bronze_glob))
    if not files:
        if partition:
            print(f"Aucun fichier Bronze trouve pour {partition.date} heure {partition.hour}.")
        else:
            print("Aucun fichier Bronze trouve. Lance d'abord consumer/ais_consumer.py")
        return

    seen_ids = set()
    counters = Counter()
    reason_counter = Counter()

    for path in files:
        # partition date=/hour= reprise du chemin Bronze
        parts = [p for p in path.split(os.sep) if p.startswith("date=") or p.startswith("hour=")]
        silver_path = os.path.join(SILVER_DIR, *parts, "silver.jsonl")
        quar_path = os.path.join(QUAR_DIR, *parts, "quarantine.jsonl")
        os.makedirs(os.path.dirname(silver_path), exist_ok=True)
        os.makedirs(os.path.dirname(quar_path), exist_ok=True)

        with open(path, encoding="utf-8") as f_in, \
             open(silver_path, "w", encoding="utf-8") as f_silver, \
             open(quar_path, "w", encoding="utf-8") as f_quar:
            for line in f_in:
                line = line.strip()
                if not line:
                    continue
                counters["total"] += 1
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    counters["quarantine"] += 1
                    reason_counter["invalid_json"] += 1
                    f_quar.write(json.dumps({"raw": line, "_reasons": ["invalid_json"]}) + "\n")
                    continue

                reasons = []
                event_id = event.get("id")
                if event_id is not None:
                    if event_id in seen_ids:
                        reasons.append("duplicate_id")
                    seen_ids.add(event_id)

                check_fields(event, contract["envelope"], "envelope", reasons)
                if event.get("msg_type") == "PositionReport":
                    msg = event.get("message")
                    if not isinstance(msg, dict):
                        reasons.append("missing_required:message")
                    else:
                        check_fields(msg, contract["message_position"], "message", reasons)

                if reasons:
                    counters["quarantine"] += 1
                    for r in reasons:
                        reason_counter[r.split(":")[0] + (":" + r.split(":")[1].split("=")[0] if ":" in r else "")] += 1
                    out = dict(event)
                    out["_reasons"] = reasons
                    out["_contract_version"] = contract["version"]
                    f_quar.write(json.dumps(out, ensure_ascii=False) + "\n")
                else:
                    counters["silver"] += 1
                    f_silver.write(
                        json.dumps(
                            to_silver(event, contract),
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

    print("=" * 60)
    print(f"TOTAL Bronze lus     : {counters['total']}")
    print(f"Silver (valides)     : {counters['silver']}")
    print(f"Quarantaine (rejetes): {counters['quarantine']}")
    if reason_counter:
        print("Raisons de quarantaine :")
        for reason, n in reason_counter.most_common():
            print(f"  - {reason} : {n}")
    print(f"Sorties : {SILVER_DIR}  |  {QUAR_DIR}")


if __name__ == "__main__":
    main(parse_partition_args())
