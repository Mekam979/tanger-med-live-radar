"""
Tanger Med Live Radar - Etape 6 : Couche Gold (agregations metier)
Source : silver_enriched (PostgreSQL). Produit 3 tables Gold :
  - gold_zone_summary    : positions et bateaux distincts par zone_status
  - gold_latest_position : derniere position connue de chaque bateau (vue radar)
  - gold_hourly_traffic  : trafic par heure (positions + bateaux distincts)
Strategie : FULL REFRESH a chaque run (DROP + CREATE AS).
  Simple et sur pour des agregats de cette taille ; c'est la strategie
  'full refresh' du reprocessing (voir etape 7).

Prerequis : transform.py deja lance
Lancement : python consumer/gold.py
Partition : python consumer/gold.py --date YYYY-MM-DD --hour HH
"""
import sys

if __package__:
    from .db_config import connect
    from .partition import parse_partition_args
else:
    from db_config import connect
    from partition import parse_partition_args

try:
    import psycopg2  # noqa: F401
except ImportError:
    print("Module 'psycopg2' manquant. Lance : pip install psycopg2-binary")
    sys.exit(1)

QUERIES = [
    ("gold_zone_summary", """
        DROP TABLE IF EXISTS gold_zone_summary;
        CREATE TABLE gold_zone_summary AS
        SELECT zone_status,
               count(*)            AS positions,
               count(DISTINCT mmsi) AS distinct_vessels
        FROM silver_enriched
        GROUP BY zone_status
        ORDER BY positions DESC;
    """),
    ("gold_latest_position", """
        DROP TABLE IF EXISTS gold_latest_position;
        CREATE TABLE gold_latest_position AS
        SELECT DISTINCT ON (mmsi)
               mmsi, event_time, lat, lon, speed_kmh, distance_port_km, zone_status
        FROM silver_enriched
        ORDER BY mmsi, event_time DESC;
    """),
    ("gold_hourly_traffic", """
        DROP TABLE IF EXISTS gold_hourly_traffic;
        CREATE TABLE gold_hourly_traffic AS
        SELECT date_trunc('hour', event_time) AS hour,
               count(*)            AS positions,
               count(DISTINCT mmsi) AS distinct_vessels
        FROM silver_enriched
        GROUP BY hour
        ORDER BY hour;
    """),
]


def main(partition=None):
    if partition:
        print(
            f"Partition {partition.date} heure {partition.hour} demandee; "
            "Gold est recalcule sur toute la table silver_enriched."
        )
    try:
        conn = connect()
    except Exception as e:
        print("Connexion PostgreSQL impossible. 'docker compose up -d' est-il lance ?")
        print("Erreur :", e)
        return
    try:
        with conn:
            with conn.cursor() as cur:
                for name, sql in QUERIES:
                    cur.execute(sql)
                    cur.execute(f"SELECT count(*) FROM {name};")
                    print(f"{name} : {cur.fetchone()[0]} lignes")
                print("=" * 60)
                print("gold_zone_summary :")
                cur.execute("SELECT zone_status, positions, distinct_vessels FROM gold_zone_summary;")
                for zone, pos, vessels in cur.fetchall():
                    print(f"  - {zone} : {pos} positions, {vessels} bateaux")
                cur.execute("SELECT count(*) FROM gold_latest_position;")
                print(f"Bateaux sur le radar (derniere position) : {cur.fetchone()[0]}")
    finally:
        conn.close()


if __name__ == "__main__":
    main(parse_partition_args())
