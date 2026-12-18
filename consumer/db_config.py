"""
Tanger Med Live Radar - Configuration PostgreSQL partagee
Par defaut : PostgreSQL local (docker-compose du projet, port 5433).
Dans Airflow (conteneur), on surcharge par variables d'environnement :
  PGHOST=host.docker.internal  -> atteint le PostgreSQL de l'hote
Ainsi le MEME code tourne en local et dans Airflow sans modification.
"""
import os
from pathlib import Path

import psycopg2

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
except ImportError:
    pass

DB = dict(
    host=os.environ.get("PGHOST", "localhost"),
    port=int(os.environ.get("PGPORT", "5433")),
    dbname=os.environ.get("PGDATABASE", "tanger_med"),
    user=os.environ.get("PGUSER", "radar"),
    password=os.environ.get("PGPASSWORD", "radar"),
)


def connect():
    return psycopg2.connect(**DB)
