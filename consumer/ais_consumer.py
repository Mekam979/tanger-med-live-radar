"""
Tanger Med Live Radar - Consumer AIS

Live source: Open Waters AIS WebSocket.
Replay source: newline-delimited AIS JSON events.
"""
import argparse
import asyncio
import importlib.util
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

if __package__:
    from .sources import JSONLReplaySource, OpenWatersSource
else:
    from sources import JSONLReplaySource, OpenWatersSource

WS_URL = "wss://ais.openwaters.io/v1/stream"
BBOX = [[35.7, -6.2, 36.0, -5.3]]
BASE_DIR = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "bronze")
)
counter = {"events": 0}


def bronze_path(now: datetime) -> str:
    folder = os.path.join(
        BASE_DIR,
        f"date={now.strftime('%Y-%m-%d')}",
        f"hour={now.strftime('%H')}",
    )
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "events.jsonl")


def write_event(
    event, source_kind: Literal["live", "replay", "simulated"], now=None
):
    received_at = now or datetime.now(timezone.utc)
    output_event = dict(event)
    output_event["ingestion_source"] = source_kind
    path = bronze_path(received_at)
    with open(path, "a", encoding="utf-8") as bronze_file:
        bronze_file.write(
            json.dumps(output_event, ensure_ascii=False) + "\n"
        )
    counter["events"] += 1
    if counter["events"] % 10 == 0:
        print(
            f"[{received_at.strftime('%H:%M:%S')}] "
            f"{counter['events']} evenements ecrits dans Bronze "
            f"(dernier : {path})"
        )


async def consume(source=None):
    source = source or OpenWatersSource(WS_URL, BBOX)
    if source.kind != "live":
        async for event in source.events():
            write_event(event, source.kind)
        print(f"Replay termine. Total : {counter['events']} evenements sauvegardes.")
        return

    while True:
        try:
            async for event in source.events():
                write_event(event, source.kind)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(
                f"Connexion perdue ({type(exc).__name__}: {exc}). "
                "Nouvel essai dans 5 secondes..."
            )
            await asyncio.sleep(5)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Write live AIS events or replay a JSONL file into Bronze."
    )
    parser.add_argument(
        "--replay",
        type=Path,
        help="Replay AIS events from a JSONL file instead of the live WebSocket.",
    )
    parser.add_argument(
        "--speed",
        type=float,
        help="Replay speed multiplier (0 means no pacing; default: 1).",
    )
    parser.add_argument(
        "--source",
        choices=("live", "replay", "simulated"),
        help="Ingestion provenance; replay files default to 'replay'.",
    )
    args = parser.parse_args(argv)

    if args.speed is not None and (
        not math.isfinite(args.speed) or args.speed < 0
    ):
        parser.error("--speed must be a finite number greater than or equal to 0")

    if args.replay is None:
        if args.speed is not None:
            parser.error("--speed can only be used with --replay")
        if args.source not in (None, "live"):
            parser.error("--source replay/simulated requires --replay")
        if importlib.util.find_spec("websockets") is None:
            parser.error("Module 'websockets' manquant. Lance : pip install websockets")
        args.source = "live"
        args.speed = 1.0
        return args

    if not args.replay.is_file():
        parser.error(f"Replay file does not exist: {args.replay}")
    if args.source == "live":
        parser.error("--source live cannot be combined with --replay")
    args.source = args.source or "replay"
    args.speed = 1.0 if args.speed is None else args.speed
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.replay is None:
        source = OpenWatersSource(WS_URL, BBOX)
    else:
        source = JSONLReplaySource(
            args.replay,
            speed=args.speed,
            kind=args.source,
        )
    try:
        asyncio.run(consume(source))
    except KeyboardInterrupt:
        print(
            f"\nArret demande. Total : {counter['events']} evenements "
            "sauvegardes dans data/bronze/"
        )


if __name__ == "__main__":
    main()
