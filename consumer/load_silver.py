"""
Tanger Med Live Radar - Etape 4 : Charger Silver dans PostgreSQL
- Cree la table silver_positions si elle n'existe pas.
- Lit data/silver/date=*/hour=*/silver.jsonl et insere chaque ligne.
- IDEMPOTENT : event_id est la cle primaire; ON CONFLICT actualise la provenance
  et les metadonnees du contrat. Un rechargement ne cree pas de doublons.

Prerequis : docker compose up -d  (a la racine du projet)
Installation : pip install psycopg2-binary
Lancement    : python consumer/load_silver.py
Partition    : python consumer/load_silver.py --date YYYY-MM-DD --hour HH
"""
import glob
import json
import os
import sys

if __package__:
    from .db_config import connect
    from .partition import parse_partition_args, partition_glob
else:
    from db_config import connect
    from partition import parse_partition_args, partition_glob

try:
    import psycopg2  # noqa: F401
    from psycopg2.extras import Json
except ImportError:
    print("Module 'psycopg2' manquant. Lance : pip install psycopg2-binary")
    sys.exit(1)

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SILVER_DIR = os.path.join(ROOT, "data", "silver")
SILVER_GLOB = partition_glob(SILVER_DIR, "silver.jsonl", None)

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS silver_positions (
    event_id    TEXT PRIMARY KEY,
    event_time  TIMESTAMPTZ,
    source      TEXT,
    ingestion_source TEXT NOT NULL DEFAULT 'live',
    mmsi        BIGINT,
    msg_type    TEXT,
    lat         DOUBLE PRECISION,
    lon         DOUBLE PRECISION,
    sog_knots   DOUBLE PRECISION,
    cog_deg     DOUBLE PRECISION,
    heading_deg INTEGER,
    nav_status  INTEGER,
    contract_version INTEGER,
    contract_fields JSONB NOT NULL DEFAULT '{}'::jsonb
);
"""

MIGRATE_TABLE_STATEMENTS = (
    "ALTER TABLE silver_positions "
    "ADD COLUMN IF NOT EXISTS contract_version INTEGER;",
    "ALTER TABLE silver_positions "
    "ADD COLUMN IF NOT EXISTS contract_fields JSONB NOT NULL DEFAULT '{}'::jsonb;",
    "ALTER TABLE silver_positions "
    "ADD COLUMN IF NOT EXISTS ingestion_source TEXT NOT NULL DEFAULT 'live';",
)

INSERT = """
INSERT INTO silver_positions
    (event_id, event_time, source, ingestion_source, mmsi, msg_type, lat, lon, sog_knots,
     cog_deg, heading_deg, nav_status, contract_version, contract_fields)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (event_id) DO UPDATE SET
    ingestion_source = EXCLUDED.ingestion_source,
    contract_version = EXCLUDED.contract_version,
    contract_fields = EXCLUDED.contract_fields;
"""


def main(partition=None):
    silver_glob = (
        partition_glob(SILVER_DIR, "silver.jsonl", partition)
        if partition
        else SILVER_GLOB
    )
    files = sorted(glob.glob(silver_glob))
    if not files:
        if partition:
            print(f"Aucun fichier Silver trouve pour {partition.date} heure {partition.hour}.")
        else:
            print("Aucun fichier Silver trouve. Lance d'abord consumer/validate.py")
        return
    rows = []
    for path in files:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    print(f"{len(rows)} lignes Silver a charger.")

    try:
        conn = connect()
    except Exception as e:
        print("Connexion PostgreSQL impossible. Verifie que Docker tourne et que")
        print("'docker compose up -d' a ete lance a la racine du projet.")
        print("Erreur :", e)
        return

    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(CREATE_TABLE)
                for statement in MIGRATE_TABLE_STATEMENTS:
                    cur.execute(statement)
                cur.execute("SELECT count(*) FROM silver_positions;")
                inserted_before = cur.fetchone()[0]
                for r in rows:
                    cur.execute(INSERT, (
                        r.get("event_id"), r.get("event_time"), r.get("source"),
                        r.get("ingestion_source", "live"),
                        r.get("mmsi"), r.get("msg_type"), r.get("lat"), r.get("lon"),
                        r.get("sog_knots"), r.get("cog_deg"), r.get("heading_deg"),
                        r.get("nav_status"), r.get("contract_version"),
                        Json(r.get("contract_fields") or {}),
                    ))
                cur.execute("SELECT count(*) FROM silver_positions;")
                total = cur.fetchone()[0]
                cur.execute("SELECT count(DISTINCT mmsi) FROM silver_positions;")
                vessels = cur.fetchone()[0]
                cur.execute("""
                    SELECT mmsi, count(*) AS positions
                    FROM silver_positions GROUP BY mmsi ORDER BY positions DESC LIMIT 5;
                """)
                top = cur.fetchall()
    finally:
        conn.close()

    print("=" * 60)
    print(f"Nouvelles lignes inserees : {total - inserted_before}")
    print(f"Total en base             : {total}")
    print(f"Bateaux distincts (MMSI)  : {vessels}")
    print("Top 5 bateaux (positions) :")
    for mmsi, n in top:
        print(f"  - {mmsi} : {n} positions")


if __name__ == "__main__":
    main(parse_partition_args())
