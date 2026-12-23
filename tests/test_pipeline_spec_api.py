import copy

import pytest
import yaml
from fastapi import HTTPException
from pydantic import ValidationError

from consumer.pipeline_catalog import get_default_pipeline_spec
from consumer import pipeline_spec_store
from dashboard import api


@pytest.fixture
def pipeline_spec_files(tmp_path, monkeypatch):
    spec_path = tmp_path / "pipeline_spec.yaml"
    spec_path.write_text(
        yaml.safe_dump(get_default_pipeline_spec(), sort_keys=False),
        encoding="utf-8",
    )
    history_dir = tmp_path / "history"
    monkeypatch.setattr(api, "PIPELINE_SPEC_PATH", spec_path)
    monkeypatch.setattr(api, "PIPELINE_HISTORY_DIR", history_dir)
    monkeypatch.setattr(
        api,
        "_airflow_get_json",
        lambda *args, **kwargs: {
            "last_parsed_time": "2099-12-06T21:00:00+00:00"
        },
    )
    return spec_path, history_dir


def spec_steps_with_teleportation():
    steps = copy.deepcopy(get_default_pipeline_spec()["steps"])
    steps.append(
        {
            "id": "detect_teleportation",
            "type": "detect_teleportation",
            "params": {},
            "depends_on": ["transform_enrich"],
            "enabled": True,
        }
    )
    return steps


def test_pipeline_catalog_exposes_only_static_catalog_entries():
    catalog = api.pipeline_catalog()["steps"]

    assert catalog["detect_teleportation"]["script"] == "detect_teleportation.py"
    assert catalog["zone_alerts"]["script"] == "zone_alerts.py"
    assert "command" not in catalog["detect_teleportation"]


def test_pipeline_spec_request_rejects_boolean_version():
    with pytest.raises(ValidationError):
        api.PipelineSpecUpdate(
            expected_version=True,
            steps=[],
            summary="Invalid version type",
        )


def test_get_pipeline_spec_returns_version_and_unknown_initial_sync(
    pipeline_spec_files,
):
    response = api.get_pipeline_spec()

    assert response["version"] == 1
    assert response["steps"] == get_default_pipeline_spec()["steps"]
    assert response["airflow_sync"]["status"] == "unknown"


def test_put_validates_saves_new_version_and_tracks_history(
    pipeline_spec_files,
):
    request = api.PipelineSpecUpdate(
        expected_version=1,
        steps=spec_steps_with_teleportation(),
        summary="Add teleportation detection",
    )

    response = api.update_pipeline_spec(
        request, current_user={"username": "demo-user", "role": "admin"}
    )
    history = api.pipeline_history()

    assert response["version"] == 2
    assert response["airflow_sync"]["status"] == "synchronized"
    assert response["steps"][-1]["type"] == "detect_teleportation"
    assert history["current_version"] == 2
    assert [version["version"] for version in history["versions"]] == [2, 1]
    assert history["versions"][0]["actor"] == "demo-user"
    assert history["versions"][0]["summary"] == "Add teleportation detection"
    assert history["versions"][1]["saved_at"] is None


def test_put_rejects_stale_version_without_overwriting_current_spec(
    pipeline_spec_files,
):
    admin = {"username": "demo-user", "role": "admin"}
    api.update_pipeline_spec(
        api.PipelineSpecUpdate(
            expected_version=1,
            steps=get_default_pipeline_spec()["steps"],
            summary="Save version two",
        ),
        current_user=admin,
    )

    with pytest.raises(HTTPException) as error:
        api.update_pipeline_spec(
            api.PipelineSpecUpdate(
                expected_version=1,
                steps=spec_steps_with_teleportation(),
                summary="Stale write",
            ),
            current_user=admin,
        )

    assert error.value.status_code == 409
    assert api.get_pipeline_spec()["version"] == 2


def test_put_rejects_unknown_step_type(pipeline_spec_files):
    steps = get_default_pipeline_spec()["steps"]
    steps[0]["type"] = "run_arbitrary_command"
    request = api.PipelineSpecUpdate(
        expected_version=1,
        steps=steps,
        summary="Invalid type",
    )

    with pytest.raises(HTTPException) as error:
        api.update_pipeline_spec(
            request, current_user={"username": "demo-user", "role": "admin"}
        )

    assert error.value.status_code == 422


def test_rollback_restores_previous_steps_and_increments_version(
    pipeline_spec_files,
):
    admin = {"username": "demo-user", "role": "admin"}
    api.update_pipeline_spec(
        api.PipelineSpecUpdate(
            expected_version=1,
            steps=spec_steps_with_teleportation(),
            summary="Add optional step",
        ),
        current_user=admin,
    )

    response = api.rollback_pipeline(
        api.PipelineRollbackRequest(expected_version=2),
        current_user=admin,
    )

    assert response["version"] == 3
    assert response["steps"] == get_default_pipeline_spec()["steps"]
    assert api.pipeline_history()["current_version"] == 3
    assert api.pipeline_history()["versions"][0]["summary"] == (
        "Retour à la version 1"
    )


def test_spec_save_succeeds_when_airflow_is_unavailable(
    pipeline_spec_files,
    monkeypatch,
):
    def airflow_unavailable(*args, **kwargs):
        raise api.AirflowAPIError("Airflow is unavailable.")

    monkeypatch.setattr(api, "_airflow_get_json", airflow_unavailable)
    response = api.update_pipeline_spec(
        api.PipelineSpecUpdate(
            expected_version=1,
            steps=get_default_pipeline_spec()["steps"],
            summary="Update without Airflow",
        ),
        current_user={"username": "demo-user", "role": "admin"},
    )

    assert response["version"] == 2
    assert response["airflow_sync"]["status"] == "unavailable"


def test_spec_save_reports_pending_until_airflow_reparses(
    pipeline_spec_files,
    monkeypatch,
):
    monkeypatch.setattr(
        api,
        "_airflow_get_json",
        lambda *args, **kwargs: {
            "last_parsed_time": "2000-01-01T00:00:00+00:00"
        },
    )
    response = api.update_pipeline_spec(
        api.PipelineSpecUpdate(
            expected_version=1,
            steps=get_default_pipeline_spec()["steps"],
            summary="Await Airflow parse",
        ),
        current_user={"username": "demo-user", "role": "admin"},
    )

    assert response["airflow_sync"]["status"] == "pending"


def test_rollback_requires_a_previous_version(pipeline_spec_files):
    with pytest.raises(HTTPException) as error:
        api.rollback_pipeline(
            api.PipelineRollbackRequest(expected_version=1),
            current_user={"username": "demo-user", "role": "admin"},
        )

    assert error.value.status_code == 409


def test_failed_atomic_spec_replace_keeps_current_version(
    pipeline_spec_files,
    monkeypatch,
):
    spec_path, _ = pipeline_spec_files
    real_replace = pipeline_spec_store.os.replace

    def fail_spec_replace(source, destination):
        if destination == spec_path:
            raise OSError("Simulated atomic replace failure")
        real_replace(source, destination)

    monkeypatch.setattr(pipeline_spec_store.os, "replace", fail_spec_replace)
    with pytest.raises(HTTPException) as error:
        api.update_pipeline_spec(
            api.PipelineSpecUpdate(
                expected_version=1,
                steps=get_default_pipeline_spec()["steps"],
                summary="Atomic replace test",
            ),
            current_user={"username": "demo-user", "role": "admin"},
        )

    assert error.value.status_code == 500
    assert yaml.safe_load(spec_path.read_text(encoding="utf-8"))["version"] == 1
    assert api.pipeline_history()["current_version"] == 1
