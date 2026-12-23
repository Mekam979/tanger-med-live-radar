from datetime import datetime, timezone
import threading

import pytest
import yaml
from fastapi.testclient import TestClient

from consumer.pipeline_catalog import get_default_pipeline_spec
from dashboard import api


class FakeCursor:
    def __init__(self, sessions):
        self.sessions = sessions
        self._last_result = None
        self.description = [("col",)]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=None):
        sql = " ".join(query.split())
        if "FROM user_sessions s JOIN users u" in sql:
            token_hash = params[0]
            self._last_result = self.sessions.get(token_hash)
        elif "to_regclass" in sql:
            self._last_result = (None,)
        else:
            self._last_result = None

    def fetchone(self):
        return self._last_result

    def fetchall(self):
        return []


class FakeConnection:
    def __init__(self, sessions):
        self.fake_cursor = FakeCursor(sessions)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def cursor(self):
        return self.fake_cursor

    def close(self):
        pass


def _make_user_row(user_id, username, role):
    now = datetime.now(timezone.utc)
    return (user_id, username, username.title(), None, role, now, now)


@pytest.fixture
def auth_client(tmp_path, monkeypatch):
    viewer_token = "viewer-session-token-123"
    admin_token = "admin-session-token-456"
    sessions = {
        api._hash_session_token(viewer_token): _make_user_row(1, "bob", "viewer"),
        api._hash_session_token(admin_token): _make_user_row(2, "alice", "admin"),
    }
    monkeypatch.setattr(api, "connect", lambda: FakeConnection(sessions))

    spec_path = tmp_path / "pipeline_spec.yaml"
    spec_path.write_text(
        yaml.safe_dump(get_default_pipeline_spec(), sort_keys=False),
        encoding="utf-8",
    )
    history_dir = tmp_path / "history"
    monkeypatch.setattr(api, "PIPELINE_SPEC_PATH", spec_path)
    monkeypatch.setattr(api, "PIPELINE_HISTORY_DIR", history_dir)
    monkeypatch.setattr(api, "PIPELINE_PROJECT_DIR", tmp_path)
    monkeypatch.setattr(
        api,
        "_airflow_get_json",
        lambda *args, **kwargs: {"last_parsed_time": "2099-12-06T21:00:00+00:00"},
    )
    monkeypatch.setattr(api, "_airflow_get", lambda *args, **kwargs: '{"content": ""}')
    monkeypatch.setattr(api, "_pipeline_lock", threading.Lock())
    monkeypatch.setattr(
        api,
        "_pipeline_jobs",
        {
            "job-1": {
                "job_id": "job-1",
                "operation": "backfill",
                "date": "2026-12-05",
                "hour": 19,
                "state": "succeeded",
                "current_step": None,
                "steps": [],
                "logs": "",
                "result": None,
                "error": None,
            }
        },
    )
    monkeypatch.setattr(api, "_active_pipeline_job_id", None)
    monkeypatch.setattr(
        api,
        "_start_pipeline_job",
        lambda mode, request: {"job_id": "mock-job", "state": "queued", "operation": mode},
    )

    client = TestClient(api.app)
    return client, viewer_token, admin_token


PROTECTED_ROUTES = [
    ("GET", "/api/pipeline/catalog", None),
    ("GET", "/api/pipeline/spec", None),
    (
        "PUT",
        "/api/pipeline/spec",
        {
            "expected_version": 1,
            "steps": get_default_pipeline_spec()["steps"],
            "actor": "pentest-lab",
            "summary": "Unauthorized edit",
        },
    ),
    ("GET", "/api/pipeline/history", None),
    ("GET", "/api/pipeline/anomalies", None),
    ("GET", "/api/pipeline/alerts", None),
    ("POST", "/api/pipeline/rollback", {"expected_version": 1, "actor": "pentest-lab"}),
    ("GET", "/api/pipeline/metrics", None),
    ("GET", "/api/pipeline/quarantine-reasons", None),
    ("POST", "/api/pipeline/backfill", {"date": "2026-12-05", "hour": 19}),
    ("POST", "/api/pipeline/idempotence", {"date": "2026-12-05", "hour": 19}),
    ("GET", "/api/pipeline/jobs/job-1", None),
    ("GET", "/api/dashboard", None),
    ("GET", "/api/airflow/runs", None),
    ("GET", "/api/airflow/runs/run-1/tasks", None),
    ("GET", "/api/airflow/runs/run-1/tasks/validate/logs", None),
]

