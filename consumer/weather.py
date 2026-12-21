"""
Tanger Med Live Radar - Etape 8 : Enrichissement meteo (Open-Meteo, sans cle)
Deux API gratuites pour le point Tanger Med (35.895, -5.502) :
  - Forecast : temperature, vent (vitesse / direction / rafales), code meteo
  - Marine   : hauteur / direction / periode des vagues
Sorties :
  - Bronze brut : data/bronze_weather/date=YYYY-MM-DD/hour=HH/weather.json
  - PostgreSQL  : table weather_observations (idempotent, PK = observed_at)
Evaluation metier des conditions :
  rafales >= 50 km/h OU vagues >= 2.5 m  -> DIFFICILES
  rafales >= 35 km/h OU vagues >= 1.5 m  -> AGITEES
  sinon                                  -> CALMES
Resilience : retry avec backoff en cas de HTTP 429 (rate limit).

Lancement : python consumer/weather.py
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

if __package__:
    from .db_config import connect
else:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from db_config import connect

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
LAT, LON = 35.895, -5.502
FORECAST_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
    "&current=temperature_2m,wind_speed_10m,wind_direction_10m,wind_gusts_10m,weather_code&timezone=UTC" % (LAT, LON)
)
MARINE_URL = (
    "https://marine-api.open-meteo.com/v1/marine?latitude=%s&longitude=%s"
    "&current=wave_height,wave_direction,wave_period&timezone=UTC" % (LAT, LON)
)

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS weather_observations (
    observed_at   TIMESTAMPTZ PRIMARY KEY,
    temperature_c DOUBLE PRECISION,
    wind_speed_kmh DOUBLE PRECISION,
    wind_gusts_kmh DOUBLE PRECISION,
    wind_dir_deg  INTEGER,
    weather_code  INTEGER,
    wave_height_m DOUBLE PRECISION,
    wave_dir_deg  INTEGER,
    wave_period_s DOUBLE PRECISION,
    conditions    TEXT
);
"""

INSERT = """
INSERT INTO weather_observations
    (observed_at, temperature_c, wind_speed_kmh, wind_gusts_kmh, wind_dir_deg,
     weather_code, wave_height_m, wave_dir_deg, wave_period_s, conditions)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (observed_at) DO NOTHING;
"""


def fetch_json(url, retries=3):
    """GET JSON avec retry/backoff (HTTP 429 = rate limit temporaire)."""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "tanger-med-live-radar/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.load(resp)
        except Exception as e:
            if attempt < retries - 1:
                wait = 10 * (attempt + 1)
                print(f"  tentative {attempt + 1}/{retries} echouee ({e}), nouvel essai dans {wait}s...")
                time.sleep(wait)
            else:
                print(f"  tentative {attempt + 1}/{retries} echouee ({e}).")
    return None


def assess(wind_gusts, wave_height):
    gusts = wind_gusts or 0
    waves = wave_height or 0
    if gusts >= 50 or waves >= 2.5:
        return "DIFFICILES"
    if gusts >= 35 or waves >= 1.5:
        return "AGITEES"
    return "CALMES"


def main():
    print("Recuperation meteo Open-Meteo (Tanger Med)...")
    forecast = fetch_json(FORECAST_URL)
    marine = fetch_json(MARINE_URL)
    if not forecast and not marine:
        print("ECHEC : les deux API sont injoignables apres retries.")
        sys.exit(1)

    now = datetime.now(timezone.utc)
    bronze_dir = os.path.join(ROOT, "data", "bronze_weather", now.strftime("date=%Y-%m-%d"), now.strftime("hour=%H"))
    os.makedirs(bronze_dir, exist_ok=True)
    with open(os.path.join(bronze_dir, "weather.json"), "w", encoding="utf-8") as f:
        json.dump({"forecast": forecast, "marine": marine, "fetched_at": now.isoformat()}, f, indent=2)

    fc = (forecast or {}).get("current", {})
    mc = (marine or {}).get("current", {})
    observed_at = fc.get("time") or mc.get("time")
    if not observed_at:
        print("ECHEC : horodatage 'current.time' absent des reponses Open-Meteo.")
        sys.exit(1)
    conditions = assess(fc.get("wind_gusts_10m"), mc.get("wave_height"))
    row = (
        observed_at, fc.get("temperature_2m"), fc.get("wind_speed_10m"),
        fc.get("wind_gusts_10m"), fc.get("wind_direction_10m"), fc.get("weather_code"),
        mc.get("wave_height"), mc.get("wave_direction"), mc.get("wave_period"), conditions,
    )

    conn = connect()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(CREATE_TABLE)
                cur.execute(INSERT, row)
                cur.execute("SELECT count(*) FROM weather_observations;")
                total = cur.fetchone()[0]
    finally:
        conn.close()

    print("=" * 60)
    print(f"Observation : {observed_at} UTC")
    print(f"Temperature : {fc.get('temperature_2m')} C | Vent : {fc.get('wind_speed_10m')} km/h "
          f"(rafales {fc.get('wind_gusts_10m')} km/h, direction {fc.get('wind_direction_10m')} deg)")
    print(f"Vagues      : {mc.get('wave_height')} m (periode {mc.get('wave_period')} s)")
    print(f"Conditions  : {conditions}")
    print(f"Total weather_observations : {total}")


if __name__ == "__main__":
    main()
