import argparse
import os
from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class Partition:
    date: str
    hour: str


def parse_partition_args(argv=None) -> Optional[Partition]:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", help="Partition date in YYYY-MM-DD format")
    parser.add_argument("--hour", help="UTC partition hour (00-23)")
    args = parser.parse_args(argv)

    if args.date is None and args.hour is None:
        return None
    if args.date is None or args.hour is None:
        parser.error("--date and --hour must be provided together")

    try:
        parsed_date = date.fromisoformat(args.date)
    except ValueError:
        parser.error("--date must be a valid YYYY-MM-DD date")
    if parsed_date.isoformat() != args.date:
        parser.error("--date must use YYYY-MM-DD format")

    if (
        not args.hour.isascii()
        or not args.hour.isdigit()
        or len(args.hour) not in (1, 2)
        or not 0 <= int(args.hour) <= 23
    ):
        parser.error("--hour must be between 00 and 23")

    return Partition(date=args.date, hour=f"{int(args.hour):02d}")


def partition_glob(base_dir: str, filename: str, partition: Optional[Partition]) -> str:
    date_part = partition.date if partition else "*"
    hour_part = partition.hour if partition else "*"
    return os.path.join(
        base_dir,
        f"date={date_part}",
        f"hour={hour_part}",
        filename,
    )
