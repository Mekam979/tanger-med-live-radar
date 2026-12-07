"""Atomic, versioned storage for the API-managed pipeline specification."""
import copy
import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .pipeline_catalog import (
    PIPELINE_SPEC_PATH,
    PipelineSpecError,
    validate_pipeline_spec,
)

PIPELINE_HISTORY_DIR = Path(
    os.environ.get(
        "PIPELINE_HISTORY_DIR",
        str(PIPELINE_SPEC_PATH.parents[1] / "data" / "pipeline-history"),
    )
)
_store_lock = threading.RLock()


class SpecVersionConflict(ValueError):
    def __init__(self, current_version):
        self.current_version = current_version
        super().__init__(f"Current pipeline version is {current_version}.")


class NoPreviousPipelineVersion(ValueError):
    """Raised when a rollback has no earlier saved version."""


class InvalidPipelineSpecError(ValueError):
    """Raised when a client-submitted spec fails catalog validation."""


class InvalidPipelineMetadataError(ValueError):
    """Raised when supplied history metadata is empty or invalid."""


def _resolve_paths(spec_path=None, history_dir=None):
    return (
        Path(spec_path) if spec_path is not None else PIPELINE_SPEC_PATH,
        Path(history_dir) if history_dir is not None else PIPELINE_HISTORY_DIR,
    )


def _read_current_spec(spec_path):
    try:
        raw_spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise PipelineSpecError(
            f"Could not read pipeline spec at {spec_path}."
        ) from exc
    return validate_pipeline_spec(raw_spec)


