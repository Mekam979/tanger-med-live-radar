"""Adapters that turn live or archived AIS input into event dictionaries."""
import asyncio
import json
import math
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from typing import Any, Literal, Protocol, TypeAlias

SourceKind: TypeAlias = Literal["live", "replay", "simulated"]


class EventSource(Protocol):
    kind: SourceKind

    def events(self) -> AsyncIterator[dict[str, Any]]: ...


class OpenWatersSource:
    kind: SourceKind = "live"

    def __init__(self, url: str, bbox: list[list[float]]) -> None:
        self.url = url
        self.bbox = bbox

    async def events(self) -> AsyncIterator[dict[str, Any]]:
        try:
            websockets = import_module("websockets")
        except ImportError as exc:
            raise RuntimeError(
                "Module 'websockets' manquant. Lance : pip install websockets"
            ) from exc

        print(f"Connexion a {self.url} ...")
        async with websockets.connect(self.url, open_timeout=15) as websocket:
            await websocket.send(json.dumps({"type": "subscribe", "bbox": self.bbox}))
            print(
                "Connecte. Abonnement envoye sur la zone Tanger Med. "
                "Ecoute en cours (Ctrl+C pour arreter)..."
            )
            async for raw in websocket:
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("type") != "event":
                    print(
                        "Message de controle :",
                        event.get("type"),
                        event.get("role", ""),
                    )
                    continue
                yield event


class JSONLReplaySource:
    def __init__(
        self,
        path: Path,
        speed: float = 1.0,
        kind: Literal["replay", "simulated"] = "replay",
    ) -> None:
        if not math.isfinite(speed) or speed < 0:
            raise ValueError("Replay speed must be a finite number >= 0.")
        if kind not in {"replay", "simulated"}:
            raise ValueError("Replay source kind must be 'replay' or 'simulated'.")
        self.path = Path(path)
        self.speed = speed
        self.kind = kind

    async def events(self) -> AsyncIterator[dict[str, Any]]:
        previous_time = None
        with self.path.open(encoding="utf-8") as replay_file:
            for line_number, raw in enumerate(replay_file, start=1):
                line = raw.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid JSON at {self.path}:{line_number}."
                    ) from exc
                if not isinstance(event, dict):
                    raise ValueError(
                        f"Expected a JSON object at {self.path}:{line_number}."
                    )
                if event.get("type") != "event":
                    continue

                event_time = _parse_event_time(event.get("time"))
                if (
                    self.speed > 0
                    and previous_time is not None
                    and event_time is not None
                ):
                    delay = (event_time - previous_time).total_seconds()
                    if delay > 0:
                        await asyncio.sleep(delay / self.speed)
                previous_time = event_time
                yield event


def _parse_event_time(value: Any):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
