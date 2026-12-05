"""
Tanger Med Live Radar - Consumer AIS (etape 1)
Source : Open Waters AIS - WebSocket reel et continu, sans cle API
  wss://ais.openwaters.io/v1/stream
Role : ecouter les evenements AIS de la zone Tanger Med et les ecrire
       BRUTS (sans transformation) dans la zone Bronze, partitionnes par
       date et par heure : data/bronze/date=YYYY-MM-DD/hour=HH/events.jsonl

Installation : pip install websockets
Lancement    : python consumer/ais_consumer.py
Arret        : Ctrl+C
"""
import asyncio
import json
import os
import sys
from datetime import datetime, timezone

try:
    import websockets
except ImportError:
    print("Module 'websockets' manquant. Lance : pip install websockets")
    sys.exit(1)

WS_URL = "wss://ais.openwaters.io/v1/stream"
# Zone Tanger Med : [minLat, minLon, maxLat, maxLon]
BBOX = [[35.7, -6.2, 36.0, -5.3]]
BASE_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "bronze"))

counter = {"events": 0}


def bronze_path(now: datetime) -> str:
    folder = os.path.join(
        BASE_DIR,
        f"date={now.strftime('%Y-%m-%d')}",
        f"hour={now.strftime('%H')}",
    )
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "events.jsonl")


async def consume():
    while True:  # reconnexion automatique infinie
        try:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Connexion a {WS_URL} ...")
            async with websockets.connect(WS_URL, open_timeout=15) as ws:
                await ws.send(json.dumps({"type": "subscribe", "bbox": BBOX}))
                print("Connecte. Abonnement envoye sur la zone Tanger Med. Ecoute en cours (Ctrl+C pour arreter)...")
                async for raw in ws:
                    try:
                        event = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if event.get("type") != "event":
                        # message 'welcome' ou autre message de controle : on l'affiche, on ne le stocke pas
                        print("Message de controle :", event.get("type"), event.get("role", ""))
                        continue
                    now = datetime.now(timezone.utc)
                    path = bronze_path(now)
                    with open(path, "a", encoding="utf-8") as f:
                        f.write(json.dumps(event, ensure_ascii=False) + "\n")
                    counter["events"] += 1
                    if counter["events"] % 10 == 0:
                        print(f"[{now.strftime('%H:%M:%S')}] {counter['events']} evenements ecrits dans Bronze (dernier : {path})")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"Connexion perdue ({type(e).__name__}: {e}). Nouvel essai dans 5 secondes...")
            await asyncio.sleep(5)


if __name__ == "__main__":
    try:
        asyncio.run(consume())
    except KeyboardInterrupt:
        print(f"\nArret demande. Total : {counter['events']} evenements sauvegardes dans data/bronze/")
