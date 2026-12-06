import json

from consumer import load_silver
from consumer.partition import Partition


def test_loader_persists_contract_version_and_dynamic_fields(
    tmp_path, monkeypatch
):
    silver_file = (
        tmp_path
        / "silver"
        / "date=2026-12-05"
        / "hour=19"
        / "silver.jsonl"
    )
    silver_file.parent.mkdir(parents=True)
    silver_file.write_text(
        json.dumps(
            {
                "event_id": "event-1",
                "event_time": "2026-12-05T19:00:00Z",
                "source": "fixture",
                "ingestion_source": "replay",
                "mmsi": 123456789,
                "msg_type": "PositionReport",
                "lat": 35.9,
                "lon": -5.5,
                "sog_knots": 2.0,
                "cog_deg": 180.0,
                "heading_deg": None,
                "nav_status": 0,
                "contract_version": 3,
                "contract_fields": {"flag": "MA"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    cursor = FakeCursor()
    connection = FakeConnection(cursor)
    monkeypatch.setattr(load_silver, "SILVER_DIR", str(tmp_path / "silver"))
    monkeypatch.setattr(load_silver, "connect", lambda: connection)

    load_silver.main(Partition(date="2026-12-05", hour="19"))

    insert_query, insert_values = next(
        (query, params)
        for query, params in cursor.calls
        if query.lstrip().startswith("INSERT INTO silver_positions")
    )
    assert "contract_version, contract_fields" in insert_query
    assert "contract_fields = EXCLUDED.contract_fields" in insert_query
    assert "ingestion_source = EXCLUDED.ingestion_source" in insert_query
    assert insert_values[3] == "replay"
    assert insert_values[12] == 3
    assert insert_values[13].adapted == {"flag": "MA"}
    assert sum(
        query.lstrip().startswith("ALTER TABLE silver_positions")
        for query, _ in cursor.calls
    ) == 3


class FakeCursor:
    def __init__(self):
        self.calls = []
        self.counts = iter((0, 1, 1))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=None):
        self.calls.append((query, params))

    def fetchone(self):
        return (next(self.counts),)

    def fetchall(self):
        return []


class FakeConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def cursor(self):
        return self.fake_cursor

    def close(self):
        pass
