"""
Tanger Med Live Radar - Etape 4 : Charger Silver dans PostgreSQL
- Cree la table silver_positions si elle n'existe pas.
- Lit data/silver/date=*/hour=*/silver.jsonl et insere chaque ligne.
- IDEMPOTENT : event_id est la cle primaire, ON CONFLICT DO NOTHING.
  On peut relancer le script (ou backfiller une heure) sans creer de doublons.

Prerequis : docker compose up -d  (a la racine du projet)
Installation : pip install psycopg2-binary
Lancement    : python consumer/load_silver.py
"""
import glob
import json
import os
import sys

try:
    import psycopg2
except ImportError:
    print("Module 'psycopg2' manquant. Lance : pip install psycopg2-binary")
    sys.exit(1)

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SILVER_GLOB = os.path.join(ROOT, "data", "silver", "date=*", "hour=*", "silver.jsonl")

DB = dict(host="localhost", port=5433, dbname="tanger_med", user="radar", password="radar")

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS silver_positions (
    event_id    TEXT PRIMARY KEY,
    event_time  TIMESTAMPTZ,
    source      TEXT,
    mmsi        BIGINT,
    msg_type    TEXT,
    lat         DOUBLE PRECISION,
    lon         DOUBLE PRECISION,
    sog_knots   DOUBLE PRECISION,
    cog_deg     DOUBLE PRECISION,
    heading_deg INTEGER,
    nav_status  INTEGER
);
"""

INSERT = """
INSERT INTO silver_positions
    (event_id, event_time, source, mmsi, msg_type, lat, lon, sog_knots, cog_deg, heading_deg, nav_status)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (event_id) DO NOTHING;
"""


def main():
    files = sorted(glob.glob(SILVER_GLOB))
    if not files:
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
        conn = psycopg2.connect(**DB)
    except Exception as e:
        print("Connexion PostgreSQL impossible. Verifie que Docker tourne et que")
        print("'docker compose up -d' a ete lance a la racine du projet.")
        print("Erreur :", e)
        return

    with conn:
        with conn.cursor() as cur:
            cur.execute(CREATE_TABLE)
            inserted_before = None
            cur.execute("SELECT count(*) FROM silver_positions;")
            inserted_before = cur.fetchone()[0]
            for r in rows:
                cur.execute(INSERT, (
                    r.get("event_id"), r.get("event_time"), r.get("source"),
                    r.get("mmsi"), r.get("msg_type"), r.get("lat"), r.get("lon"),
                    r.get("sog_knots"), r.get("cog_deg"), r.get("heading_deg"),
                    r.get("nav_status"),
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
    conn.close()

    print("=" * 60)
    print(f"Nouvelles lignes inserees : {total - inserted_before}")
    print(f"Total en base             : {total}")
    print(f"Bateaux distincts (MMSI)  : {vessels}")
    print("Top 5 bateaux (positions) :")
    for mmsi, n in top:
        print(f"  - {mmsi} : {n} positions")


if __name__ == "__main__":
    main()
