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
from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT = "/opt/airflow/project/consumer"
PARTITION_ARGS = (
    "--date {{ data_interval_start.strftime('%Y-%m-%d') }} "
    "--hour {{ data_interval_start.strftime('%H') }}"
)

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

    validate = BashOperator(
        task_id="validate_bronze_to_silver",
        bash_command=f"python {PROJECT}/validate.py {PARTITION_ARGS}",
    )
    record_metrics = BashOperator(
        task_id="record_pipeline_metrics",
        bash_command=f"python {PROJECT}/record_metrics.py {PARTITION_ARGS}",
    )
    load = BashOperator(
        task_id="load_silver_to_postgres",
        bash_command=f"python {PROJECT}/load_silver.py {PARTITION_ARGS}",
    )
    transform = BashOperator(
        task_id="transform_enrich",
        bash_command=f"python {PROJECT}/transform.py {PARTITION_ARGS}",
    )
    gold = BashOperator(
        task_id="build_gold",
        bash_command=f"python {PROJECT}/gold.py {PARTITION_ARGS}",
    )
    weather = BashOperator(
        task_id="fetch_weather",
        bash_command=f"python {PROJECT}/weather.py",
    )

    validate >> record_metrics >> load >> transform >> gold
    # fetch_weather is INDEPENDENT (external source): it runs in parallel,
    # it does not wait for the AIS chain and the chain does not wait for it.
