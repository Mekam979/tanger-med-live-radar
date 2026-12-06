import base64
import logging
import os
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import psycopg2
from fastapi import FastAPI, HTTPException, Query

from consumer.db_config import connect

logger = logging.getLogger(__name__)
app = FastAPI(title="Tanger Med Live Radar API", version="1.0.0")
AIRFLOW_API_URL = os.environ.get(
    "AIRFLOW_API_URL", "http://host.docker.internal:8081/api/v1"
).rstrip("/")
AIRFLOW_DAG_ID = os.environ.get("AIRFLOW_DAG_ID", "tanger_med_pipeline")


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
    import json

    try:
        return json.loads(_airflow_get(path, params))
    except ValueError as exc:
        raise AirflowAPIError("Airflow returned an invalid JSON response.") from exc


def _raise_airflow_unavailable(exc):
    raise HTTPException(status_code=503, detail=str(exc)) from exc


def _read_rows(cursor, query):
    cursor.execute(query)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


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
def dashboard_data():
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
                           wave_height_m, wave_period_s, conditions
                    FROM weather_observations
                    ORDER BY observed_at DESC
                    LIMIT 1;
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
        "pipeline": {
            "schedule": "Hourly via Airflow",
            "contract": "Dynamic YAML contract with quarantine",
            "processing": "Idempotent writes; each run rescans Bronze partitions",
            "stages": pipeline_stages,
        },
    }


@app.get("/api/airflow/runs")
def airflow_runs(limit: int = Query(default=10, ge=1, le=50)):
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
def airflow_tasks(dag_run_id: str):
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
        import json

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
