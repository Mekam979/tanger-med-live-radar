import json

import pytest

from consumer import gold, load_silver, transform, weather
from consumer.partition import Partition


def _fail_connect():
    raise RuntimeError("simulated database outage")


def test_load_silver_exits_nonzero_on_db_error(tmp_path, monkeypatch, capsys):
    silver_file = (
        tmp_path / "silver" / "date=2026-12-05" / "hour=19" / "silver.jsonl"
    )
    silver_file.parent.mkdir(parents=True)
    silver_file.write_text(
        json.dumps({"event_id": "event-1"}) + "\n", encoding="utf-8"
    )
    monkeypatch.setattr(load_silver, "SILVER_DIR", str(tmp_path / "silver"))
    monkeypatch.setattr(load_silver, "connect", _fail_connect)

    with pytest.raises(SystemExit) as exc:
        load_silver.main(Partition(date="2026-12-05", hour="19"))

    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "Connexion PostgreSQL impossible" in captured.err
    assert "simulated database outage" in captured.err


def test_transform_exits_nonzero_on_db_error(monkeypatch, capsys):
    monkeypatch.setattr(transform, "connect", _fail_connect)

    with pytest.raises(SystemExit) as exc:
        transform.main()

    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "Connexion PostgreSQL impossible" in captured.err
    assert "simulated database outage" in captured.err


def test_gold_exits_nonzero_on_db_error(monkeypatch, capsys):
    monkeypatch.setattr(gold, "connect", _fail_connect)

    with pytest.raises(SystemExit) as exc:
        gold.main()

    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "Connexion PostgreSQL impossible" in captured.err
    assert "simulated database outage" in captured.err


def test_weather_exits_nonzero_with_stderr_when_apis_fail(monkeypatch, capsys):
    monkeypatch.setattr(weather, "fetch_json", lambda _url: None)

    with pytest.raises(SystemExit) as exc:
        weather.main()

    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "ECHEC" in captured.err
