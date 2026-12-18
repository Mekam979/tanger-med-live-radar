"""
Reprocess Bronze partitions through validation, metrics, load, transform, and Gold.
The date/hour range is inclusive and interpreted as UTC.
"""
import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .partition import Partition
else:
    from partition import Partition

ROOT = Path(__file__).resolve().parents[1]
BRONZE_DIR = ROOT / "data" / "bronze"
REPROCESS_STAGES = (
    ("validate", "validate.py"),
    ("record_metrics", "record_metrics.py"),
    ("load_silver", "load_silver.py"),
    ("transform", "transform.py"),
)
DATABASE_FAILURE_MARKER = "Connexion PostgreSQL impossible"
NO_BRONZE_MARKER = "Aucun fichier Bronze trouve"
NO_SILVER_MARKER = "Aucun fichier Silver trouve"


def parse_utc_hour(parser, date_value, hour_value, argument_name):
    try:
        parsed_date = datetime.strptime(date_value, "%Y-%m-%d").date()
    except ValueError:
        parser.error(f"{argument_name}-date must use YYYY-MM-DD format")
    if parsed_date.isoformat() != date_value:
        parser.error(f"{argument_name}-date must use YYYY-MM-DD format")
    if (
        not hour_value.isascii()
        or not hour_value.isdigit()
        or len(hour_value) not in (1, 2)
        or not 0 <= int(hour_value) <= 23
    ):
        parser.error(f"{argument_name}-hour must be between 00 and 23")
    return datetime(
        parsed_date.year,
        parsed_date.month,
        parsed_date.day,
        int(hour_value),
        tzinfo=timezone.utc,
    )


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Reprocess available Bronze partitions for an inclusive UTC range."
    )
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--start-hour", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--end-hour", required=True)
    args = parser.parse_args(argv)
    start = parse_utc_hour(parser, args.start_date, args.start_hour, "--start")
    end = parse_utc_hour(parser, args.end_date, args.end_hour, "--end")
    if end < start:
        parser.error("end date/hour must be greater than or equal to start date/hour")
    return start, end


def discover_partitions(start, end, bronze_dir=None):
    bronze_dir = Path(bronze_dir) if bronze_dir is not None else BRONZE_DIR
    partitions = []
    for bronze_file in sorted(
        Path(bronze_dir).glob("date=*/hour=*/events.jsonl")
    ):
        date_folder = bronze_file.parent.parent.name
        hour_folder = bronze_file.parent.name
        date_match = re.fullmatch(r"date=(\d{4}-\d{2}-\d{2})", date_folder)
        hour_match = re.fullmatch(r"hour=(\d{1,2})", hour_folder)
        if not date_match or not hour_match:
            continue
        try:
            parsed_date = datetime.strptime(date_match.group(1), "%Y-%m-%d").date()
            partition_hour = int(hour_match.group(1))
        except ValueError:
            continue
        if (
            parsed_date.isoformat() != date_match.group(1)
            or not 0 <= partition_hour <= 23
        ):
            continue
        partition_time = datetime(
            parsed_date.year,
            parsed_date.month,
            parsed_date.day,
            partition_hour,
            tzinfo=timezone.utc,
        )
        if start <= partition_time <= end:
            partitions.append(
                Partition(
                    date=date_match.group(1),
                    hour=f"{partition_time.hour:02d}",
                )
            )
    return partitions


def run_stage(stage_name, script_name, partition=None):
    command = [sys.executable, str(ROOT / "consumer" / script_name)]
    if partition is not None:
        command.extend(
            ["--date", partition.date, "--hour", partition.hour]
        )
    completed = subprocess.run(
        command,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1800,
        check=False,
    )
    output = "\n".join(
        part for part in (completed.stdout, completed.stderr) if part
    ).strip()
    if output:
        print(output)

    failed_output = any(
        marker in output
        for marker in (DATABASE_FAILURE_MARKER, NO_BRONZE_MARKER, NO_SILVER_MARKER)
    )
    if completed.returncode != 0 or failed_output:
        raise RuntimeError(
            f"Stage '{stage_name}' failed"
            f" (exit code {completed.returncode})."
        )


def main(argv=None):
    start, end = parse_args(argv)
    partitions = discover_partitions(start, end)
    if not partitions:
        print(
            f"No Bronze partitions found from {start:%Y-%m-%d %H}:00 UTC "
            f"through {end:%Y-%m-%d %H}:00 UTC."
        )
        return 1

    print(
        f"Reprocessing {len(partitions)} Bronze partition(s), "
        f"{start:%Y-%m-%d %H}:00–{end:%Y-%m-%d %H}:00 UTC."
    )
    completed_partitions = 0
    try:
        for index, partition in enumerate(partitions, start=1):
            print(
                f"[{index}/{len(partitions)}] "
                f"date={partition.date} hour={partition.hour} UTC"
            )
            for stage_name, script_name in REPROCESS_STAGES:
                print(f"  Stage: {stage_name}")
                run_stage(stage_name, script_name, partition)
            completed_partitions += 1
            print(f"Progress: {completed_partitions}/{len(partitions)} partitions")

        print("  Stage: gold (full refresh after all partitions)")
        run_stage("gold", "gold.py")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"Reprocess stopped after {completed_partitions} partition(s): {exc}", file=sys.stderr)
        return 1

    print(f"Reprocess complete: {completed_partitions}/{len(partitions)} partitions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
