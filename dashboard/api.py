import base64
import copy
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date as Date
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Query, Request as FastAPIRequest, Response, status
from pydantic import BaseModel, Field, StrictInt

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
except ImportError:
    pass

from consumer.db_config import connect
from consumer.pipeline_catalog import (
    PIPELINE_CATALOG,
    PIPELINE_SPEC_PATH,
    PipelineSpecError,
)
from consumer.pipeline_spec_store import (
    PIPELINE_HISTORY_DIR,
    InvalidPipelineMetadataError,
    InvalidPipelineSpecError,
    NoPreviousPipelineVersion,
    SpecVersionConflict,
    get_pipeline_history,
    get_pipeline_state,
    rollback_pipeline_spec,
    save_pipeline_spec,
)

logger = logging.getLogger(__name__)
AIRFLOW_API_URL = os.environ.get(
    "AIRFLOW_API_URL", "http://host.docker.internal:8081/api/v1"
).rstrip("/")
AIRFLOW_DAG_ID = os.environ.get("AIRFLOW_DAG_ID", "tanger_med_pipeline")
PIPELINE_PROJECT_DIR = Path(
    os.environ.get("PIPELINE_PROJECT_DIR", Path(__file__).resolve().parents[1])
)
PIPELINE_SCRIPTS = {
    "validate": "validate.py",
    "record_metrics": "record_metrics.py",
    "load_silver": "load_silver.py",
    "transform": "transform.py",
    "gold": "gold.py",
}
PIPELINE_JOB_TIMEOUT_SECONDS = 600
PIPELINE_LOG_LIMIT = 30_000
_pipeline_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipeline")
_pipeline_lock = threading.Lock()
_pipeline_jobs = {}
_active_pipeline_job_id = None
AUTO_PIPELINE_SECONDS = max(0, int(os.environ.get("AUTO_PIPELINE_SECONDS", "0") or "0"))
AUTO_WEATHER_SECONDS = max(60, int(os.environ.get("AUTO_WEATHER_SECONDS", "900") or "900"))


def _run_script_quiet(script_name, extra_args=()):
    command = [
        sys.executable,
        str(PIPELINE_PROJECT_DIR / "consumer" / script_name),
        *extra_args,
    ]
    completed = subprocess.run(
        command,
        cwd=str(PIPELINE_PROJECT_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=PIPELINE_JOB_TIMEOUT_SECONDS,
        check=False,
    )
    output = "\n".join(part for part in (completed.stdout, completed.stderr) if part).strip()
    if completed.returncode != 0 or "Connexion PostgreSQL impossible" in output:
        logger.warning("Auto-sync %s failed (rc=%s): %s", script_name, completed.returncode, output[-400:])
        return False
    return True


def _auto_pipeline_loop(interval_seconds, stop_event):
    consumer_proc = None
    last_weather_at = 0.0
    consumer_script = str(PIPELINE_PROJECT_DIR / "consumer" / "ais_consumer.py")

    def ensure_consumer():
        nonlocal consumer_proc
        if consumer_proc is not None and consumer_proc.poll() is None:
            return
        consumer_proc = subprocess.Popen(
            [sys.executable, consumer_script],
            cwd=str(PIPELINE_PROJECT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        logger.info("Auto-sync started ais_consumer.py (pid=%s)", consumer_proc.pid)

    try:
        ensure_consumer()
        if stop_event.wait(10):
            return
        while not stop_event.is_set():
            ensure_consumer()
            with _pipeline_lock:
                busy = _active_pipeline_job_id is not None
            if not busy:
                now = datetime.now(timezone.utc)
                date_str = now.strftime("%Y-%m-%d")
                hour_str = now.strftime("%H")
                bronze_file = (
                    PIPELINE_PROJECT_DIR
                    / "data"
                    / "bronze"
                    / f"date={date_str}"
                    / f"hour={hour_str}"
                    / "events.jsonl"
                )
                if bronze_file.is_file():
                    part_args = ("--date", date_str, "--hour", hour_str)
                    for key in ("validate", "record_metrics", "load_silver", "transform", "gold"):
                        if stop_event.is_set():
                            break
                        if not _run_script_quiet(PIPELINE_SCRIPTS[key], part_args):
                            break
                if not stop_event.is_set() and (now.timestamp() - last_weather_at) >= AUTO_WEATHER_SECONDS:
                    if _run_script_quiet("weather.py"):
                        last_weather_at = now.timestamp()
            stop_event.wait(interval_seconds)
    finally:
        if consumer_proc is not None and consumer_proc.poll() is None:
            consumer_proc.terminate()
            try:
                consumer_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                consumer_proc.kill()


@asynccontextmanager
async def _app_lifespan(_app: FastAPI):
    stop_event = threading.Event()
    worker = None
    if AUTO_PIPELINE_SECONDS > 0:
        worker = threading.Thread(
            target=_auto_pipeline_loop,
            args=(AUTO_PIPELINE_SECONDS, stop_event),
            name="auto-pipeline",
            daemon=True,
        )
        worker.start()
    try:
        yield
    finally:
        stop_event.set()
        if worker is not None:
            worker.join(timeout=10)


app = FastAPI(title="Tanger Med Live Radar API", version="1.0.0", lifespan=_app_lifespan)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_-]+$")
    full_name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    password: str = Field(min_length=6, max_length=200)


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=254)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=6, max_length=200)


class ForgotPasswordRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=6, max_length=200)


class GoogleAuthRequest(BaseModel):
    credential: str = Field(min_length=20, max_length=4096)


class AdminUserUpdateRequest(BaseModel):
    role: str | None = Field(default=None, pattern=r"^(admin|viewer)$")
    is_active: bool | None = None


class PartitionRequest(BaseModel):
    date: Date
    hour: int = Field(ge=0, le=23)


class PipelineSpecUpdate(BaseModel):
    expected_version: StrictInt = Field(ge=1)
    steps: list[dict]
    summary: str = Field(min_length=1, max_length=500)


class PipelineRollbackRequest(BaseModel):
    expected_version: StrictInt = Field(ge=1)


class AirflowAPIError(Exception):
    pass


