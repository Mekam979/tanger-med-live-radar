import copy

import pytest
import yaml

from consumer import transform


def test_enrich_converts_speed_and_calculates_port_distance(sample_event):
    row = (
        sample_event["id"],
        sample_event["time"],
        sample_event["mmsi"],
        36.895,
        -5.502,
        3.25,
        0,
    )

    enriched = transform.enrich(row)

    assert enriched[6] == 6.02
    assert enriched[7] == pytest.approx(111.195, abs=0.001)
    assert enriched[9] == "APPROCHE"


@pytest.mark.parametrize(
    ("distance_km", "sog_knots", "nav_status", "expected"),
    [
        pytest.param(100, 10, 5, "AU_PORT", id="moored-status-priority"),
        pytest.param(2.5, 0.999, 0, "AU_PORT", id="port-distance-boundary"),
        pytest.param(2.5001, 0.999, 0, "MOUILLAGE", id="anchorage-speed-boundary"),
        pytest.param(100, 2, 1, "MOUILLAGE", id="anchor-navigation-status"),
        pytest.param(100, 5, 0, "TRANSIT", id="transit-speed-boundary"),
        pytest.param(100, 4.999, 0, "APPROCHE", id="approach-below-transit"),
    ],
)
def test_zone_status_boundaries(distance_km, sog_knots, nav_status, expected):
    assert transform.classify(distance_km, sog_knots, nav_status) == expected


def test_haversine_distance_at_port_is_zero():
    assert transform.haversine_km(35.895, -5.502) == pytest.approx(0)


def test_transform_rules_are_loaded_from_the_data_contract(
    tmp_path, sample_contract, sample_event
):
    contract = copy.deepcopy(sample_contract)
    contract["transformations"]["speed_kmh"]["factor"] = 2.0
    contract["transformations"]["zone_status"]["transit"]["min_speed_knots"] = 4.0
    contract_path = tmp_path / "contract.yaml"
    contract_path.write_text(yaml.safe_dump(contract), encoding="utf-8")
    rules = transform.load_transform_rules(contract_path)
    row = (
        sample_event["id"],
        sample_event["time"],
        sample_event["mmsi"],
        36.895,
        -5.502,
        4.5,
        0,
    )

    enriched = transform.enrich(row, rules)

    assert enriched[6] == 9.0
    assert enriched[9] == "TRANSIT"
