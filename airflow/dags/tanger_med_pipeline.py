"""
Tanger Med Live Radar - Hourly pipeline DAG (Airflow)
Chain : validate (Bronze -> Silver, dynamic contract)
     >> load (Silver -> PostgreSQL)
     >> transform (business enrichment)
     >> gold (aggregations)

Backfill BY DESIGN : every run re-scans ALL Bronze partitions, and every
load is idempotent (ON CONFLICT DO NOTHING / DO UPDATE). A missed hour is
therefore recovered automatically by the next run - no duplicates, no loss.
The consumer (WebSocket) runs outside Airflow : it is a continuous stream,
not a batch job.
"""
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT = "/opt/airflow/project/consumer"

default_args = {
    "owner": "tanger-med",
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}

with DAG(
    dag_id="tanger_med_pipeline",
    description="AIS pipeline: Bronze -> Silver -> PostgreSQL -> Enriched -> Gold",
    schedule="@hourly",
    start_date=datetime(2026, 12, 5),
    catchup=False,
    default_args=default_args,
    tags=["tanger-med", "ais", "dataops"],
) as dag:

    validate = BashOperator(
        task_id="validate_bronze_to_silver",
        bash_command=f"python {PROJECT}/validate.py",
    )
    load = BashOperator(
        task_id="load_silver_to_postgres",
        bash_command=f"python {PROJECT}/load_silver.py",
    )
    transform = BashOperator(
        task_id="transform_enrich",
        bash_command=f"python {PROJECT}/transform.py",
    )
    gold = BashOperator(
        task_id="build_gold",
        bash_command=f"python {PROJECT}/gold.py",
    )
    weather = BashOperator(
        task_id="fetch_weather",
        bash_command=f"python {PROJECT}/weather.py",
    )

    validate >> load >> transform >> gold
    # fetch_weather is INDEPENDENT (external source): it runs in parallel,
    # it does not wait for the AIS chain and the chain does not wait for it.
