import copy
import json

import pytest
import yaml

from consumer import validate
from consumer.partition import Partition


def run_validation(tmp_path, monkeypatch, contract, events):
    bronze_dir = tmp_path / "bronze" / "date=2026-12-05" / "hour=19"
    bronze_dir.mkdir(parents=True)
    bronze_path = bronze_dir / "events.jsonl"
    bronze_path.write_text(
        "".join(json.dumps(event) + "\n" for event in events),
        encoding="utf-8",
    )

    contract_path = tmp_path / "contract.yaml"
    contract_path.write_text(
        yaml.safe_dump(contract, sort_keys=False),
        encoding="utf-8",
    )
    silver_dir = tmp_path / "silver"
    quarantine_dir = tmp_path / "quarantine"

    monkeypatch.setattr(validate, "CONTRACT_PATH", str(contract_path))
    monkeypatch.setattr(
        validate,
        "BRONZE_GLOB",
        str(tmp_path / "bronze" / "date=*" / "hour=*" / "events.jsonl"),
    )
    monkeypatch.setattr(validate, "SILVER_DIR", str(silver_dir))
    monkeypatch.setattr(validate, "QUAR_DIR", str(quarantine_dir))

    validate.main()

    silver = [
        json.loads(line)
        for path in silver_dir.rglob("silver.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    quarantined = [
        json.loads(line)
        for path in quarantine_dir.rglob("quarantine.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return silver, quarantined


def test_valid_sample_event_is_written_to_silver(
    tmp_path, monkeypatch, sample_contract, sample_event
):
    event = copy.deepcopy(sample_event)

    silver, quarantined = run_validation(
        tmp_path, monkeypatch, sample_contract, [event]
    )

    assert len(silver) == 1
    assert silver[0]["event_id"] == event["id"]
    assert silver[0]["mmsi"] == event["mmsi"]
    assert silver[0]["sog_knots"] == event["message"]["Sog"]
    assert silver[0]["contract_version"] == sample_contract["version"]
    assert silver[0]["contract_fields"] == {}
    assert quarantined == []


def set_invalid_sog(event):
    event["message"]["Sog"] = 61


def set_invalid_mmsi(event):
    event["mmsi"] = 12345678


def set_invalid_latitude(event):
    event["lat"] = 91


def set_invalid_longitude(event):
    event["lon"] = -181


def remove_required_sog(event):
    del event["message"]["Sog"]


def add_unknown_field(event):
    event["future_field"] = "schema drift"


@pytest.mark.parametrize(
    ("mutate", "expected_reason"),
    [
        pytest.param(
            set_invalid_sog,
            "rule_violation:message.Sog=61 (0 <= Sog <= 60)",
            id="sog-out-of-range",
        ),
        pytest.param(
            set_invalid_mmsi,
            "rule_violation:envelope.mmsi=12345678 "
            "(100000000 <= mmsi <= 999999999)",
            id="invalid-mmsi",
        ),
        pytest.param(
            set_invalid_latitude,
            "rule_violation:envelope.lat=91 (-90 <= lat <= 90)",
            id="latitude-out-of-range",
        ),
        pytest.param(
            set_invalid_longitude,
            "rule_violation:envelope.lon=-181 (-180 <= lon <= 180)",
            id="longitude-out-of-range",
        ),
        pytest.param(
            remove_required_sog,
            "missing_required:message.Sog",
            id="missing-required-field",
        ),
        pytest.param(
            add_unknown_field,
            "unknown_field:envelope.future_field",
            id="unknown-field-schema-drift",
        ),
    ],
)
def test_invalid_sample_events_are_quarantined_with_exact_reason(
    tmp_path, monkeypatch, sample_contract, sample_event, mutate, expected_reason
):
    event = copy.deepcopy(sample_event)
    mutate(event)

    silver, quarantined = run_validation(
        tmp_path, monkeypatch, sample_contract, [event]
    )

    assert silver == []
    assert len(quarantined) == 1
    assert quarantined[0]["_reasons"] == [expected_reason]


def test_ais_sentinels_are_accepted_and_cog_360_is_preserved(
    tmp_path, monkeypatch, sample_contract, sample_event
):
    event = copy.deepcopy(sample_event)
    event["message"]["TrueHeading"] = 511
    event["message"]["Timestamp"] = 60
    event["message"]["Cog"] = 360

    silver, quarantined = run_validation(
        tmp_path, monkeypatch, sample_contract, [event]
    )

    assert len(silver) == 1
    assert quarantined == []
    assert silver[0]["heading_deg"] is None
    assert "Timestamp" not in silver[0]
    assert silver[0]["cog_deg"] == 360


def test_optional_contract_field_is_accepted_without_code_change(
    tmp_path, monkeypatch, sample_contract, sample_event
):
    contract = copy.deepcopy(sample_contract)
    event = copy.deepcopy(sample_event)
    contract["envelope"].append(
        {
            "name": "new_optional",
            "type": "string",
            "required": False,
            "silver_name": "new_optional",
        }
    )
    event["new_optional"] = "accepted"

    silver, quarantined = run_validation(tmp_path, monkeypatch, contract, [event])

    assert len(silver) == 1
    assert quarantined == []
    assert silver[0]["contract_fields"] == {"new_optional": "accepted"}


def test_versioned_contract_field_is_written_without_a_validation_code_change(
    tmp_path, monkeypatch, sample_contract, sample_event
):
    event = copy.deepcopy(sample_event)
    event["flag"] = "MA"

    silver, quarantined = run_validation(
        tmp_path, monkeypatch, sample_contract, [event]
    )

    assert quarantined == []
    assert silver[0]["contract_version"] == sample_contract["version"]
    assert silver[0]["contract_fields"] == {"flag": "MA"}


def test_ingestion_source_is_preserved_in_silver(
    tmp_path, monkeypatch, sample_contract, sample_event
):
    event = copy.deepcopy(sample_event)
    event["ingestion_source"] = "simulated"

    silver, quarantined = run_validation(
        tmp_path, monkeypatch, sample_contract, [event]
    )

    assert quarantined == []
    assert silver[0]["source"] == sample_event["source"]
    assert silver[0]["ingestion_source"] == "simulated"


def test_validation_processes_only_requested_partition(
    tmp_path, monkeypatch, sample_contract, sample_event
):
    bronze_dir = tmp_path / "bronze"
    for hour, event_id in (("19", "event-19"), ("20", "event-20")):
        partition_dir = bronze_dir / "date=2026-12-05" / f"hour={hour}"
        partition_dir.mkdir(parents=True)
        event = copy.deepcopy(sample_event)
        event["id"] = event_id
        (partition_dir / "events.jsonl").write_text(
            json.dumps(event) + "\n",
            encoding="utf-8",
        )

    contract_path = tmp_path / "contract.yaml"
    contract_path.write_text(
        yaml.safe_dump(sample_contract, sort_keys=False),
        encoding="utf-8",
    )
    silver_dir = tmp_path / "silver"
    quarantine_dir = tmp_path / "quarantine"
    monkeypatch.setattr(validate, "CONTRACT_PATH", str(contract_path))
    monkeypatch.setattr(validate, "BRONZE_DIR", str(bronze_dir))
    monkeypatch.setattr(
        validate,
        "SILVER_DIR",
        str(silver_dir),
    )
    monkeypatch.setattr(validate, "QUAR_DIR", str(quarantine_dir))

    validate.main(Partition(date="2026-12-05", hour="19"))

    silver_files = list(silver_dir.rglob("silver.jsonl"))
    assert [path.parent.name for path in silver_files] == ["hour=19"]
    silver_events = [
        json.loads(line)
        for line in silver_files[0].read_text(encoding="utf-8").splitlines()
    ]
    assert [event["event_id"] for event in silver_events] == ["event-19"]