ADMIN_ONLY_ROUTES = [
    (
        "PUT",
        "/api/pipeline/spec",
        {
            "expected_version": 1,
            "steps": get_default_pipeline_spec()["steps"],
            "summary": "Viewer edit attempt",
        },
    ),
    ("POST", "/api/pipeline/rollback", {"expected_version": 1}),
    ("POST", "/api/pipeline/backfill", {"date": "2026-12-05", "hour": 19}),
    ("POST", "/api/pipeline/idempotence", {"date": "2026-12-05", "hour": 19}),
]

VIEWER_READ_ROUTES = [
    "/api/pipeline/catalog",
    "/api/pipeline/spec",
    "/api/pipeline/history",
    "/api/pipeline/anomalies",
    "/api/pipeline/alerts",
    "/api/pipeline/metrics",
    "/api/pipeline/quarantine-reasons",
    "/api/pipeline/jobs/job-1",
    "/api/dashboard",
    "/api/airflow/runs",
    "/api/airflow/runs/run-1/tasks",
    "/api/airflow/runs/run-1/tasks/validate/logs",
]


@pytest.mark.parametrize(("method", "path", "payload"), PROTECTED_ROUTES)
def test_protected_routes_return_401_without_session(
    auth_client, method, path, payload
):
    client, _, _ = auth_client
    response = client.request(method, path, json=payload)
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path", "payload"), ADMIN_ONLY_ROUTES)
def test_admin_routes_return_403_for_viewer(
    auth_client, method, path, payload
):
    client, viewer_token, _ = auth_client
    response = client.request(
        method,
        path,
        json=payload,
        cookies={api.SESSION_COOKIE_NAME: viewer_token},
    )
    assert response.status_code == 403


@pytest.mark.parametrize("path", VIEWER_READ_ROUTES)
def test_read_routes_allow_viewer(auth_client, path):
    client, viewer_token, _ = auth_client
    response = client.get(
        path,
        cookies={api.SESSION_COOKIE_NAME: viewer_token},
    )
    assert response.status_code == 200


def test_admin_write_and_rollback_ignore_spoofed_actor_field(auth_client):
    client, _, admin_token = auth_client
    cookies = {api.SESSION_COOKIE_NAME: admin_token}

    put_res = client.put(
        "/api/pipeline/spec",
        json={
            "expected_version": 1,
            "steps": get_default_pipeline_spec()["steps"],
            "actor": "pentest-lab",
            "summary": "Legit admin edit",
        },
        cookies=cookies,
    )
    assert put_res.status_code == 200
    assert put_res.json()["actor"] == "alice"
    assert put_res.json()["version"] == 2

    rollback_res = client.post(
        "/api/pipeline/rollback",
        json={"expected_version": 2, "actor": "pentest-lab"},
        cookies=cookies,
    )
    assert rollback_res.status_code == 200
    assert rollback_res.json()["actor"] == "alice"
    assert rollback_res.json()["version"] == 3

    history_res = client.get("/api/pipeline/history", cookies=cookies)
    assert history_res.status_code == 200
    actors = [entry["actor"] for entry in history_res.json()["versions"][:2]]
    assert actors == ["alice", "alice"]


def test_admin_can_start_backfill_and_idempotence(auth_client):
    client, _, admin_token = auth_client
    cookies = {api.SESSION_COOKIE_NAME: admin_token}

    backfill = client.post(
        "/api/pipeline/backfill",
        json={"date": "2026-12-05", "hour": 19},
        cookies=cookies,
    )
    idempotence = client.post(
        "/api/pipeline/idempotence",
        json={"date": "2026-12-05", "hour": 19},
        cookies=cookies,
    )

    assert backfill.status_code == 202
    assert idempotence.status_code == 202


def test_auth_dependency_fails_closed_when_db_is_unavailable(monkeypatch):
    def fail_connect():
        raise RuntimeError("db offline")

    monkeypatch.setattr(api, "connect", fail_connect)
    client = TestClient(api.app)

    response = client.get("/api/pipeline/catalog")
    assert response.status_code == 503


def test_public_health_and_auth_config_remain_accessible(auth_client):
    client, _, _ = auth_client

    assert client.get("/api/health").status_code == 200
    assert client.get("/api/auth/config").status_code == 200
