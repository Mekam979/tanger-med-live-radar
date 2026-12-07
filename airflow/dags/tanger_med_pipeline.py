"""
Tanger Med Live Radar - Hourly pipeline DAG (Airflow)
Chain : validate (Bronze -> Silver, dynamic contract)
     >> record_metrics (validation quality metrics -> PostgreSQL)
     >> load (Silver -> PostgreSQL)
     >> transform (business enrichment)
     >> gold (aggregations)

Each scheduled run processes the UTC partition in data_interval_start.
catchup=False avoids an automatic backlog; use Airflow's backfill command
to replay an explicit range. The consumer (WebSocket) runs outside Airflow:
it is a continuous stream, not a batch job.
"""
import logging
import shlex
from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.bash import BashOperator

from consumer.pipeline_catalog import build_task_plan, load_pipeline_spec

PROJECT = "/opt/airflow/project/consumer"
PARTITION_ARGS = (
    "--date {{ data_interval_start.strftime('%Y-%m-%d') }} "
    "--hour {{ data_interval_start.strftime('%H') }}"
)
logger = logging.getLogger(__name__)
pipeline_spec = load_pipeline_spec(logger=logger)
task_plan = build_task_plan(pipeline_spec)

default_args = {
    "owner": "tanger-med",
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}

with DAG(
    dag_id="tanger_med_pipeline",
    description="Hourly partitioned AIS pipeline: Bronze -> Silver -> Gold",
    schedule="@hourly",
    start_date=datetime(2026, 12, 5, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["tanger-med", "ais", "dataops"],
) as dag:

    tasks = {}
    for step in task_plan:
        command = f"python {PROJECT}/{step['script']}"
        if step["partitioned"]:
            command = f"{command} {PARTITION_ARGS}"
        for parameter_name, flag in step["cli_params"].items():
            value = shlex.quote(str(step["params"][parameter_name]))
            command = f"{command} {flag} {value}"

        operator_options = {}
        timeout_seconds = step["params"]["timeout_seconds"]
        if timeout_seconds:
            operator_options["execution_timeout"] = timedelta(
                seconds=timeout_seconds
            )
        tasks[step["id"]] = BashOperator(
            task_id=step["id"],
            bash_command=command,
            **operator_options,
        )

    for step in task_plan:
        for dependency in step["depends_on"]:
            tasks[dependency] >> tasks[step["id"]]
