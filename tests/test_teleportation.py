from datetime import datetime, timedelta, timezone

import pytest

from consumer.detect_teleportation import detect_teleportations


def position(event_id, mmsi, event_time, lat, lon):
    return {
        "event_id": event_id,
        "event_time": event_time,
        "mmsi": mmsi,
        "lat": lat,
        "lon": lon,
    }


def test_detects_jump_over_speed_threshold():
    start = datetime(2026, 12, 6, 20, tzinfo=timezone.utc)
    positions = [
        position("event-1", 123456789, start, 0, 0),
        position(
            "event-2",
            123456789,
            start + timedelta(minutes=30),
            0,
            1,
        ),
    ]

    anomalies = detect_teleportations(positions, {"event-2"}, 60)

    assert len(anomalies) == 1
    assert anomalies[0]["from_event_id"] == "event-1"
    assert anomalies[0]["to_event_id"] == "event-2"
    assert anomalies[0]["distance_km"] == pytest.approx(111.195, abs=0.01)
    assert anomalies[0]["duration_seconds"] == 1800
    assert anomalies[0]["implied_speed_knots"] > 60


def test_threshold_is_strict_and_only_target_partition_events_are_written():
    start = datetime(2026, 12, 6, 20, tzinfo=timezone.utc)
    positions = [
        position("event-3", 123456789, start + timedelta(hours=1), 0, 2),
        position("event-1", 123456789, start, 0, 0),
        position("event-2", 123456789, start + timedelta(minutes=30), 0, 1),
    ]

    anomalies = detect_teleportations(positions, {"event-2"}, 120)

    assert len(anomalies) == 1
    assert anomalies[0]["from_event_id"] == "event-1"
    assert anomalies[0]["to_event_id"] == "event-2"


def test_ignores_zero_duration_and_cross_vessel_pairs():
    start = datetime(2026, 12, 6, 20, tzinfo=timezone.utc)
    positions = [
        position("event-1", 123456789, start, 0, 0),
        position("event-2", 123456789, start, 0, 1),
        position(
            "event-3",
            987654321,
            start + timedelta(seconds=1),
            0,
            2,
        ),
    ]

    assert detect_teleportations(positions, {"event-2", "event-3"}) == []


@pytest.mark.parametrize("threshold", [-1, float("nan"), 501, True])
def test_rejects_invalid_speed_threshold(threshold):
    with pytest.raises(ValueError, match="speed_limit_knots"):
        detect_teleportations([], set(), threshold)
