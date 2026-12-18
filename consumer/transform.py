"""
Tanger Med Live Radar - Etape 5 : Transformations metier
Lit silver_positions (PostgreSQL), calcule pour chaque position :
  - speed_kmh          = sog_knots * facteur du contrat
  - distance_port_km   = distance haversine jusqu'au port de reference du contrat
  - zone_status        = labels et seuils du contrat
Ecrit le resultat dans silver_enriched.
REPROCESSING : ON CONFLICT DO UPDATE -> si une regle change, relancer le
script recalcule les positions Silver enrichies.

Prerequis : docker compose up -d  +  load_silver.py deja lance
Lancement : python consumer/transform.py
Partition : python consumer/transform.py --date YYYY-MM-DD --hour HH
"""
import glob
import json
import math
import os
import sys
from collections import Counter
from dataclasses import dataclass

if __package__:
    from .db_config import connect
    from .partition import parse_partition_args, partition_glob
else:
    from db_config import connect
    from partition import parse_partition_args, partition_glob

try:
    import psycopg2  # noqa: F401
except ImportError:
    print("Module 'psycopg2' manquant. Lance : pip install psycopg2-binary")
    sys.exit(1)

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SILVER_DIR = os.path.join(ROOT, "data", "silver")
SILVER_GLOB = partition_glob(SILVER_DIR, "silver.jsonl", None)
CONTRACT_PATH = os.path.join(ROOT, "contracts", "contract.yaml")
PORT_LAT, PORT_LON = 35.895, -5.502  # Tanger Med (voir contract.yaml : port_reference)
EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True)
class TransformRules:
    port_lat: float = PORT_LAT
    port_lon: float = PORT_LON
    speed_kmh_factor: float = 1.852
    earth_radius_km: float = EARTH_RADIUS_KM
    au_port_label: str = "AU_PORT"
    moored_nav_status: int = 5
    au_port_max_distance_km: float = 2.5
    au_port_max_speed_knots: float = 1
    mouillage_label: str = "MOUILLAGE"
    anchored_nav_status: int = 1
    mouillage_max_speed_knots: float = 1
    transit_label: str = "TRANSIT"
    transit_min_speed_knots: float = 5
    approach_label: str = "APPROCHE"


DEFAULT_RULES = TransformRules()

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS silver_enriched (
    event_id         TEXT PRIMARY KEY,
    event_time       TIMESTAMPTZ,
    mmsi             BIGINT,
    lat              DOUBLE PRECISION,
    lon              DOUBLE PRECISION,
    sog_knots        DOUBLE PRECISION,
    speed_kmh        DOUBLE PRECISION,
    distance_port_km DOUBLE PRECISION,
    nav_status       INTEGER,
    zone_status      TEXT
);
"""

UPSERT = """
INSERT INTO silver_enriched
    (event_id, event_time, mmsi, lat, lon, sog_knots, speed_kmh, distance_port_km, nav_status, zone_status)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (event_id) DO UPDATE SET
    speed_kmh = EXCLUDED.speed_kmh,
    distance_port_km = EXCLUDED.distance_port_km,
    zone_status = EXCLUDED.zone_status;
