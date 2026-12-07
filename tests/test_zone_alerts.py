import pytest

from consumer.zone_alerts import ZONES, evaluate_zone_alerts


def test_alerts_only_when_zone_count_exceeds_its_threshold():
    thresholds = {zone: 10 for zone in ZONES}
    counts = {"AU_PORT": 10, "MOUILLAGE": 11}

    alerts = evaluate_zone_alerts(counts, thresholds)

    assert alerts == [
        {
            "zone_status": "MOUILLAGE",
            "vessel_count": 11,
            "threshold": 10,
        }
    ]


def test_missing_zone_count_is_zero():
    thresholds = {zone: 1 for zone in ZONES}

    assert evaluate_zone_alerts({}, thresholds) == []


def test_requires_all_zone_thresholds():
    thresholds = {zone: 1 for zone in ZONES if zone != "TRANSIT"}

    with pytest.raises(ValueError, match="each pipeline zone"):
        evaluate_zone_alerts({}, thresholds)


@pytest.mark.parametrize("threshold", [-1, 100001, True])
def test_rejects_invalid_zone_threshold(threshold):
    thresholds = {zone: 1 for zone in ZONES}
    thresholds["AU_PORT"] = threshold

    with pytest.raises(ValueError, match="Threshold for AU_PORT"):
        evaluate_zone_alerts({}, thresholds)
