"""Persist per-partition validation metrics after validate.py has completed."""
import argparse
import glob
import os
import sys

if __package__:
    from .partition import parse_partition_args, partition_glob
else:
    from partition import parse_partition_args, partition_glob

try:
    if __package__:
        from .db_config import connect
    else:
        from db_config import connect
except ImportError:
    print("Module 'psycopg2' manquant. Lance : pip install psycopg2-binary")
    sys.exit(1)

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BRONZE_DIR = os.path.join(ROOT, "data", "bronze")
SILVER_DIR = os.path.join(ROOT, "data", "silver")
QUARANTINE_DIR = os.path.join(ROOT, "data", "quarantine")

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS pipeline_run_metrics (
    id BIGSERIAL PRIMARY KEY,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    partition_date DATE NOT NULL,
    partition_hour SMALLINT NOT NULL CHECK (partition_hour BETWEEN 0 AND 23),
    rows_read BIGINT NOT NULL CHECK (rows_read >= 0),
    valid_rows BIGINT NOT NULL CHECK (valid_rows >= 0),
    quarantined_rows BIGINT NOT NULL CHECK (quarantined_rows >= 0),
    quality_score NUMERIC(5, 2)
        CHECK (quality_score IS NULL OR quality_score BETWEEN 0 AND 100)
);
"""

INSERT_METRICS = """
INSERT INTO pipeline_run_metrics (
    partition_date, partition_hour, rows_read, valid_rows,
    quarantined_rows, quality_score
)
VALUES (%s, %s, %s, %s, %s, %s);
"""


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Record validation metrics for one completed UTC partition."
    )
    parser.add_argument("--date", required=True)
    parser.add_argument("--hour", required=True)
    args = parser.parse_args(argv)
    return parse_partition_args(["--date", args.date, "--hour", args.hour])


def _count_nonempty_lines(directory, filename, partition):
    pattern = partition_glob(directory, filename, partition)
    paths = sorted(glob.glob(pattern))
    if not paths:
        raise FileNotFoundError(
            f"Expected {filename} for {partition.date} hour {partition.hour}."
        )
    count = 0
    for path in paths:
        with open(path, encoding="utf-8") as source:
            count += sum(1 for line in source if line.strip())
    return count


def collect_partition_metrics(partition):
    rows_read = _count_nonempty_lines(BRONZE_DIR, "events.jsonl", partition)
    valid_rows = _count_nonempty_lines(SILVER_DIR, "silver.jsonl", partition)
    quarantined_rows = _count_nonempty_lines(
        QUARANTINE_DIR, "quarantine.jsonl", partition
    )
    quality_score = (
        round(valid_rows * 100 / rows_read, 2) if rows_read else None
    )
    return {
        "rows_read": rows_read,
        "valid_rows": valid_rows,
        "quarantined_rows": quarantined_rows,
        "quality_score": quality_score,
    }


def main(partition):
    metrics = collect_partition_metrics(partition)
    conn = connect()
    try:
        with conn:
            with conn.cursor() as cursor:
                cursor.execute(CREATE_TABLE)
                cursor.execute(
                    INSERT_METRICS,
                    (
                        partition.date,
                        int(partition.hour),
                        metrics["rows_read"],
                        metrics["valid_rows"],
                        metrics["quarantined_rows"],
                        metrics["quality_score"],
                    ),
                )
    finally:
        conn.close()

    score = (
        f"{metrics['quality_score']:.2f}/100"
        if metrics["quality_score"] is not None
        else "not computed (no rows read)"
    )
    print(
        f"Pipeline metrics recorded for {partition.date} "
        f"hour {partition.hour}: read={metrics['rows_read']}, "
        f"valid={metrics['valid_rows']}, "
        f"quarantined={metrics['quarantined_rows']}, quality={score}."
    )
    return metrics


if __name__ == "__main__":
    main(parse_args())
