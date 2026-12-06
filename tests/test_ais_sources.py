import asyncio
import json
from datetime import datetime, timezone

import pytest
import yaml

from consumer import ais_consumer, sources, validate
from consumer.partition import Partition


def event(event_id, event_time):
    return {"type": "event", "id": event_id, "time": event_time, "source": "ais"}


def write_jsonl(path, events):
    path.write_text(
        "".join(json.dumps(item) + "\n" for item in events),
        encoding="utf-8",
    )


def collect(source):
    async def read_all():
        return [item async for item in source.events()]

    return asyncio.run(read_all())


def test_replay_source_keeps_order_and_scales_timestamp_pacing(
    tmp_path, monkeypatch
):
    replay_path = tmp_path / "events.jsonl"
    write_jsonl(
        replay_path,
        [
            event("one", "2026-12-05T19:00:00Z"),
            event("two", "2026-12-05T19:00:04Z"),
        ],
    )
    delays = []

    async def record_delay(seconds):
        delays.append(seconds)

    monkeypatch.setattr(sources.asyncio, "sleep", record_delay)

    replay = sources.JSONLReplaySource(replay_path, speed=2)
    events = collect(replay)

    assert [item["id"] for item in events] == ["one", "two"]
    assert delays == [2]
    assert replay.kind == "replay"


def test_replay_source_accepts_simulated_provenance_and_unpaced_mode(tmp_path):
    replay_path = tmp_path / "events.jsonl"
    write_jsonl(replay_path, [event("one", "2026-12-05T19:00:00Z")])

    replay = sources.JSONLReplaySource(
        replay_path,
        speed=0,
        kind="simulated",
    )

    assert replay.kind == "simulated"
    assert len(collect(replay)) == 1


@pytest.mark.parametrize("speed", [-1, float("nan"), float("inf")])
def test_replay_source_rejects_invalid_speed(tmp_path, speed):
    with pytest.raises(ValueError, match="finite number"):
        sources.JSONLReplaySource(tmp_path / "events.jsonl", speed=speed)


def test_replay_source_reports_invalid_json_line(tmp_path):
    replay_path = tmp_path / "events.jsonl"
    replay_path.write_text('{"type":"event"}\n{bad json}\n', encoding="utf-8")

    with pytest.raises(ValueError, match=r"events.jsonl:2"):
        collect(sources.JSONLReplaySource(replay_path, speed=0))


def test_replay_cli_requires_existing_file_and_valid_source(tmp_path):
    replay_path = tmp_path / "events.jsonl"
    replay_path.write_text("", encoding="utf-8")

    args = ais_consumer.parse_args(
        [
            "--replay",
            str(replay_path),
            "--speed",
            "0",
            "--source",
            "simulated",
        ]
    )

    assert args.source == "simulated"
    assert args.speed == 0
    with pytest.raises(SystemExit):
        ais_consumer.parse_args(["--source", "simulated"])


def test_bronze_writer_preserves_provider_source_and_adds_ingestion_kind(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(ais_consumer, "BASE_DIR", str(tmp_path))
    payload = event("one", "2026-12-05T19:00:00Z")
    received_at = datetime(2026, 12, 5, 19, tzinfo=timezone.utc)

    ais_consumer.write_event(payload, "simulated", received_at)

    stored = json.loads(
        (tmp_path / "date=2026-12-05" / "hour=19" / "events.jsonl")
        .read_text(encoding="utf-8")
        .strip()
    )
    assert stored["source"] == "ais"
    assert stored["ingestion_source"] == "simulated"
    assert "ingestion_source" not in payload


def test_replay_provenance_reaches_silver_without_postgres(
    tmp_path, monkeypatch, sample_contract, sample_event
):
    bronze_dir = tmp_path / "bronze"
    silver_dir = tmp_path / "silver"
    quarantine_dir = tmp_path / "quarantine"
    contract_path = tmp_path / "contract.yaml"
    contract_path.write_text(
        yaml.safe_dump(sample_contract, sort_keys=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(ais_consumer, "BASE_DIR", str(bronze_dir))
    monkeypatch.setattr(validate, "BRONZE_DIR", str(bronze_dir))
    monkeypatch.setattr(validate, "SILVER_DIR", str(silver_dir))
    monkeypatch.setattr(validate, "QUAR_DIR", str(quarantine_dir))
    monkeypatch.setattr(validate, "CONTRACT_PATH", str(contract_path))

    ais_consumer.write_event(
        sample_event,
        "replay",
        datetime(2026, 12, 5, 19, tzinfo=timezone.utc),
    )
    validate.main(Partition(date="2026-12-05", hour="19"))

    silver_file = silver_dir / "date=2026-12-05" / "hour=19" / "silver.jsonl"
    saved = json.loads(silver_file.read_text(encoding="utf-8").strip())
    assert saved["ingestion_source"] == "replay"
    assert saved["source"] == sample_event["source"]
