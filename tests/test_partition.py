import pytest

from consumer import transform
from consumer.partition import Partition, parse_partition_args, partition_glob


def test_partition_cli_requires_valid_date_and_hour_together():
    assert parse_partition_args([]) is None
    assert parse_partition_args(
        ["--date", "2026-12-05", "--hour", "7"]
    ) == Partition(date="2026-12-05", hour="07")

    with pytest.raises(SystemExit):
        parse_partition_args(["--date", "2026-12-05"])
    with pytest.raises(SystemExit):
        parse_partition_args(["--date", "2026-02-30", "--hour", "07"])
    with pytest.raises(SystemExit):
        parse_partition_args(["--date", "2026-12-05", "--hour", "24"])


def test_partition_glob_selects_one_partition(tmp_path):
    assert partition_glob(
        str(tmp_path),
        "silver.jsonl",
        Partition(date="2026-12-05", hour="19"),
    ) == str(tmp_path / "date=2026-12-05" / "hour=19" / "silver.jsonl")
    assert partition_glob(str(tmp_path), "silver.jsonl", None) == str(
        tmp_path / "date=*" / "hour=*" / "silver.jsonl"
    )


def test_transform_reads_only_requested_partition_event_ids(tmp_path, monkeypatch):
    silver_dir = tmp_path / "silver"
    requested = silver_dir / "date=2026-12-05" / "hour=19" / "silver.jsonl"
    other = silver_dir / "date=2026-12-05" / "hour=20" / "silver.jsonl"
    requested.parent.mkdir(parents=True)
    other.parent.mkdir(parents=True)
    requested.write_text(
        '{"event_id":"event-1"}\n{"event_id":"event-1"}\n',
        encoding="utf-8",
    )
    other.write_text('{"event_id":"event-2"}\n', encoding="utf-8")
    monkeypatch.setattr(transform, "SILVER_DIR", str(silver_dir))

    assert transform.read_partition_event_ids(
        Partition(date="2026-12-05", hour="19")
    ) == ["event-1"]


def test_transform_filters_database_query_to_partition_ids(tmp_path, monkeypatch):
    silver_file = (
        tmp_path
        / "silver"
        / "date=2026-12-05"
        / "hour=19"
        / "silver.jsonl"
    )
    silver_file.parent.mkdir(parents=True)
    silver_file.write_text('{"event_id":"event-19"}\n', encoding="utf-8")
    monkeypatch.setattr(transform, "SILVER_DIR", str(silver_file.parents[2]))
    cursor = FakeCursor()
    connection = FakeConnection(cursor)
    monkeypatch.setattr(transform, "connect", lambda: connection)

    transform.main(Partition(date="2026-12-05", hour="19"))

    select_calls = [
        (query, params)
        for query, params in cursor.calls
        if "FROM silver_positions" in query
    ]
    assert len(select_calls) == 1
    assert "WHERE event_id = ANY(%s)" in select_calls[0][0]
    assert select_calls[0][1] == (["event-19"],)


def test_transform_empty_partition_does_not_query_silver_positions(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(transform, "SILVER_DIR", str(tmp_path / "silver"))
    cursor = FakeCursor()
    connection = FakeConnection(cursor)
    monkeypatch.setattr(transform, "connect", lambda: connection)

    transform.main(Partition(date="2026-12-05", hour="19"))

    assert not any("FROM silver_positions" in query for query, _ in cursor.calls)


class FakeCursor:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=None):
        self.calls.append((query, params))

    def fetchall(self):
        return []

    def fetchone(self):
        return (0,)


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