def _atomic_write_text(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_path = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    except (OSError, UnicodeError):
        try:
            os.unlink(temporary_path)
        except FileNotFoundError:
            pass
        raise


def _snapshot_path(history_dir, version):
    return history_dir / f"v{version:08d}.json"


def _write_snapshot(history_dir, snapshot):
    contents = json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n"
    _atomic_write_text(
        _snapshot_path(history_dir, snapshot["version"]),
        contents,
    )


def _read_snapshot(snapshot_path, expected_version):
    try:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PipelineSpecError(
            f"Could not read pipeline history at {snapshot_path}."
        ) from exc
    if not isinstance(snapshot, dict) or set(snapshot) != {
        "version",
        "saved_at",
        "actor",
        "summary",
        "spec",
    }:
        raise PipelineSpecError(
            f"Invalid pipeline history record at {snapshot_path}."
        )
    if snapshot["version"] != expected_version:
        raise PipelineSpecError(
            f"Pipeline history version does not match {snapshot_path}."
        )
    normalized_spec = validate_pipeline_spec(snapshot["spec"])
    if normalized_spec["version"] != expected_version:
        raise PipelineSpecError(
            f"Pipeline history spec version does not match {snapshot_path}."
        )
    if snapshot["saved_at"] is not None and not isinstance(
        snapshot["saved_at"], str
    ):
        raise PipelineSpecError(
            f"Invalid save timestamp in {snapshot_path}."
        )
    if not isinstance(snapshot["actor"], str) or not isinstance(
        snapshot["summary"], str
    ):
        raise PipelineSpecError(
            f"Invalid metadata in {snapshot_path}."
        )
    return {**snapshot, "spec": normalized_spec}


def _baseline_snapshot(spec):
    return {
        "version": spec["version"],
        "saved_at": None,
        "actor": "system",
        "summary": "Version initiale du spec du dépôt",
        "spec": copy.deepcopy(spec),
    }


def _history_by_version(spec, history_dir):
    history = {}
    if history_dir.exists():
        for snapshot_path in sorted(history_dir.glob("v*.json")):
            try:
                file_version = int(snapshot_path.stem[1:])
            except ValueError as exc:
                raise PipelineSpecError(
                    f"Invalid pipeline history filename: {snapshot_path.name}."
                ) from exc
            if file_version <= spec["version"]:
                history[file_version] = _read_snapshot(
                    snapshot_path,
                    file_version,
                )
    if spec["version"] not in history:
        history[spec["version"]] = _baseline_snapshot(spec)
    return history


def _metadata_snapshot(version, actor, summary, spec):
    actor = actor.strip()
    summary = summary.strip()
    if not actor or not summary:
        raise InvalidPipelineMetadataError(
            "Actor and change summary must not be empty."
        )
    return {
        "version": version,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "actor": actor,
        "summary": summary,
        "spec": copy.deepcopy(spec),
    }


def _public_history(snapshot):
    return {
        "version": snapshot["version"],
        "saved_at": snapshot["saved_at"],
        "actor": snapshot["actor"],
        "summary": snapshot["summary"],
    }


def get_pipeline_state(spec_path=None, history_dir=None):
    spec_path, history_dir = _resolve_paths(spec_path, history_dir)
    with _store_lock:
        spec = _read_current_spec(spec_path)
        history = _history_by_version(spec, history_dir)
        return {
            "spec": spec,
            "metadata": _public_history(history[spec["version"]]),
        }


def get_pipeline_history(spec_path=None, history_dir=None):
    spec_path, history_dir = _resolve_paths(spec_path, history_dir)
    with _store_lock:
        spec = _read_current_spec(spec_path)
        history = _history_by_version(spec, history_dir)
        return {
            "current_version": spec["version"],
            "versions": [
                _public_history(history[version])
                for version in sorted(history, reverse=True)
            ],
        }


def _write_current_spec(spec_path, spec):
    serialized = yaml.safe_dump(
        spec,
        allow_unicode=True,
        sort_keys=False,
    )
    _atomic_write_text(spec_path, serialized)


def save_pipeline_spec(
    steps,
    expected_version,
    actor="api",
    summary="Modification du pipeline",
    spec_path=None,
    history_dir=None,
):
    spec_path, history_dir = _resolve_paths(spec_path, history_dir)
    with _store_lock:
        current_spec = _read_current_spec(spec_path)
        if expected_version != current_spec["version"]:
            raise SpecVersionConflict(current_spec["version"])
        try:
            validated = validate_pipeline_spec(
                {"version": expected_version, "steps": steps}
            )
        except PipelineSpecError as exc:
            raise InvalidPipelineSpecError(str(exc)) from exc

        new_version = current_spec["version"] + 1
        new_spec = {
            "version": new_version,
            "steps": validated["steps"],
        }
        history = _history_by_version(current_spec, history_dir)
        snapshot = _metadata_snapshot(new_version, actor, summary, new_spec)
        current_snapshot_path = _snapshot_path(
            history_dir,
            current_spec["version"],
        )
        if not current_snapshot_path.exists():
            _write_snapshot(
                history_dir,
                history[current_spec["version"]],
            )

        _write_snapshot(history_dir, snapshot)
        _write_current_spec(spec_path, new_spec)
        return {
            "spec": new_spec,
            "metadata": _public_history(snapshot),
        }


def rollback_pipeline_spec(
    expected_version,
    actor="api",
    spec_path=None,
    history_dir=None,
):
    spec_path, history_dir = _resolve_paths(spec_path, history_dir)
    with _store_lock:
        current_spec = _read_current_spec(spec_path)
        if expected_version != current_spec["version"]:
            raise SpecVersionConflict(current_spec["version"])
        history = _history_by_version(current_spec, history_dir)
        previous_versions = [
            version for version in history if version < current_spec["version"]
        ]
        if not previous_versions:
            raise NoPreviousPipelineVersion(
                "There is no previous pipeline version to restore."
            )

        previous_version = max(previous_versions)
        new_version = current_spec["version"] + 1
        restored_spec = copy.deepcopy(history[previous_version]["spec"])
        restored_spec["version"] = new_version
        restored_spec = validate_pipeline_spec(restored_spec)

        current_snapshot_path = _snapshot_path(
            history_dir,
            current_spec["version"],
        )
        if not current_snapshot_path.exists():
            _write_snapshot(
                history_dir,
                history.get(
                    current_spec["version"],
                    _baseline_snapshot(current_spec),
                ),
            )
        snapshot = _metadata_snapshot(
            new_version,
            actor,
            f"Retour à la version {previous_version}",
            restored_spec,
        )
        _write_snapshot(history_dir, snapshot)
        _write_current_spec(spec_path, restored_spec)
        return {
            "spec": restored_spec,
            "metadata": _public_history(snapshot),
        }
