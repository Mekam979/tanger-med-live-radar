"""Detect implausible consecutive AIS positions for one UTC partition."""
import argparse
import math
from pathlib import Path

if __package__:
    from .db_config import connect
    from .partition import parse_partition_args
    from .transform import SILVER_DIR, read_partition_event_ids, haversine_km
else:
    from db_config import connect
    from partition import parse_partition_args
    from transform import SILVER_DIR, read_partition_event_ids, haversine_km

MAX_SPEED_KNOTS = 500
KNOTS_PER_KMH = 1.852
SILVER_PARTITION_DIR = Path(SILVER_DIR)
CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS silver_anomalies (
    from_event_id TEXT NOT NULL,
    to_event_id TEXT NOT NULL,
    mmsi BIGINT NOT NULL,
    from_event_time TIMESTAMPTZ NOT NULL,
    to_event_time TIMESTAMPTZ NOT NULL,
    from_lat DOUBLE PRECISION NOT NULL,
    from_lon DOUBLE PRECISION NOT NULL,
    to_lat DOUBLE PRECISION NOT NULL,
    to_lon DOUBLE PRECISION NOT NULL,
    distance_km DOUBLE PRECISION NOT NULL,
    duration_seconds DOUBLE PRECISION NOT NULL,
    implied_speed_knots DOUBLE PRECISION NOT NULL,
    partition_date DATE NOT NULL,
    partition_hour SMALLINT NOT NULL
        CHECK (partition_hour BETWEEN 0 AND 23),
    PRIMARY KEY (from_event_id, to_event_id)
);
"""
INSERT_ANOMALY = """
INSERT INTO silver_anomalies (
    from_event_id, to_event_id, mmsi,
    from_event_time, to_event_time,
    from_lat, from_lon, to_lat, to_lon,
    distance_km, duration_seconds, implied_speed_knots,
    partition_date, partition_hour
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (from_event_id, to_event_id) DO UPDATE SET
    mmsi = EXCLUDED.mmsi,
    from_event_time = EXCLUDED.from_event_time,
    to_event_time = EXCLUDED.to_event_time,
    from_lat = EXCLUDED.from_lat,
    from_lon = EXCLUDED.from_lon,
    to_lat = EXCLUDED.to_lat,
    to_lon = EXCLUDED.to_lon,
    distance_km = EXCLUDED.distance_km,
    duration_seconds = EXCLUDED.duration_seconds,
    implied_speed_knots = EXCLUDED.implied_speed_knots,
    partition_date = EXCLUDED.partition_date,
    partition_hour = EXCLUDED.partition_hour;
"""
POSITIONS_FOR_PARTITION_MMSI = """
SELECT event_id, event_time, mmsi, lat, lon
FROM silver_positions
WHERE mmsi IN (
    SELECT DISTINCT mmsi
    FROM silver_positions
    WHERE event_id = ANY(%s)
)
AND event_time IS NOT NULL
AND lat IS NOT NULL
AND lon IS NOT NULL
ORDER BY mmsi, event_time, event_id;
"""


def detect_teleportations(
    positions,
    target_event_ids,
    speed_limit_knots=60.0,
):
    """Return consecutive target positions whose implied speed exceeds a limit."""
    if (
        isinstance(speed_limit_knots, bool)
        or not isinstance(speed_limit_knots, (int, float))
        or not math.isfinite(speed_limit_knots)
        or not 0 <= speed_limit_knots <= MAX_SPEED_KNOTS
    ):
        raise ValueError(
            f"speed_limit_knots must be between 0 and {MAX_SPEED_KNOTS}."
        )

    target_event_ids = set(target_event_ids)
    ordered_positions = sorted(
        positions,
        key=lambda position: (
            position["mmsi"],
            position["event_time"],
            position["event_id"],
        ),
    )
    previous_by_mmsi = {}
    anomalies = []
    for position in ordered_positions:
        previous = previous_by_mmsi.get(position["mmsi"])
        if previous is not None and position["event_id"] in target_event_ids:
            duration_seconds = (
                position["event_time"] - previous["event_time"]
            ).total_seconds()
            if duration_seconds > 0:
                distance_km = haversine_km(
                    previous["lat"],
                    previous["lon"],
                    position["lat"],
                    position["lon"],
                )
                implied_speed_knots = (
                    distance_km * 3600 / duration_seconds / KNOTS_PER_KMH
                )
                if implied_speed_knots > speed_limit_knots:
                    anomalies.append(
                        {
                            "from_event_id": previous["event_id"],
                            "to_event_id": position["event_id"],
                            "mmsi": position["mmsi"],
                            "from_event_time": previous["event_time"],
                            "to_event_time": position["event_time"],
                            "from_lat": previous["lat"],
                            "from_lon": previous["lon"],
                            "to_lat": position["lat"],
                            "to_lon": position["lon"],
                            "distance_km": distance_km,
                            "duration_seconds": duration_seconds,
                            "implied_speed_knots": implied_speed_knots,
                        }
                    )
        previous_by_mmsi[position["mmsi"]] = position
    return anomalies


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Detect position jumps in one UTC Silver partition."
    )
    parser.add_argument("--date", required=True)
    parser.add_argument("--hour", required=True)
    parser.add_argument(
        "--vitesse-max-noeuds",
        type=float,
        default=60.0,
        help="Maximum plausible implied speed in knots (0-500).",
    )
    args = parser.parse_args(argv)
    partition = parse_partition_args(
        ["--date", args.date, "--hour", args.hour]
    )
    if (
        not math.isfinite(args.vitesse_max_noeuds)
        or not 0 <= args.vitesse_max_noeuds <= MAX_SPEED_KNOTS
    ):
        parser.error(
            f"--vitesse-max-noeuds must be between 0 and {MAX_SPEED_KNOTS}"
        )
    return partition, args.vitesse_max_noeuds


def main(partition, speed_limit_knots=60.0):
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
    target_event_ids = read_partition_event_ids(partition)

    conn = connect()
    try:
        with conn:
            with conn.cursor() as cursor:
                cursor.execute(CREATE_TABLE)
                if target_event_ids:
                    cursor.execute(
                        POSITIONS_FOR_PARTITION_MMSI,
                        (target_event_ids,),
                    )
                    columns = [column[0] for column in cursor.description]
                    positions = [
                        dict(zip(columns, row)) for row in cursor.fetchall()
                    ]
                else:
                    positions = []

                loaded_event_ids = {
                    position["event_id"] for position in positions
                }
                missing_event_ids = set(target_event_ids) - loaded_event_ids
                if missing_event_ids:
                    raise ValueError(
                        "Silver events for this partition are not all loaded "
                        "in silver_positions."
                    )

                anomalies = detect_teleportations(
                    positions,
                    target_event_ids,
                    speed_limit_knots,
                )
                cursor.execute(
                    "DELETE FROM silver_anomalies "
                    "WHERE partition_date = %s AND partition_hour = %s;",
                    (partition.date, int(partition.hour)),
                )
                cursor.executemany(
                    INSERT_ANOMALY,
                    [
                        (
                            anomaly["from_event_id"],
                            anomaly["to_event_id"],
                            anomaly["mmsi"],
                            anomaly["from_event_time"],
                            anomaly["to_event_time"],
                            anomaly["from_lat"],
                            anomaly["from_lon"],
                            anomaly["to_lat"],
                            anomaly["to_lon"],
                            anomaly["distance_km"],
                            anomaly["duration_seconds"],
                            anomaly["implied_speed_knots"],
                            partition.date,
                            int(partition.hour),
                        )
                        for anomaly in anomalies
                    ],
                )
    finally:
        conn.close()

    print(
        f"silver_anomalies: {len(anomalies)} saut(s) détecté(s) pour "
        f"{partition.date} heure {partition.hour} UTC."
    )
    return anomalies


if __name__ == "__main__":
    selected_partition, selected_speed_limit = parse_args()
    main(selected_partition, selected_speed_limit)