def _airflow_get(path, params=None):
    url = f"{AIRFLOW_API_URL}/{path.lstrip('/')}"
    if params:
        url = f"{url}?{urlencode(params)}"
    headers = {"Accept": "application/json"}
    username = os.environ.get("AIRFLOW_USERNAME", "")
    password = os.environ.get("AIRFLOW_PASSWORD", "")
    if username or password:
        if not username or not password:
            raise AirflowAPIError(
                "Set both AIRFLOW_USERNAME and AIRFLOW_PASSWORD to enable Airflow basic authentication."
            )
        credentials = base64.b64encode(
            f"{username}:{password}".encode("utf-8")
        ).decode("ascii")
        headers["Authorization"] = f"Basic {credentials}"

    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=5) as response:
            return response.read().decode("utf-8")
    except HTTPError as exc:
        logger.warning("Airflow API returned HTTP %s for %s", exc.code, path)
        if exc.code in (401, 403):
            raise AirflowAPIError(
                "Airflow rejected the API request. Check API authentication and permissions."
            ) from exc
        if exc.code == 404:
            raise AirflowAPIError(
                "Airflow API endpoint or DAG was not found. Check the API version and DAG ID."
            ) from exc
        raise AirflowAPIError(f"Airflow API returned HTTP {exc.code}.") from exc
    except (URLError, TimeoutError, OSError) as exc:
        logger.warning("Could not reach Airflow API at %s: %s", AIRFLOW_API_URL, exc)
        raise AirflowAPIError(
            "Cannot reach Airflow. Start its webserver and verify AIRFLOW_API_URL."
        ) from exc


def _airflow_get_json(path, params=None):
    try:
        return json.loads(_airflow_get(path, params))
    except ValueError as exc:
        raise AirflowAPIError("Airflow returned an invalid JSON response.") from exc


def _raise_airflow_unavailable(exc):
    raise HTTPException(status_code=503, detail=str(exc)) from exc


def _airflow_parse_status(saved_at):
    response = {
        "status": "unknown",
        "last_parsed_time": None,
        "spec_saved_at": saved_at,
    }
    if saved_at is None:
        return response

    dag_id = quote(AIRFLOW_DAG_ID, safe="")
    try:
        details = _airflow_get_json(f"/dags/{dag_id}/details")
    except AirflowAPIError as exc:
        return {
            **response,
            "status": "unavailable",
            "detail": str(exc),
        }
    if not isinstance(details, dict):
        return {
            **response,
            "status": "unavailable",
            "detail": "Airflow returned an unexpected DAG details response.",
        }

    last_parsed_time = details.get("last_parsed_time")
    if not isinstance(last_parsed_time, str) or not last_parsed_time:
        return {
            **response,
            "status": "unavailable",
            "detail": "Airflow does not expose last_parsed_time for this DAG.",
        }
    try:
        parsed_at = datetime.fromisoformat(
            last_parsed_time.replace("Z", "+00:00")
        )
        saved_time = datetime.fromisoformat(saved_at.replace("Z", "+00:00"))
    except ValueError:
        logger.warning("Airflow or pipeline spec returned an invalid timestamp.")
        return {
            **response,
            "status": "unavailable",
            "detail": "Airflow returned an invalid last_parsed_time.",
        }

    if parsed_at.tzinfo is None:
        parsed_at = parsed_at.replace(tzinfo=timezone.utc)
    if saved_time.tzinfo is None:
        saved_time = saved_time.replace(tzinfo=timezone.utc)
    return {
        **response,
        "status": "synchronized" if parsed_at >= saved_time else "pending",
        "last_parsed_time": last_parsed_time,
    }


def _pipeline_spec_response(state):
    return {
        **state["spec"],
        "saved_at": state["metadata"]["saved_at"],
        "actor": state["metadata"]["actor"],
        "summary": state["metadata"]["summary"],
        "airflow_sync": _airflow_parse_status(
            state["metadata"]["saved_at"]
        ),
    }


def _raise_pipeline_store_error(exc):
    logger.exception("Could not read or write pipeline spec")
    raise HTTPException(
        status_code=500,
        detail="Could not read or write the pipeline specification.",
    ) from exc


def require_authenticated_user(request: FastAPIRequest) -> dict:
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, _ = _get_session_user(cur, request)
                return user
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Auth check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable.",
        ) from exc
    finally:
        if conn is not None:
            conn.close()


def require_admin_user(
    user: dict = Depends(require_authenticated_user),
) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )
    return user


@app.get("/api/pipeline/catalog")
def pipeline_catalog(_user: dict = Depends(require_authenticated_user)):
    return {"steps": copy.deepcopy(PIPELINE_CATALOG)}


@app.get("/api/pipeline/spec")
def get_pipeline_spec(_user: dict = Depends(require_authenticated_user)):
    try:
        state = get_pipeline_state(PIPELINE_SPEC_PATH, PIPELINE_HISTORY_DIR)
    except (OSError, PipelineSpecError) as exc:
        _raise_pipeline_store_error(exc)
    return _pipeline_spec_response(state)


@app.put("/api/pipeline/spec")
def update_pipeline_spec(
    request: PipelineSpecUpdate,
    current_user: dict = Depends(require_admin_user),
):
    try:
        state = save_pipeline_spec(
            request.steps,
            expected_version=request.expected_version,
            actor=current_user["username"],
            summary=request.summary,
            spec_path=PIPELINE_SPEC_PATH,
            history_dir=PIPELINE_HISTORY_DIR,
        )
    except SpecVersionConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Pipeline spec changed; reload it before saving.",
                "current_version": exc.current_version,
            },
        ) from exc
    except (InvalidPipelineSpecError, InvalidPipelineMetadataError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, PipelineSpecError) as exc:
        _raise_pipeline_store_error(exc)
    return _pipeline_spec_response(state)


@app.get("/api/pipeline/history")
def pipeline_history(_user: dict = Depends(require_authenticated_user)):
    try:
        return get_pipeline_history(PIPELINE_SPEC_PATH, PIPELINE_HISTORY_DIR)
    except (OSError, PipelineSpecError) as exc:
        _raise_pipeline_store_error(exc)


@app.get("/api/pipeline/anomalies")
def pipeline_anomalies(
    limit: int = Query(default=50, ge=1, le=200),
    _user: dict = Depends(require_authenticated_user),
):
    try:
        conn = connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT to_regclass('public.silver_anomalies');"
                )
                if cursor.fetchone()[0] is None:
                    return {"initialized": False, "anomalies": []}
                cursor.execute(
                    """
                    SELECT mmsi, from_event_id, to_event_id,
                           from_event_time, to_event_time,
                           distance_km, duration_seconds,
                           implied_speed_knots, partition_date, partition_hour
                    FROM silver_anomalies
                    ORDER BY partition_date DESC, partition_hour DESC,
                             implied_speed_knots DESC
                    LIMIT %s;
                    """,
                    (limit,),
                )
                columns = [column[0] for column in cursor.description]
                return {
                    "initialized": True,
                    "anomalies": [
                        dict(zip(columns, row))
                        for row in cursor.fetchall()
                    ],
                }
        finally:
            conn.close()
    except psycopg2.Error as exc:
        logger.exception("Could not read silver anomalies")
        raise HTTPException(
            status_code=500,
            detail="Could not read detected position anomalies.",
        ) from exc


