"""Record per-zone vessel-count alerts for one UTC Silver partition."""
import argparse
from pathlib import Path

if __package__:
    from .db_config import connect
    from .partition import parse_partition_args
    from .transform import SILVER_DIR, read_partition_event_ids
else:
    from db_config import connect
    from partition import parse_partition_args
    from transform import SILVER_DIR, read_partition_event_ids

ZONES = ("AU_PORT", "MOUILLAGE", "APPROCHE", "TRANSIT")
MAX_ZONE_THRESHOLD = 100000
SILVER_PARTITION_DIR = Path(SILVER_DIR)
CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS pipeline_alerts (
    partition_date DATE NOT NULL,
    partition_hour SMALLINT NOT NULL
        CHECK (partition_hour BETWEEN 0 AND 23),
    zone_status TEXT NOT NULL,
    vessel_count BIGINT NOT NULL CHECK (vessel_count >= 0),
    threshold BIGINT NOT NULL CHECK (threshold >= 0),
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (partition_date, partition_hour, zone_status)
);
"""
INSERT_ALERT = """
INSERT INTO pipeline_alerts (
    partition_date, partition_hour, zone_status, vessel_count, threshold
)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (partition_date, partition_hour, zone_status) DO UPDATE SET
    vessel_count = EXCLUDED.vessel_count,
    threshold = EXCLUDED.threshold,
    recorded_at = now();
"""
COUNTS_FOR_PARTITION = """
SELECT zone_status, count(DISTINCT mmsi)
FROM silver_enriched
WHERE event_id = ANY(%s)
GROUP BY zone_status;
"""
THRESHOLD_ARGUMENTS = {
    "AU_PORT": "--seuil-au-port",
    "MOUILLAGE": "--seuil-mouillage",
    "APPROCHE": "--seuil-approche",
    "TRANSIT": "--seuil-transit",
}


def evaluate_zone_alerts(vessel_counts, thresholds):
    """Return alerts only when a zone count strictly exceeds its threshold."""
    if set(thresholds) != set(ZONES):
        raise ValueError("A threshold is required for each pipeline zone.")
    if set(vessel_counts) - set(ZONES):
        raise ValueError("Unknown zone status in vessel counts.")

    alerts = []
    for zone in ZONES:
        threshold = thresholds[zone]
        count = vessel_counts.get(zone, 0)
        if (
            isinstance(threshold, bool)
            or not isinstance(threshold, int)
            or not 0 <= threshold <= MAX_ZONE_THRESHOLD
        ):
            raise ValueError(
                f"Threshold for {zone} must be between 0 and "
                f"{MAX_ZONE_THRESHOLD}."
            )
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"Vessel count for {zone} must be a non-negative integer.")
        if count > threshold:
            alerts.append(
                {
                    "zone_status": zone,
                    "vessel_count": count,
                    "threshold": threshold,
                }
            )
    return alerts


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Record zone alerts for one UTC Silver partition."
    )
    parser.add_argument("--date", required=True)
    parser.add_argument("--hour", required=True)
    for zone, argument in THRESHOLD_ARGUMENTS.items():
        parser.add_argument(
            argument,
            dest=zone,
            required=True,
            type=int,
            help=f"Alert threshold for {zone} (0-{MAX_ZONE_THRESHOLD}).",
        )
    args = parser.parse_args(argv)
    partition = parse_partition_args(
        ["--date", args.date, "--hour", args.hour]
    )
    thresholds = {zone: getattr(args, zone) for zone in ZONES}
    try:
        evaluate_zone_alerts({}, thresholds)
    except ValueError as exc:
        parser.error(str(exc))
    return partition, thresholds


def main(partition, thresholds):
    partition_file = (
        SILVER_PARTITION_DIR
        / f"date={partition.date}"
        / f"hour={partition.hour}"
        / "silver.jsonl"
    )
    if not partition_file.is_file():
        raise FileNotFoundError(
            f"No Silver file found for {partition.date} hour {partition.hour}."
        )
    event_ids = read_partition_event_ids(partition)
    alerts = []

    conn = connect()
    try:
        with conn:
            with conn.cursor() as cursor:
                cursor.execute(CREATE_TABLE)
                cursor.execute(
                    "DELETE FROM pipeline_alerts "
                    "WHERE partition_date = %s AND partition_hour = %s;",
                    (partition.date, int(partition.hour)),
                )
                if event_ids:
                    cursor.execute(
                        "SELECT count(DISTINCT event_id) "
                        "FROM silver_enriched WHERE event_id = ANY(%s);",
                        (event_ids,),
                    )
                    loaded_event_count = cursor.fetchone()[0]
                    if loaded_event_count != len(event_ids):
                        raise ValueError(
                            "Silver events for this partition are not all "
                            "enriched in silver_enriched."
                        )
                    cursor.execute(COUNTS_FOR_PARTITION, (event_ids,))
                    vessel_counts = dict(cursor.fetchall())
                else:
                    vessel_counts = {}
                alerts = evaluate_zone_alerts(vessel_counts, thresholds)
                cursor.executemany(
                    INSERT_ALERT,
                    [
                        (
                            partition.date,
                            int(partition.hour),
                            alert["zone_status"],
                            alert["vessel_count"],
                            alert["threshold"],
                        )
                        for alert in alerts
                    ],
                )
    finally:
        conn.close()

    print(
        f"pipeline_alerts: {len(alerts)} alerte(s) pour "
        f"{partition.date} heure {partition.hour} UTC."
    )
    return alerts


if __name__ == "__main__":
    selected_partition, selected_thresholds = parse_args()
    main(selected_partition, selected_thresholds)
