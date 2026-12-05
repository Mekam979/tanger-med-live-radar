"""
Tanger Med Live Radar - Etape 5 : Transformations metier
Lit silver_positions (PostgreSQL), calcule pour chaque position :
  - speed_kmh          = sog_knots * 1.852
  - distance_port_km   = distance haversine jusqu'a Tanger Med (35.895, -5.502)
  - zone_status        = AU_PORT / MOUILLAGE / APPROCHE / TRANSIT (regles ci-dessous)
Ecrit le resultat dans silver_enriched.
REPROCESSING : ON CONFLICT DO UPDATE -> si une regle change, on relance
le script et toutes les lignes sont recalculees proprement.

Regles de classification (simples, explicables, dans cet ordre) :
  1. nav_status = 5 (amarre) OU (distance <= 2.5 km ET sog < 1)  -> AU_PORT
  2. nav_status = 1 (a l'ancre) OU (sog < 1)                     -> MOUILLAGE
  3. sog >= 5                                                    -> TRANSIT
  4. sinon (lent, loin du port)                                  -> APPROCHE

Prerequis : docker compose up -d  +  load_silver.py deja lance
Lancement : python consumer/transform.py
"""
import math
import os
import sys
from collections import Counter

try:
    import psycopg2
except ImportError:
    print("Module 'psycopg2' manquant. Lance : pip install psycopg2-binary")
    sys.exit(1)

PORT_LAT, PORT_LON = 35.895, -5.502  # Tanger Med (voir contract.yaml : port_reference)
DB = dict(host="localhost", port=5433, dbname="tanger_med", user="radar", password="radar")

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


def haversine_km(lat, lon, ref_lat=PORT_LAT, ref_lon=PORT_LON):
    r = 6371.0
    dlat = math.radians(lat - ref_lat)
    dlon = math.radians(lon - ref_lon)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(ref_lat)) * math.cos(math.radians(lat)) * math.sin(dlon / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def classify(distance_km, sog_knots, nav_status):
    sog = sog_knots or 0
    if nav_status == 5 or (distance_km <= 2.5 and sog < 1):
        return "AU_PORT"
    if nav_status == 1 or sog < 1:
        return "MOUILLAGE"
    if sog >= 5:
        return "TRANSIT"
    return "APPROCHE"


def enrich(row):
    """row = (event_id, event_time, mmsi, lat, lon, sog_knots, nav_status)"""
    event_id, event_time, mmsi, lat, lon, sog, nav = row
    dist = haversine_km(lat, lon)
    return (
        event_id, event_time, mmsi, lat, lon, sog,
        round((sog or 0) * 1.852, 2),
        round(dist, 3),
        nav,
        classify(dist, sog, nav),
    )


def main():
    try:
        conn = psycopg2.connect(**DB)
    except Exception as e:
        print("Connexion PostgreSQL impossible. 'docker compose up -d' est-il lance ?")
        print("Erreur :", e)
        return
    with conn:
        with conn.cursor() as cur:
            cur.execute(CREATE_TABLE)
            cur.execute("SELECT event_id, event_time, mmsi, lat, lon, sog_knots, nav_status FROM silver_positions;")
            rows = cur.fetchall()
            print(f"{len(rows)} positions Silver a enrichir.")
            statuses = Counter()
            for row in rows:
                enriched = enrich(row)
                statuses[enriched[-1]] += 1
                cur.execute(UPSERT, enriched)
            cur.execute("SELECT count(*) FROM silver_enriched;")
            total = cur.fetchone()[0]
    conn.close()
    print("=" * 60)
    print(f"Total silver_enriched : {total}")
    print("Repartition par zone_status :")
    for status, n in statuses.most_common():
        print(f"  - {status} : {n}")


if __name__ == "__main__":
    main()