@app.get("/api/pipeline/alerts")
def pipeline_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    _user: dict = Depends(require_authenticated_user),
):
    try:
        conn = connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT to_regclass('public.pipeline_alerts');"
                )
                if cursor.fetchone()[0] is None:
                    return {"initialized": False, "alerts": []}
                cursor.execute(
                    """
                    SELECT partition_date, partition_hour, zone_status,
                           vessel_count, threshold, recorded_at
                    FROM pipeline_alerts
                    ORDER BY partition_date DESC, partition_hour DESC,
                             recorded_at DESC
                    LIMIT %s;
                    """,
                    (limit,),
                )
                columns = [column[0] for column in cursor.description]
                return {
                    "initialized": True,
                    "alerts": [
                        dict(zip(columns, row))
                        for row in cursor.fetchall()
                    ],
                }
        finally:
            conn.close()
    except psycopg2.Error as exc:
        logger.exception("Could not read pipeline alerts")
        raise HTTPException(
            status_code=500,
            detail="Could not read pipeline zone alerts.",
        ) from exc


@app.post("/api/pipeline/rollback")
def rollback_pipeline(
    request: PipelineRollbackRequest,
    current_user: dict = Depends(require_admin_user),
):
    try:
        state = rollback_pipeline_spec(
            expected_version=request.expected_version,
            actor=current_user["username"],
            spec_path=PIPELINE_SPEC_PATH,
            history_dir=PIPELINE_HISTORY_DIR,
        )
    except SpecVersionConflict as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Pipeline spec changed; reload it before rollback.",
                "current_version": exc.current_version,
            },
        ) from exc
    except NoPreviousPipelineVersion as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except InvalidPipelineMetadataError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, PipelineSpecError) as exc:
        _raise_pipeline_store_error(exc)
    return _pipeline_spec_response(state)


def _read_rows(cursor, query):
    cursor.execute(query)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


SESSION_COOKIE_NAME = "radar_session"
SESSION_TTL_HOURS = 24


def _verify_scrypt_password(password: str, stored_hash: str) -> bool:
    try:
        alg, n_str, r_str, p_str, salt_hex, digest_hex = stored_hash.split("$")
        if alg != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_str),
            r=int(r_str),
            p=int(p_str),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False


def _hash_scrypt_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def _hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _log_auth_event(cur, username: str | None, event_type: str, client_ip: str | None, detail: str):
    cur.execute(
        """
        INSERT INTO auth_audit_log (event_time, username, event_type, client_ip, detail)
        VALUES (NOW(), %s, %s, %s, %s);
        """,
        (username, event_type, client_ip, detail),
    )


def _ensure_auth_schema(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            email TEXT,
            google_sub TEXT,
            role TEXT NOT NULL DEFAULT 'viewer' CHECK (role IN ('admin', 'viewer')),
            password_hash TEXT NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_login_at TIMESTAMPTZ
        );
        """
    )
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT;")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub TEXT;")
    cur.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS users_google_sub_idx ON users (google_sub) WHERE google_sub IS NOT NULL;"
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS user_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at TIMESTAMPTZ NOT NULL,
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            user_agent TEXT
        );
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_audit_log (
            id BIGSERIAL PRIMARY KEY,
            event_time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            username TEXT,
            event_type TEXT NOT NULL,
            client_ip TEXT,
            detail TEXT
        );
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at TIMESTAMPTZ NOT NULL,
            used_at TIMESTAMPTZ
        );
        """
    )


def _get_session_user(cur, request: FastAPIRequest):
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated.")
    token_hash = _hash_session_token(token)
    cur.execute(
        """
        SELECT u.id, u.username, u.full_name, u.email, u.role, u.created_at, u.last_login_at
        FROM user_sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = %s
          AND s.expires_at > NOW()
          AND u.is_active = TRUE;
        """,
        (token_hash,),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid.",
        )
    return {
        "id": row[0],
        "username": row[1],
        "full_name": row[2],
        "email": row[3],
        "role": row[4],
        "created_at": row[5].isoformat() if row[5] else None,
        "last_login_at": row[6].isoformat() if row[6] else None,
    }, token_hash


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, request: FastAPIRequest, response: Response):
    username = payload.username.strip()
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent", "")[:500]
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                cur.execute(
                    """
                    SELECT id, username, full_name, role, password_hash, is_active
                    FROM users
                    WHERE username = %s;
                    """,
                    (username,),
                )
                row = cur.fetchone()
                if not row or not row[5] or not _verify_scrypt_password(payload.password, row[4]):
                    _log_auth_event(cur, username, "login_failed", client_ip, "Invalid credentials")
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid username or password.",
                    )

                user_id, db_username, full_name, role, _, _ = row
                token = secrets.token_urlsafe(32)
                token_hash = _hash_session_token(token)
                expires_at = datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS)
                cur.execute(
                    """
                    INSERT INTO user_sessions (token_hash, user_id, created_at, expires_at, last_seen_at, user_agent)
                    VALUES (%s, %s, NOW(), %s, NOW(), %s);
                    """,
                    (token_hash, user_id, expires_at, user_agent),
                )
                cur.execute(
                    "UPDATE users SET last_login_at = NOW() WHERE id = %s;",
                    (user_id,),
                )
                _log_auth_event(cur, db_username, "login_success", client_ip, "Session created")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Auth login failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_HOURS * 3600,
        path="/",
    )
    return {
        "user": {
            "id": user_id,
            "username": db_username,
            "full_name": full_name,
            "role": role,
        }
    }


@app.get("/api/auth/me")
def auth_me(request: FastAPIRequest):
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, token_hash = _get_session_user(cur, request)
                cur.execute(
                    "UPDATE user_sessions SET last_seen_at = NOW() WHERE token_hash = %s;",
                    (token_hash,),
                )
                return {"authenticated": True, "user": user}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Auth session lookup failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.patch("/api/auth/profile")
def auth_update_profile(payload: ProfileUpdateRequest, request: FastAPIRequest):
    full_name = payload.full_name.strip()
    email = payload.email.strip() if payload.email else None
    client_ip = request.client.host if request.client else None
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, _ = _get_session_user(cur, request)
                cur.execute(
                    """
                    UPDATE users
                    SET full_name = %s, email = %s
                    WHERE id = %s
                    RETURNING id, username, full_name, email, role, created_at, last_login_at;
                    """,
                    (full_name, email, user["id"]),
                )
                row = cur.fetchone()
                _log_auth_event(cur, user["username"], "profile_updated", client_ip, "Profile fields updated")
                return {
                    "user": {
                        "id": row[0],
                        "username": row[1],
                        "full_name": row[2],
                        "email": row[3],
                        "role": row[4],
                        "created_at": row[5].isoformat() if row[5] else None,
                        "last_login_at": row[6].isoformat() if row[6] else None,
                    }
                }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Profile update failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.post("/api/auth/change-password")