"""


def load_transform_rules(contract_path=CONTRACT_PATH):
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("Module 'yaml' manquant. Lance : pip install pyyaml") from exc

    with open(contract_path, encoding="utf-8") as contract_file:
        contract = yaml.safe_load(contract_file)

    transformations = contract.get("transformations", {})
    speed_config = transformations.get("speed_kmh", {})
    distance_config = transformations.get("distance_to_port_km", {})
    zone_config = transformations.get("zone_status", {})
    port_config = contract.get("port_reference", {})
    au_port = zone_config.get("au_port", {})
    mouillage = zone_config.get("mouillage", {})
    transit = zone_config.get("transit", {})

    def number(mapping, key, path):
        value = mapping.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Contract value {path}.{key} must be numeric.")
        return float(value)

    def integer(mapping, key, path):
        value = mapping.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"Contract value {path}.{key} must be an integer.")
        return value

    def label(mapping, key, path):
        value = mapping.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"Contract value {path}.{key} must be a non-empty string.")
        return value

    if distance_config.get("method") != "haversine":
        raise ValueError(
            "Contract transformations.distance_to_port_km.method must be 'haversine'."
        )

    return TransformRules(
        port_lat=number(port_config, "lat", "port_reference"),
        port_lon=number(port_config, "lon", "port_reference"),
        speed_kmh_factor=number(speed_config, "factor", "transformations.speed_kmh"),
        earth_radius_km=number(
            distance_config, "earth_radius_km", "transformations.distance_to_port_km"
        ),
        au_port_label=label(
            au_port, "label", "transformations.zone_status.au_port"
        ),
        moored_nav_status=integer(
            au_port, "moored_nav_status", "transformations.zone_status.au_port"
        ),
        au_port_max_distance_km=number(
            au_port, "max_distance_km", "transformations.zone_status.au_port"
        ),
        au_port_max_speed_knots=number(
            au_port, "max_speed_knots", "transformations.zone_status.au_port"
        ),
        mouillage_label=label(
            mouillage, "label", "transformations.zone_status.mouillage"
        ),
        anchored_nav_status=integer(
            mouillage, "anchored_nav_status", "transformations.zone_status.mouillage"
        ),
        mouillage_max_speed_knots=number(
            mouillage, "max_speed_knots", "transformations.zone_status.mouillage"
        ),
        transit_label=label(
            transit, "label", "transformations.zone_status.transit"
        ),
        transit_min_speed_knots=number(
            transit, "min_speed_knots", "transformations.zone_status.transit"
        ),
        approach_label=label(
            zone_config, "approach_label", "transformations.zone_status"
        ),
    )


def haversine_km(
    lat,
    lon,
    ref_lat=PORT_LAT,
    ref_lon=PORT_LON,
    earth_radius_km=EARTH_RADIUS_KM,
):
    dlat = math.radians(lat - ref_lat)
    dlon = math.radians(lon - ref_lon)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(ref_lat)) * math.cos(math.radians(lat)) * math.sin(dlon / 2) ** 2
    return 2 * earth_radius_km * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def classify(distance_km, sog_knots, nav_status, rules=DEFAULT_RULES):
    sog = sog_knots or 0
    if nav_status == rules.moored_nav_status or (
        distance_km <= rules.au_port_max_distance_km
        and sog < rules.au_port_max_speed_knots
    ):
        return rules.au_port_label
    if nav_status == rules.anchored_nav_status or sog < rules.mouillage_max_speed_knots:
        return rules.mouillage_label
    if sog >= rules.transit_min_speed_knots:
        return rules.transit_label
    return rules.approach_label


def enrich(row, rules=DEFAULT_RULES):
    """row = (event_id, event_time, mmsi, lat, lon, sog_knots, nav_status)"""
    event_id, event_time, mmsi, lat, lon, sog, nav = row
    dist = haversine_km(
        lat,
        lon,
        rules.port_lat,
        rules.port_lon,
        rules.earth_radius_km,
    )
    return (
        event_id, event_time, mmsi, lat, lon, sog,
        round((sog or 0) * rules.speed_kmh_factor, 2),
        round(dist, 3),
        nav,
        classify(dist, sog, nav, rules),
    )


def read_partition_event_ids(partition):
    silver_path = partition_glob(SILVER_DIR, "silver.jsonl", partition)
    files = sorted(glob.glob(silver_path))
    event_ids = []
    for path in files:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    event_id = json.loads(line).get("event_id")
                    if event_id is not None:
                        event_ids.append(event_id)
    return list(dict.fromkeys(event_ids))


def main(partition=None):
    rules = load_transform_rules()
    event_ids = read_partition_event_ids(partition) if partition else None
    if event_ids == []:
        print(
            f"Aucun evenement Silver a enrichir pour "
            f"{partition.date} heure {partition.hour}."
        )
        return

    try:
        conn = connect()
    except Exception as e:
        print("Connexion PostgreSQL impossible. 'docker compose up -d' est-il lance ?")
        print("Erreur :", e)
        return
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(CREATE_TABLE)
                select_sql = (
                    "SELECT event_id, event_time, mmsi, lat, lon, sog_knots, nav_status "
                    "FROM silver_positions"
                )
                if event_ids is None:
                    cur.execute(select_sql + ";")
                    rows = cur.fetchall()
                else:
                    cur.execute(select_sql + " WHERE event_id = ANY(%s);", (event_ids,))
                    rows = cur.fetchall()
                print(f"{len(rows)} positions Silver a enrichir.")
                statuses = Counter()
                for row in rows:
                    enriched = enrich(row, rules)
                    statuses[enriched[-1]] += 1
                    cur.execute(UPSERT, enriched)
                cur.execute("SELECT count(*) FROM silver_enriched;")
                total = cur.fetchone()[0]
    finally:
        conn.close()
    print("=" * 60)
    print(f"Total silver_enriched : {total}")
    print("Repartition par zone_status :")
    for status, n in statuses.most_common():
        print(f"  - {status} : {n}")


if __name__ == "__main__":
    main(parse_partition_args())
