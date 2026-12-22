import logging
from types import SimpleNamespace

from dashboard import api


class FakeCursor:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=None):
        self.calls.append((query, params))

    def fetchone(self):
        return (1, "alice")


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


def _fake_request():
    return SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))


def test_forgot_password_does_not_log_raw_reset_token(monkeypatch, caplog):
    token = "super-secret-reset-token-value"
    connection = FakeConnection(FakeCursor())
    monkeypatch.setenv("PGHOST", "localhost")
    monkeypatch.setattr(api, "connect", lambda: connection)
    monkeypatch.setattr(api.secrets, "token_urlsafe", lambda _n: token)

    with caplog.at_level(logging.INFO, logger=api.__name__):
        response = api.auth_forgot_password(
            api.ForgotPasswordRequest(username="alice"),
            _fake_request(),
        )

    assert response["dev_reset_token"] == token
    assert token not in caplog.text
    assert "Password reset requested for alice" in caplog.text
    assert connection.closed


def test_forgot_password_omits_dev_reset_token_outside_localhost(
    monkeypatch, caplog
):
    token = "super-secret-reset-token-value"
    connection = FakeConnection(FakeCursor())
    monkeypatch.setenv("PGHOST", "warehouse")
    monkeypatch.setattr(api, "connect", lambda: connection)
    monkeypatch.setattr(api.secrets, "token_urlsafe", lambda _n: token)

    with caplog.at_level(logging.INFO, logger=api.__name__):
        response = api.auth_forgot_password(
            api.ForgotPasswordRequest(username="alice"),
            _fake_request(),
        )

    assert "dev_reset_token" not in response
    assert token not in caplog.text
    assert connection.closed