def auth_change_password(payload: ChangePasswordRequest, request: FastAPIRequest):
    client_ip = request.client.host if request.client else None
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, current_token_hash = _get_session_user(cur, request)
                cur.execute("SELECT password_hash FROM users WHERE id = %s;", (user["id"],))
                row = cur.fetchone()
                if not row or not _verify_scrypt_password(payload.current_password, row[0]):
                    _log_auth_event(cur, user["username"], "password_change_failed", client_ip, "Wrong current password")
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Current password is incorrect.",
                    )
                new_hash = _hash_scrypt_password(payload.new_password)
                cur.execute("UPDATE users SET password_hash = %s WHERE id = %s;", (new_hash, user["id"]))
                cur.execute(
                    "DELETE FROM user_sessions WHERE user_id = %s AND token_hash <> %s;",
                    (user["id"], current_token_hash),
                )
                revoked = cur.rowcount
                _log_auth_event(
                    cur,
                    user["username"],
                    "password_changed",
                    client_ip,
                    f"Password updated; {revoked} other session(s) revoked",
                )
                return {"status": "password_updated", "revoked_other_sessions": revoked}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Password change failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.get("/api/auth/sessions")
def auth_list_sessions(request: FastAPIRequest):
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, current_token_hash = _get_session_user(cur, request)
                cur.execute(
                    """
                    SELECT token_hash, created_at, expires_at, last_seen_at, user_agent
                    FROM user_sessions
                    WHERE user_id = %s AND expires_at > NOW()
                    ORDER BY last_seen_at DESC;
                    """,
                    (user["id"],),
                )
                sessions = []
                for token_hash, created_at, expires_at, last_seen_at, user_agent in cur.fetchall():
                    sessions.append(
                        {
                            "session_id": token_hash[:12],
                            "created_at": created_at.isoformat() if created_at else None,
                            "expires_at": expires_at.isoformat() if expires_at else None,
                            "last_seen_at": last_seen_at.isoformat() if last_seen_at else None,
                            "user_agent": user_agent or "",
                            "is_current": token_hash == current_token_hash,
                        }
                    )
                return {"sessions": sessions}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Session listing failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.delete("/api/auth/sessions/{session_id}")
def auth_revoke_session(session_id: str, request: FastAPIRequest):
    if len(session_id) < 8:
        raise HTTPException(status_code=400, detail="Invalid session identifier.")
    client_ip = request.client.host if request.client else None
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, _ = _get_session_user(cur, request)
                cur.execute(
                    """
                    DELETE FROM user_sessions
                    WHERE user_id = %s AND token_hash LIKE %s;
                    """,
                    (user["id"], f"{session_id}%"),
                )
                if cur.rowcount == 0:
                    raise HTTPException(status_code=404, detail="Session not found.")
                _log_auth_event(cur, user["username"], "session_revoked", client_ip, f"Revoked {session_id}")
                return {"status": "revoked"}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Session revocation failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.post("/api/auth/logout-all")
def auth_logout_all(request: FastAPIRequest, response: Response):
    client_ip = request.client.host if request.client else None
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, _ = _get_session_user(cur, request)
                cur.execute("DELETE FROM user_sessions WHERE user_id = %s;", (user["id"],))
                revoked = cur.rowcount
                _log_auth_event(cur, user["username"], "logout_all", client_ip, f"Revoked {revoked} session(s)")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Logout-all failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "logged_out_all", "revoked_sessions": revoked}


