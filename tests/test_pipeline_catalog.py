import copy
import logging

import pytest
import yaml

from consumer.pipeline_catalog import (
    DEFAULT_PIPELINE_SPEC,
    PIPELINE_CATALOG,
    PIPELINE_SPEC_PATH,
    PipelineSpecError,
    build_task_plan,
    get_default_pipeline_spec,
    load_pipeline_spec,
    validate_pipeline_spec,
)


def test_catalogue_provides_a_description_for_every_pipeline_step():
    assert all(
        isinstance(entry["description"], str) and entry["description"].strip()
        for entry in PIPELINE_CATALOG.values()
    )


def test_versioned_spec_matches_current_default_pipeline():
    spec = load_pipeline_spec(PIPELINE_SPEC_PATH)
    task_plan = build_task_plan(spec)

    assert spec["steps"] == validate_pipeline_spec(
        get_default_pipeline_spec()
    )["steps"]
    assert [
        (step["id"], step["script"], step["depends_on"])
        for step in task_plan
    ] == [
        ("validate_bronze_to_silver", "validate.py", []),
        (
            "record_pipeline_metrics",
            "record_metrics.py",
            ["validate_bronze_to_silver"],
        ),
        (
            "load_silver_to_postgres",
            "load_silver.py",
            ["record_pipeline_metrics"],
        ),
        ("transform_enrich", "transform.py", ["load_silver_to_postgres"]),
        ("build_gold", "gold.py", ["transform_enrich"]),
        ("fetch_weather", "weather.py", []),
    ]


def test_valid_spec_accepts_catalog_parameters_and_fills_defaults():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"][0]["params"]["timeout_seconds"] = 30

    validated = validate_pipeline_spec(spec)

    assert validated["steps"][0]["params"]["timeout_seconds"] == 30
    assert validated["steps"][1]["params"]["timeout_seconds"] == 0


def test_optional_teleportation_step_uses_catalog_script_and_default_threshold():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"].append(
        {
            "id": "detect_teleportation",
            "type": "detect_teleportation",
            "params": {},
            "depends_on": ["transform_enrich"],
            "enabled": True,
        }
    )

    step = next(
        step
        for step in build_task_plan(spec)
        if step["id"] == "detect_teleportation"
    )

    assert step["script"] == "detect_teleportation.py"
    assert step["params"]["vitesse_max_noeuds"] == 60
    assert step["cli_params"] == {
        "vitesse_max_noeuds": "--vitesse-max-noeuds"
    }


def test_optional_teleportation_step_rejects_threshold_out_of_range():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"].append(
        {
            "id": "detect_teleportation",
            "type": "detect_teleportation",
            "params": {"vitesse_max_noeuds": 501},
            "depends_on": ["transform_enrich"],
            "enabled": True,
        }
    )

    with pytest.raises(PipelineSpecError, match="between 0 and 500"):
        validate_pipeline_spec(spec)


def test_zone_alert_step_requires_threshold_for_each_zone():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"].append(
        {
            "id": "zone_alerts",
            "type": "zone_alerts",
            "params": {},
            "depends_on": ["transform_enrich"],
            "enabled": True,
        }
    )

    with pytest.raises(PipelineSpecError, match="seuil_au_port is required"):
        validate_pipeline_spec(spec)


def test_zone_alert_step_uses_fixed_catalog_flags():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"].append(
        {
            "id": "zone_alerts",
            "type": "zone_alerts",
            "params": {
                "seuil_au_port": 10,
                "seuil_mouillage": 20,
                "seuil_approche": 30,
                "seuil_transit": 40,
            },
            "depends_on": ["transform_enrich"],
            "enabled": True,
        }
    )

    step = next(
        step for step in build_task_plan(spec) if step["id"] == "zone_alerts"
    )

    assert step["script"] == "zone_alerts.py"
    assert step["cli_params"] == {
        "seuil_au_port": "--seuil-au-port",
        "seuil_mouillage": "--seuil-mouillage",
        "seuil_approche": "--seuil-approche",
        "seuil_transit": "--seuil-transit",
    }


def test_spec_rejects_dependency_cycle():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"][0]["depends_on"] = ["build_gold"]

    with pytest.raises(PipelineSpecError, match="cycle"):
        validate_pipeline_spec(spec)


def test_spec_rejects_unknown_step_type():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"][0]["type"] = "run_arbitrary_command"

    with pytest.raises(PipelineSpecError, match="Unknown step type"):
        validate_pipeline_spec(spec)


def test_spec_rejects_removing_required_step():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"] = [
        step
        for step in spec["steps"]
        if step["id"] != "validate_bronze_to_silver"
    ]
    spec["steps"][0]["depends_on"] = []

    with pytest.raises(PipelineSpecError, match="Required step"):
        validate_pipeline_spec(spec)


def test_spec_rejects_out_of_range_parameter():
    spec = copy.deepcopy(DEFAULT_PIPELINE_SPEC)
    spec["steps"][0]["params"]["timeout_seconds"] = 86401

    with pytest.raises(PipelineSpecError, match="between 0 and 86400"):
        validate_pipeline_spec(spec)


def test_invalid_file_logs_and_falls_back_to_default(tmp_path, caplog):
    invalid_path = tmp_path / "pipeline_spec.yaml"
    invalid_path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "steps": [
                    {
                        **DEFAULT_PIPELINE_SPEC["steps"][0],
                        "type": "unknown",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with caplog.at_level(logging.ERROR):
        spec = load_pipeline_spec(invalid_path)

    assert spec == validate_pipeline_spec(get_default_pipeline_spec())
    assert "Falling back to the default spec" in caplog.text
