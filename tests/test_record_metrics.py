from consumer import record_metrics
from consumer.partition import Partition


def write_lines(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_collect_partition_metrics_counts_outputs_and_quality(
    tmp_path, monkeypatch
):
    bronze_dir = tmp_path / "bronze"
    silver_dir = tmp_path / "silver"
    quarantine_dir = tmp_path / "quarantine"
    partition = Partition(date="2026-12-05", hour="19")
    write_lines(
        bronze_dir / "date=2026-12-05" / "hour=19" / "events.jsonl",
        '{"id":"1"}\n\n{"id":"2"}\n{"id":"3"}\n',
    )
    write_lines(
        silver_dir / "date=2026-12-05" / "hour=19" / "silver.jsonl",
        '{"event_id":"1"}\n{"event_id":"2"}\n',
    )
    write_lines(
        quarantine_dir
        / "date=2026-12-05"
        / "hour=19"
        / "quarantine.jsonl",
        '{"id":"3"}\n',
    )
    monkeypatch.setattr(record_metrics, "BRONZE_DIR", str(bronze_dir))
    monkeypatch.setattr(record_metrics, "SILVER_DIR", str(silver_dir))
    monkeypatch.setattr(record_metrics, "QUARANTINE_DIR", str(quarantine_dir))

    metrics = record_metrics.collect_partition_metrics(partition)

    assert metrics == {
        "rows_read": 3,
        "valid_rows": 2,
        "quarantined_rows": 1,
        "quality_score": 66.67,
    }


def test_collect_partition_metrics_marks_empty_partition_score_unavailable(
    tmp_path, monkeypatch
):
    partition = Partition(date="2026-12-05", hour="19")
    for directory, filename in (
        ("bronze", "events.jsonl"),
        ("silver", "silver.jsonl"),
        ("quarantine", "quarantine.jsonl"),
    ):
        write_lines(
            tmp_path
            / directory
            / "date=2026-12-05"
            / "hour=19"
            / filename,
            "",
        )
    monkeypatch.setattr(record_metrics, "BRONZE_DIR", str(tmp_path / "bronze"))
    monkeypatch.setattr(record_metrics, "SILVER_DIR", str(tmp_path / "silver"))
    monkeypatch.setattr(
        record_metrics, "QUARANTINE_DIR", str(tmp_path / "quarantine")
    )

    metrics = record_metrics.collect_partition_metrics(partition)

    assert metrics == {
        "rows_read": 0,
        "valid_rows": 0,
        "quarantined_rows": 0,
        "quality_score": None,
    }


def test_record_metrics_creates_table_and_inserts_partition_counts(
    tmp_path, monkeypatch
):
    partition = Partition(date="2026-12-05", hour="19")
    for directory, filename, content in (
        ("bronze", "events.jsonl", '{"id":"1"}\n'),
        ("silver", "silver.jsonl", '{"event_id":"1"}\n'),
        ("quarantine", "quarantine.jsonl", ""),
    ):
        write_lines(
            tmp_path
            / directory
            / "date=2026-12-05"
            / "hour=19"
            / filename,
            content,
        )
    cursor = FakeCursor()
    connection = FakeConnection(cursor)
    monkeypatch.setattr(record_metrics, "BRONZE_DIR", str(tmp_path / "bronze"))
    monkeypatch.setattr(record_metrics, "SILVER_DIR", str(tmp_path / "silver"))
    monkeypatch.setattr(
        record_metrics, "QUARANTINE_DIR", str(tmp_path / "quarantine")
    )
    monkeypatch.setattr(record_metrics, "connect", lambda: connection)

    metrics = record_metrics.main(partition)

    assert metrics["quality_score"] == 100
    assert cursor.calls[0][0].lstrip().startswith(
        "CREATE TABLE IF NOT EXISTS"
    )
    assert cursor.calls[1][0].lstrip().startswith(
        "INSERT INTO pipeline_run_metrics"
    )
    assert cursor.calls[1][1] == ("2026-12-05", 19, 1, 1, 0, 100.0)
    assert connection.closed


class FakeCursor:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=None):
        self.calls.append((query, params))


class FakeConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def cursor(self):
        return self.fake_cursor

    def close(self):
        self.closed = True