@app.post("/api/auth/forgot-password")
def auth_forgot_password(payload: ForgotPasswordRequest, request: FastAPIRequest):
    username = payload.username.strip()
    client_ip = request.client.host if request.client else None
    dev_token = None
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                cur.execute(
                    "SELECT id, username FROM users WHERE LOWER(username) = LOWER(%s) AND is_active = TRUE;",
                    (username,),
                )
                row = cur.fetchone()
                if row:
                    raw_token = secrets.token_urlsafe(24)
                    token_hash = _hash_session_token(raw_token)
                    expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
                    cur.execute(
                        """
                        INSERT INTO password_reset_tokens (token_hash, user_id, expires_at)
                        VALUES (%s, %s, %s);
                        """,
                        (token_hash, row[0], expires_at),
                    )
                    _log_auth_event(cur, row[1], "password_reset_requested", client_ip, "Reset token created (15m)")
                    logger.info("Password reset requested for %s (token valid 15m)", row[1])
                    dev_token = raw_token
                else:
                    _log_auth_event(cur, username, "password_reset_unknown", client_ip, "Unknown account")
    except Exception as exc:
        logger.exception("Forgot password failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()

    resp = {
        "message": "If this account exists, a password reset token has been generated (valid for 15 minutes)."
    }
    if dev_token and os.environ.get("PGHOST", "localhost") in {"localhost", "127.0.0.1"}:
        resp["dev_reset_token"] = dev_token
    return resp


@app.post("/api/auth/reset-password")
def auth_reset_password(payload: ResetPasswordRequest, request: FastAPIRequest):
    client_ip = request.client.host if request.client else None
    token_hash = _hash_session_token(payload.token.strip())
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                cur.execute(
                    """
                    SELECT t.user_id, u.username
                    FROM password_reset_tokens t
                    JOIN users u ON u.id = t.user_id
                    WHERE t.token_hash = %s
                      AND t.used_at IS NULL
                      AND t.expires_at > NOW()
                      AND u.is_active = TRUE;
                    """,
                    (token_hash,),
                )
                row = cur.fetchone()
                if not row:
                    _log_auth_event(cur, None, "password_reset_invalid", client_ip, "Invalid or expired reset token")
                    raise HTTPException(status_code=400, detail="Invalid or expired reset token.")
                new_hash = _hash_scrypt_password(payload.new_password)
                cur.execute("UPDATE users SET password_hash = %s WHERE id = %s;", (new_hash, row[0]))
                cur.execute("UPDATE password_reset_tokens SET used_at = NOW() WHERE token_hash = %s;", (token_hash,))
                cur.execute("DELETE FROM user_sessions WHERE user_id = %s;", (row[0],))
                _log_auth_event(cur, row[1], "password_reset_completed", client_ip, "Password reset; all sessions revoked")
                return {"status": "password_reset"}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Reset password failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.get("/api/auth/audit-log")
def auth_audit_log(request: FastAPIRequest, limit: int = Query(default=30, ge=1, le=200)):
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, _ = _get_session_user(cur, request)
                if user["role"] == "admin":
                    cur.execute(
                        """
                        SELECT id, event_time, username, event_type, client_ip, detail
                        FROM auth_audit_log
                        ORDER BY event_time DESC
                        LIMIT %s;
                        """,
                        (limit,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, event_time, username, event_type, client_ip, detail
                        FROM auth_audit_log
                        WHERE username = %s
                        ORDER BY event_time DESC
                        LIMIT %s;
                        """,
                        (user["username"], limit),
                    )
                events = [
                    {
                        "id": r[0],
                        "event_time": r[1].isoformat() if r[1] else None,
                        "username": r[2],
                        "event_type": r[3],
                        "client_ip": r[4],
                        "detail": r[5],
                    }
                    for r in cur.fetchall()
                ]
                return {"events": events}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Audit log fetch failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.get("/api/admin/users")
def admin_list_users(request: FastAPIRequest):
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                user, _ = _get_session_user(cur, request)
                if user["role"] != "admin":
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required.")
                cur.execute(
                    """
                    SELECT id, username, full_name, email, role, is_active, created_at, last_login_at
                    FROM users
                    ORDER BY id ASC;
                    """
                )
                users = [
                    {
                        "id": r[0],
                        "username": r[1],
                        "full_name": r[2],
                        "email": r[3],
                        "role": r[4],
                        "is_active": r[5],
                        "created_at": r[6].isoformat() if r[6] else None,
                        "last_login_at": r[7].isoformat() if r[7] else None,
                    }
                    for r in cur.fetchall()
                ]
                return {"users": users}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Admin list users failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.patch("/api/admin/users/{target_user_id}")
def admin_update_user(target_user_id: int, payload: AdminUserUpdateRequest, request: FastAPIRequest):
    client_ip = request.client.host if request.client else None
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                actor, _ = _get_session_user(cur, request)
                if actor["role"] != "admin":
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required.")
                if target_user_id == actor["id"] and payload.is_active is False:
                    raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")
                if target_user_id == actor["id"] and payload.role is not None and payload.role != "admin":
                    raise HTTPException(status_code=400, detail="You cannot remove your own admin role.")
                cur.execute(
                    "SELECT username, role, is_active FROM users WHERE id = %s;",
                    (target_user_id,),
                )
                existing = cur.fetchone()
                if not existing:
                    raise HTTPException(status_code=404, detail="User not found.")
                new_role = payload.role if payload.role is not None else existing[1]
                new_active = payload.is_active if payload.is_active is not None else existing[2]
                cur.execute(
                    """
                    UPDATE users
                    SET role = %s, is_active = %s
                    WHERE id = %s
                    RETURNING id, username, full_name, email, role, is_active, created_at, last_login_at;
                    """,
                    (new_role, new_active, target_user_id),
                )
                r = cur.fetchone()
                if not new_active:
                    cur.execute("DELETE FROM user_sessions WHERE user_id = %s;", (target_user_id,))
                _log_auth_event(
                    cur,
                    existing[0],
                    "admin_user_updated",
                    client_ip,
                    f"By {actor['username']}: role={new_role}, active={new_active}",
                )
                return {
                    "user": {
                        "id": r[0],
                        "username": r[1],
                        "full_name": r[2],
                        "email": r[3],
                        "role": r[4],
                        "is_active": r[5],
                        "created_at": r[6].isoformat() if r[6] else None,
                        "last_login_at": r[7].isoformat() if r[7] else None,
                    }
                }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Admin update user failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def auth_register(payload: RegisterRequest, request: FastAPIRequest, response: Response):
    username = payload.username.strip().lower()
    full_name = payload.full_name.strip()
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent", "")[:500]
    password_hash = _hash_scrypt_password(payload.password)
    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                cur.execute("SELECT 1 FROM users WHERE LOWER(username) = %s;", (username,))
                if cur.fetchone():
                    _log_auth_event(cur, username, "register_conflict", client_ip, "Username already exists")
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Username already exists.",
                    )
                cur.execute(
                    """
                    INSERT INTO users (username, full_name, role, password_hash, is_active, created_at, last_login_at)
                    VALUES (%s, %s, 'viewer', %s, TRUE, NOW(), NOW())
                    RETURNING id, username, full_name, role;
                    """,
                    (username, full_name, password_hash),
                )
                user_id, db_username, db_full_name, role = cur.fetchone()
                token = secrets.token_urlsafe(32)
                token_hash = _hash_session_token(token)
                expires_at = datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS)
                cur.execute(
                    """
                    INSERT INTO user_sessions (token_hash, user_id, created_at, expires_at, last_seen_at, user_agent)
                    VALUES (%s, %s, NOW(), %s, NOW(), %s);
                    """,
                    (token_hash, user_id, expires_at, user_agent),
                )
                _log_auth_event(cur, db_username, "register_success", client_ip, "Account created")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Auth registration failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_HOURS * 3600,
        path="/",
    )
    return {
        "user": {
            "id": user_id,
            "username": db_username,
            "full_name": db_full_name,
            "role": role,
        }
    }


@app.get("/api/auth/config")
def auth_config():
    return {
        "google_client_id": os.environ.get("GOOGLE_CLIENT_ID", "").strip(),
    }


@app.post("/api/auth/google")
def auth_google(payload: GoogleAuthRequest, request: FastAPIRequest, response: Response):
    google_client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    if not google_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Sign-In is not configured yet. Set GOOGLE_CLIENT_ID in .env and restart the API.",
        )
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent", "")[:500]
    try:
        tokeninfo_url = f"https://oauth2.googleapis.com/tokeninfo?{urlencode({'id_token': payload.credential})}"
        with urlopen(tokeninfo_url, timeout=10) as resp:
            info = json.loads(resp.read().decode("utf-8"))
    except (HTTPError, URLError, ValueError) as exc:
        logger.warning("Google token verification failed: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid Google credential.") from exc

    if info.get("aud") != google_client_id or str(info.get("email_verified")).lower() != "true":
        raise HTTPException(status_code=401, detail="Google token audience or email verification failed.")

    google_sub = str(info.get("sub") or "").strip()
    email = str(info.get("email") or "").strip().lower()
    full_name = str(info.get("name") or email.split("@")[0] or "Google User").strip()[:120]
    if not google_sub or not email:
        raise HTTPException(status_code=401, detail="Incomplete Google account profile.")

    conn = None
    try:
        conn = connect()
        with conn:
            with conn.cursor() as cur:
                _ensure_auth_schema(cur)
                cur.execute(
                    """
                    SELECT id, username, full_name, email, role, is_active
                    FROM users
                    WHERE google_sub = %s OR LOWER(email) = %s
                    ORDER BY (google_sub = %s) DESC
                    LIMIT 1;
                    """,
                    (google_sub, email, google_sub),
                )
                row = cur.fetchone()
                if row:
                    if not row[5]:
                        _log_auth_event(cur, row[1], "login_google_blocked", client_ip, "Account disabled")
                        raise HTTPException(status_code=403, detail="Account is disabled.")
                    user_id, db_username, db_full_name, db_email, role, _ = row
                    cur.execute(
                        "UPDATE users SET google_sub = %s, email = COALESCE(email, %s), last_login_at = NOW() WHERE id = %s;",
                        (google_sub, email, user_id),
                    )
                    db_email = db_email or email
                else:
                    base_username = re.sub(r"[^a-z0-9_-]", "", email.split("@")[0].lower())[:30] or "googleuser"
                    candidate = base_username
                    suffix = 1
                    while True:
                        cur.execute("SELECT 1 FROM users WHERE LOWER(username) = %s;", (candidate,))
                        if not cur.fetchone():
                            break
                        suffix += 1
                        candidate = f"{base_username}{suffix}"
                    unusable_hash = _hash_scrypt_password(secrets.token_urlsafe(32))
                    cur.execute(
                        """
                        INSERT INTO users (username, full_name, email, google_sub, role, password_hash, is_active, created_at, last_login_at)
                        VALUES (%s, %s, %s, %s, 'viewer', %s, TRUE, NOW(), NOW())
                        RETURNING id, username, full_name, email, role;
                        """,
                        (candidate, full_name, email, google_sub, unusable_hash),
                    )
                    user_id, db_username, db_full_name, db_email, role = cur.fetchone()

                token = secrets.token_urlsafe(32)
                token_hash = _hash_session_token(token)
                expires_at = datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS)
                cur.execute(
                    """
                    INSERT INTO user_sessions (token_hash, user_id, created_at, expires_at, last_seen_at, user_agent)
                    VALUES (%s, %s, NOW(), %s, NOW(), %s);
                    """,
                    (token_hash, user_id, expires_at, user_agent),
                )
                _log_auth_event(cur, db_username, "login_google_success", client_ip, f"Google account {email}")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Google auth failed")
        raise HTTPException(status_code=503, detail=f"Auth database error: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_HOURS * 3600,
        path="/",
    )
    return {
        "user": {
            "id": user_id,
            "username": db_username,
            "full_name": db_full_name,
            "email": db_email,
            "role": role,
        }
    }


@app.post("/api/auth/logout")
def auth_logout(request: FastAPIRequest, response: Response):
    token = request.cookies.get(SESSION_COOKIE_NAME)
    client_ip = request.client.host if request.client else None
    if token:
        token_hash = _hash_session_token(token)
        conn = None
        try:
            conn = connect()
            with conn:
                with conn.cursor() as cur:
                    _ensure_auth_schema(cur)
                    cur.execute(
                        """
                        DELETE FROM user_sessions
                        WHERE token_hash = %s
                        RETURNING user_id;
                        """,
                        (token_hash,),
                    )
                    deleted = cur.fetchone()
                    username = None
                    if deleted:
                        cur.execute("SELECT username FROM users WHERE id = %s;", (deleted[0],))
                        user_row = cur.fetchone()
                        username = user_row[0] if user_row else None
                    _log_auth_event(cur, username, "logout", client_ip, "Session closed")
        except Exception:
            logger.exception("Auth logout error")
        finally:
            if conn is not None:
                conn.close()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@app.get("/api/health")
def health():
    try:
        conn = connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1;")
        finally:
            conn.close()
    except psycopg2.Error as exc:
        logger.exception("Database health check failed")
        raise HTTPException(
            status_code=503, detail="PostgreSQL is unavailable"
        ) from exc
    return {"status": "ok"}


@app.get("/api/dashboard")
def dashboard_data(_user: dict = Depends(require_authenticated_user)):
    try:
        conn = connect()
        try:
            with conn.cursor() as cursor:
                vessels = _read_rows(
                    cursor,
                    """
                    SELECT mmsi, event_time, lat, lon, speed_kmh,
                           distance_port_km, zone_status
                    FROM gold_latest_position
                    WHERE lat IS NOT NULL AND lon IS NOT NULL
                    ORDER BY event_time DESC;
                    """,
                )
                zones = _read_rows(
                    cursor,
                    """
                    SELECT zone_status, count(*) AS positions,
                           count(DISTINCT mmsi) AS distinct_vessels
                    FROM gold_latest_position
                    GROUP BY zone_status
                    ORDER BY positions DESC;
                    """,
                )
                traffic = _read_rows(
                    cursor,
                    """
                    SELECT hour, positions, distinct_vessels
                    FROM gold_hourly_traffic
                    ORDER BY hour;
                    """,
                )
                weather_rows = _read_rows(
                    cursor,
                    """
                    SELECT observed_at, temperature_c, wind_speed_kmh, wind_gusts_kmh,
                           wind_dir_deg, wave_height_m, wave_dir_deg, wave_period_s,
                           conditions
                    FROM weather_observations
                    ORDER BY observed_at DESC
                    LIMIT 168;
                    """,
                )
                pipeline_stages = _read_rows(
                    cursor,
                    """
                    SELECT 'Silver validation' AS stage, 'silver_positions' AS output,
                           count(*) AS records, max(event_time) AS latest_at
                    FROM silver_positions
                    UNION ALL
                    SELECT 'Business enrichment', 'silver_enriched',
                           count(*), max(event_time)
                    FROM silver_enriched
                    UNION ALL
                    SELECT 'Gold radar', 'gold_latest_position',
                           count(*), max(event_time)
                    FROM gold_latest_position
                    UNION ALL
                    SELECT 'Hourly Gold', 'gold_hourly_traffic',
                           count(*), max(hour)::timestamptz
                    FROM gold_hourly_traffic
                    UNION ALL
                    SELECT 'Weather (parallel)', 'weather_observations',
                           count(*), max(observed_at)
                    FROM weather_observations;
                    """,
                )
        finally:
            conn.close()
    except psycopg2.Error as exc:
        logger.exception("Dashboard data query failed")
        raise HTTPException(
            status_code=503,
            detail="Could not read dashboard data; verify the Gold and weather tables exist",
        ) from exc

    return {
        "updated_at": datetime.now(timezone.utc),
        "vessels": vessels,
        "zones": zones,
        "traffic": traffic,
        "weather": weather_rows[0] if weather_rows else None,
        "weather_history": list(reversed(weather_rows)),
        "pipeline": {
            "schedule": "Hourly via Airflow",
            "contract": "Dynamic YAML contract with quarantine",
            "processing": "Partitioned processing with idempotent event_id writes",
            "stages": pipeline_stages,
        },
    }


@app.get("/api/pipeline/metrics")
def pipeline_metrics(
    limit: int = Query(default=20, ge=1, le=100),
    _user: dict = Depends(require_authenticated_user),
):
    try:
        conn = connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT to_regclass('public.pipeline_run_metrics');")
                if cursor.fetchone()[0] is None:
                    return {"initialized": False, "metrics": []}
                cursor.execute(
                    """
                    SELECT id, recorded_at, partition_date, partition_hour,
                           rows_read, valid_rows, quarantined_rows, quality_score
                    FROM pipeline_run_metrics
                    ORDER BY recorded_at DESC, id DESC
                    LIMIT %s;
                    """,
                    (limit,),
                )
                columns = [column[0] for column in cursor.description]
                metrics = [
                    dict(zip(columns, row)) for row in cursor.fetchall()
                ]
        finally:
            conn.close()
    except psycopg2.Error as exc:
        logger.exception("Pipeline metrics query failed")
        raise HTTPException(
            status_code=503,
            detail="Could not read pipeline metrics from PostgreSQL",
        ) from exc
    return {"initialized": True, "metrics": metrics}


@app.get("/api/pipeline/quarantine-reasons")
def quarantine_reasons(
    limit: int = Query(default=50, ge=1, le=500),
    _user: dict = Depends(require_authenticated_user),
):
    from collections import Counter

    quarantine_dir = PIPELINE_PROJECT_DIR / "data" / "quarantine"
    counts = Counter()
    if not quarantine_dir.is_dir():
        return {"initialized": False, "reasons": []}

    try:
        files = sorted(
            quarantine_dir.glob("date=*/hour=*/quarantine.jsonl"),
            reverse=True,
        )
        for file_path in files:
            with file_path.open("r", encoding="utf-8") as stream:
                for line in stream:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        counts["invalid_json"] += 1
                        continue
                    reasons = record.get("_reasons", [])
                    if isinstance(reasons, list):
                        for reason in reasons:
                            if isinstance(reason, str):
                                counts[reason.split(":")[0]] += 1
            if sum(counts.values()) >= limit:
                break
    except (OSError, UnicodeError) as exc:
        logger.exception("Could not read quarantine reason files")
        raise HTTPException(
            status_code=500,
            detail="Impossible de lire les motifs de quarantaine.",
        ) from exc

    return {
        "initialized": True,
        "reasons": [
            {"reason": reason, "count": count}
            for reason, count in counts.most_common(limit)
        ],
    }


@app.get("/api/airflow/runs")
def airflow_runs(
    limit: int = Query(default=10, ge=1, le=50),
    _user: dict = Depends(require_authenticated_user),
):
    dag_id = quote(AIRFLOW_DAG_ID, safe="")
    try:
        result = _airflow_get_json(
            f"dags/{dag_id}/dagRuns",
            {"limit": limit, "order_by": "-execution_date"},
        )
    except AirflowAPIError as exc:
        _raise_airflow_unavailable(exc)
    return {
        "dag_id": AIRFLOW_DAG_ID,
        "runs": result.get("dag_runs", []),
    }


@app.get("/api/airflow/runs/{dag_run_id}/tasks")
def airflow_tasks(
    dag_run_id: str,
    _user: dict = Depends(require_authenticated_user),
):
    dag_id = quote(AIRFLOW_DAG_ID, safe="")
    run_id = quote(dag_run_id, safe="")
    try:
        result = _airflow_get_json(
            f"dags/{dag_id}/dagRuns/{run_id}/taskInstances",
            {"limit": 100},
        )
    except AirflowAPIError as exc:
        _raise_airflow_unavailable(exc)
    return {"tasks": result.get("task_instances", [])}


@app.get("/api/airflow/runs/{dag_run_id}/tasks/{task_id}/logs")
def airflow_task_logs(
    dag_run_id: str,
    task_id: str,
    try_number: int = Query(default=1, ge=1),
    _user: dict = Depends(require_authenticated_user),
):
    dag_id = quote(AIRFLOW_DAG_ID, safe="")
    run_id = quote(dag_run_id, safe="")
    encoded_task_id = quote(task_id, safe="")
    path = (
        f"dags/{dag_id}/dagRuns/{run_id}/taskInstances/"
        f"{encoded_task_id}/logs/{try_number}"
    )
    try:
        response_body = _airflow_get(path, {"full_content": "true"})
    except AirflowAPIError as exc:
        _raise_airflow_unavailable(exc)

    try:
        payload = json.loads(response_body)
    except ValueError:
        payload = {"content": response_body}

    content = payload.get("content", "") if isinstance(payload, dict) else response_body
    if isinstance(content, list):
        content = "\n".join(str(line) for line in content)
    content = str(content)
    truncated = len(content) > 30_000
    if truncated:
        content = content[-30_000:]
    return {
        "dag_id": AIRFLOW_DAG_ID,
        "dag_run_id": dag_run_id,
        "task_id": task_id,
        "try_number": try_number,
        "content": content,
        "truncated": truncated,
    }


def _append_job_log(job_id, text):
    with _pipeline_lock:
        job = _pipeline_jobs[job_id]
        job["logs"] = (job["logs"] + text)[-PIPELINE_LOG_LIMIT:]


def _run_pipeline_step(job_id, step_name, script_name, partition):
    command = [
        sys.executable,
        str(PIPELINE_PROJECT_DIR / "consumer" / script_name),
        "--date",
        partition.date.isoformat(),
        "--hour",
        f"{partition.hour:02d}",
    ]
    with _pipeline_lock:
        job = _pipeline_jobs[job_id]
        job["current_step"] = step_name
        job["steps"].append(
            {"name": step_name, "status": "running", "exit_code": None, "output": ""}
        )
    _append_job_log(job_id, f"$ {' '.join(command)}\n")

    try:
        completed = subprocess.run(
            command,
            cwd=str(PIPELINE_PROJECT_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=PIPELINE_JOB_TIMEOUT_SECONDS,
            check=False,
        )
        output = "\n".join(
            part for part in (completed.stdout, completed.stderr) if part
        ).strip()
    except subprocess.TimeoutExpired as exc:
        output = "\n".join(
            part
            for part in (str(exc.stdout or ""), str(exc.stderr or ""))
            if part
        ).strip()
        with _pipeline_lock:
            step = _pipeline_jobs[job_id]["steps"][-1]
            step.update(status="failed", output=output)
        if output:
            _append_job_log(job_id, output + "\n")
        raise RuntimeError(
            f"{step_name} exceeded the {PIPELINE_JOB_TIMEOUT_SECONDS}-second timeout."
        ) from exc
    except OSError as exc:
        with _pipeline_lock:
            step = _pipeline_jobs[job_id]["steps"][-1]
            step.update(status="failed", output=str(exc))
        _append_job_log(job_id, f"ERROR: {exc}\n")
        raise RuntimeError(f"Could not start {step_name}.") from exc

    with _pipeline_lock:
        step = _pipeline_jobs[job_id]["steps"][-1]
        command_failed = (
            completed.returncode != 0
            or "Connexion PostgreSQL impossible" in output
        )
        step.update(
            status="failed" if command_failed else "succeeded",
            exit_code=completed.returncode,
            output=output[-PIPELINE_LOG_LIMIT:],
        )
    if output:
        _append_job_log(job_id, output + "\n")
    if completed.returncode != 0:
        raise RuntimeError(f"{step_name} exited with code {completed.returncode}.")
    if "Connexion PostgreSQL impossible" in output:
        raise RuntimeError(f"{step_name} reported that PostgreSQL is unavailable.")
    return output


def _execute_pipeline_job(job_id, mode, partition):
    global _active_pipeline_job_id
    with _pipeline_lock:
        _pipeline_jobs[job_id]["state"] = "running"

    try:
        if mode == "backfill":
            step_names = [
                ("Validate Bronze → Silver", PIPELINE_SCRIPTS["validate"]),
                ("Record pipeline quality metrics", PIPELINE_SCRIPTS["record_metrics"]),
                ("Load Silver to PostgreSQL", PIPELINE_SCRIPTS["load_silver"]),
                ("Enrich Silver", PIPELINE_SCRIPTS["transform"]),
                ("Refresh Gold", PIPELINE_SCRIPTS["gold"]),
            ]
            for step_name, script_name in step_names:
                _run_pipeline_step(job_id, step_name, script_name, partition)
            result = {
                "message": (
                    f"Pipeline completed for {partition.date.isoformat()} "
                    f"hour {partition.hour:02d} UTC."
                )
            }
        elif mode == "idempotence":
            script_name = PIPELINE_SCRIPTS["load_silver"]
            first_output = _run_pipeline_step(
                job_id, "First Silver load", script_name, partition
            )
            second_output = _run_pipeline_step(
                job_id, "Repeat Silver load", script_name, partition
            )
            first_count = re.search(
                r"Nouvelles lignes inserees\s*:\s*(\d+)", first_output, re.IGNORECASE
            )
            second_count = re.search(
                r"Nouvelles lignes inserees\s*:\s*(\d+)",
                second_output,
                re.IGNORECASE,
            )
            if not first_count or not second_count:
                raise RuntimeError(
                    "Could not read the inserted-row count from load_silver.py output."
                )
            result = {
                "first_inserted": int(first_count.group(1)),
                "second_inserted": int(second_count.group(1)),
                "idempotent": int(second_count.group(1)) == 0,
            }
        else:
            raise RuntimeError("Unknown pipeline operation.")

        with _pipeline_lock:
            job = _pipeline_jobs[job_id]
            job.update(state="succeeded", current_step=None, result=result)
    except Exception as exc:
        logger.exception("Pipeline job %s failed during %s", job_id, mode)
        with _pipeline_lock:
            job = _pipeline_jobs[job_id]
            job.update(state="failed", current_step=None, error=str(exc))
        _append_job_log(job_id, f"ERROR: {exc}\n")
    finally:
        with _pipeline_lock:
            if _active_pipeline_job_id == job_id:
                _active_pipeline_job_id = None


def _pipeline_job_snapshot(job_id):
    with _pipeline_lock:
        job = _pipeline_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Pipeline job not found.")
        return {
            **job,
            "steps": [dict(step) for step in job["steps"]],
        }


def _require_partition_file(mode, request):
    date_part = f"date={request.date.isoformat()}"
    hour_part = f"hour={request.hour:02d}"
    file_name = "silver.jsonl" if mode == "idempotence" else "events.jsonl"
    layer = "silver" if mode == "idempotence" else "bronze"
    partition_file = (
        PIPELINE_PROJECT_DIR / "data" / layer / date_part / hour_part / file_name
    )
    if not partition_file.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"No {layer.title()} file exists for this UTC partition.",
        )


def _start_pipeline_job(mode, request):
    global _active_pipeline_job_id
    _require_partition_file(mode, request)
    with _pipeline_lock:
        if _active_pipeline_job_id is not None:
            active_job = _pipeline_jobs.get(_active_pipeline_job_id, {})
            if active_job.get("state") in {"queued", "running"}:
                raise HTTPException(
                    status_code=409,
                    detail="Another pipeline operation is already running.",
                )
        job_id = uuid.uuid4().hex
        if len(_pipeline_jobs) >= 50:
            for old_id in list(_pipeline_jobs):
                if old_id != _active_pipeline_job_id and len(_pipeline_jobs) >= 50:
                    del _pipeline_jobs[old_id]
        _pipeline_jobs[job_id] = {
            "job_id": job_id,
            "operation": mode,
            "date": request.date.isoformat(),
            "hour": request.hour,
            "state": "queued",
            "current_step": None,
            "steps": [],
            "logs": "",
            "result": None,
            "error": None,
        }
        _active_pipeline_job_id = job_id
    try:
        _pipeline_executor.submit(
            _execute_pipeline_job,
            job_id,
            mode,
            request,
        )
    except RuntimeError as exc:
        with _pipeline_lock:
            _pipeline_jobs[job_id].update(state="failed", error="Could not queue job.")
            _active_pipeline_job_id = None
        logger.exception("Could not queue pipeline job %s", job_id)
        raise HTTPException(
            status_code=503, detail="Could not queue pipeline operation."
        ) from exc
    return _pipeline_job_snapshot(job_id)


@app.post(
    "/api/pipeline/backfill",
    status_code=status.HTTP_202_ACCEPTED,
)
def start_partition_backfill(
    request: PartitionRequest,
    _admin: dict = Depends(require_admin_user),
):
    return _start_pipeline_job("backfill", request)


@app.post(
    "/api/pipeline/idempotence",
    status_code=status.HTTP_202_ACCEPTED,
)
def start_idempotence_check(
    request: PartitionRequest,
    _admin: dict = Depends(require_admin_user),
):
    return _start_pipeline_job("idempotence", request)


@app.get("/api/pipeline/jobs/{job_id}")
def get_pipeline_job(
    job_id: str,
    _user: dict = Depends(require_authenticated_user),
):
    return _pipeline_job_snapshot(job_id)
