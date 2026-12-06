import threading

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from dashboard import api


@pytest.fixture
def isolated_pipeline_state(monkeypatch):
    monkeypatch.setattr(api, "_pipeline_lock", threading.Lock())
    monkeypatch.setattr(api, "_pipeline_jobs", {})
    monkeypatch.setattr(api, "_active_pipeline_job_id", None)
    return api._pipeline_jobs


def new_job(job_id, operation):
    return {
        "job_id": job_id,
        "operation": operation,
        "date": "2026-12-05",
        "hour": 19,
        "state": "queued",
        "current_step": None,
        "steps": [],
        "logs": "",
        "result": None,
        "error": None,
    }


def test_partition_request_rejects_invalid_date_hour_and_extra_fields():
    with pytest.raises(ValidationError):
        api.PartitionRequest(date="2026-02-30", hour=7)
    with pytest.raises(ValidationError):
        api.PartitionRequest(date="2026-12-05", hour=24)


def test_pipeline_operations_require_the_expected_partition_file(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(api, "PIPELINE_PROJECT_DIR", tmp_path)
    request = api.PartitionRequest(date="2026-12-05", hour=7)
    bronze_file = (
        tmp_path
        / "data"
        / "bronze"
        / "date=2026-12-05"
        / "hour=07"
        / "events.jsonl"
    )
    bronze_file.parent.mkdir(parents=True)
    bronze_file.touch()
    api._require_partition_file("backfill", request)

    with pytest.raises(HTTPException) as error:
        api._require_partition_file("idempotence", request)
    assert error.value.status_code == 404


def test_idempotence_job_reports_insert_counts_from_both_loads(
    monkeypatch, isolated_pipeline_state
):
    job_id = "idempotence-test"
    isolated_pipeline_state[job_id] = new_job(job_id, "idempotence")
    outputs = iter(
        [
            "Nouvelles lignes inserees : 4",
            "Nouvelles lignes inserees : 0",
        ]
    )
    calls = []

    def fake_run_step(job, step_name, script_name, partition):
        calls.append((step_name, script_name, partition.hour))
        return next(outputs)

    monkeypatch.setattr(api, "_run_pipeline_step", fake_run_step)

    api._execute_pipeline_job(
        job_id,
        "idempotence",
        api.PartitionRequest(date="2026-12-05", hour=19),
    )

    assert calls == [
        ("First Silver load", "load_silver.py", 19),
        ("Repeat Silver load", "load_silver.py", 19),
    ]
    assert isolated_pipeline_state[job_id]["state"] == "succeeded"
    assert isolated_pipeline_state[job_id]["result"] == {
        "first_inserted": 4,
        "second_inserted": 0,
        "idempotent": True,
    }


def test_idempotence_job_flags_new_rows_on_the_second_load(
    monkeypatch, isolated_pipeline_state
):
    job_id = "non-idempotent-test"
    isolated_pipeline_state[job_id] = new_job(job_id, "idempotence")
    outputs = iter(
        [
            "Nouvelles lignes inserees : 4",
            "Nouvelles lignes inserees : 1",
        ]
    )
    monkeypatch.setattr(api, "_run_pipeline_step", lambda *args: next(outputs))

    api._execute_pipeline_job(
        job_id,
        "idempotence",
        api.PartitionRequest(date="2026-12-05", hour=19),
    )

    assert isolated_pipeline_state[job_id]["state"] == "succeeded"
    assert isolated_pipeline_state[job_id]["result"] == {
        "first_inserted": 4,
        "second_inserted": 1,
        "idempotent": False,
    }


def test_idempotence_job_fails_if_script_does_not_report_insert_count(
    monkeypatch, isolated_pipeline_state
):
    job_id = "missing-count-test"
    isolated_pipeline_state[job_id] = new_job(job_id, "idempotence")
    outputs = iter(["ok", "Nouvelles lignes inserees : 0"])
    monkeypatch.setattr(
        api,
        "_run_pipeline_step",
        lambda *args: next(outputs),
    )

    api._execute_pipeline_job(
        job_id,
        "idempotence",
        api.PartitionRequest(date="2026-12-05", hour=19),
    )

    assert isolated_pipeline_state[job_id]["state"] == "failed"
    assert "inserted-row count" in isolated_pipeline_state[job_id]["error"]


def test_backfill_runs_each_stage_in_pipeline_order(
    monkeypatch, isolated_pipeline_state
):
    job_id = "backfill-test"
    isolated_pipeline_state[job_id] = new_job(job_id, "backfill")
    calls = []
    monkeypatch.setattr(
        api,
        "_run_pipeline_step",
        lambda job, name, script, partition: calls.append(script),
    )

    api._execute_pipeline_job(
        job_id,
        "backfill",
        api.PartitionRequest(date="2026-12-05", hour=19),
    )

    assert calls == [
        "validate.py",
        "record_metrics.py",
        "load_silver.py",
        "transform.py",
        "gold.py",
    ]
    assert isolated_pipeline_state[job_id]["state"] == "succeeded"


def test_pipeline_metrics_reports_uninitialized_table(monkeypatch):
    cursor = MetricsCursor(table_exists=False)
    connection = MetricsConnection(cursor)
    monkeypatch.setattr(api, "connect", lambda: connection)

    response = api.pipeline_metrics(20)

    assert response == {"initialized": False, "metrics": []}
    assert connection.closed


def test_pipeline_metrics_returns_recent_rows_with_bounded_limit(monkeypatch):
    cursor = MetricsCursor(table_exists=True)
    connection = MetricsConnection(cursor)
    monkeypatch.setattr(api, "connect", lambda: connection)

    response = api.pipeline_metrics(5)

    assert response["initialized"] is True
    assert response["metrics"][0]["quality_score"] == 97.5
    assert cursor.calls[-1][1] == (5,)


class MetricsCursor:
    def __init__(self, table_exists):
        self.table_exists = table_exists
        self.calls = []
        self.description = [
            (column,)
            for column in (
                "id",
                "recorded_at",
                "partition_date",
                "partition_hour",
                "rows_read",
                "valid_rows",
                "quarantined_rows",
                "quality_score",
            )
        ]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=None):
        self.calls.append((query, params))

    def fetchone(self):
        return ("pipeline_run_metrics",) if self.table_exists else (None,)

    def fetchall(self):
        return [(1, "2026-12-05T19:00:00Z", "2026-12-05", 19, 40, 39, 1, 97.5)]


class MetricsConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor
        self.closed = False

    def cursor(self):
        return self.fake_cursor

    def close(self):
        self.closed = True


def test_pipeline_step_surfaces_database_errors_even_if_script_exits_zero(
    monkeypatch, isolated_pipeline_state, tmp_path
):
    job_id = "database-error-test"
    isolated_pipeline_state[job_id] = new_job(job_id, "backfill")
    monkeypatch.setattr(api, "PIPELINE_PROJECT_DIR", tmp_path)
    monkeypatch.setattr(
        api.subprocess,
        "run",
        lambda *args, **kwargs: api.subprocess.CompletedProcess(
            args[0],
            0,
            stdout="Connexion PostgreSQL impossible.",
            stderr="",
        ),
    )

    with pytest.raises(RuntimeError, match="PostgreSQL is unavailable"):
        api._run_pipeline_step(
            job_id,
            "Load Silver",
            "load_silver.py",
            api.PartitionRequest(date="2026-12-05", hour=19),
        )

    assert isolated_pipeline_state[job_id]["steps"][0]["status"] == "failed"
