"""Static pipeline step catalog and validation for the editable DAG specification."""
import copy
import logging
import re
from pathlib import Path

import yaml

PIPELINE_ROOT = Path(__file__).resolve().parents[1]
PIPELINE_SPEC_PATH = PIPELINE_ROOT / "pipeline-config" / "pipeline_spec.yaml"

_TIMEOUT_SCHEMA = {
    "label": "Délai maximal (secondes, 0 = sans limite)",
    "type": "integer",
    "min": 0,
    "max": 86400,
    "default": 0,
}


def _catalog_entry(
    label,
    script,
    partitioned,
    required_task_id=None,
    description="",
    params=None,
    cli_params=None,
):
    parameter_schemas = {"timeout_seconds": dict(_TIMEOUT_SCHEMA)}
    for name, schema in (params or {}).items():
        parameter_schemas[name] = dict(schema)
    return {
        "label": label,
        "description": description,
        "script": script,
        "partitioned": partitioned,
        "required": required_task_id is not None,
        "required_task_id": required_task_id,
        "params": parameter_schemas,
        "cli_params": dict(cli_params or {}),
    }


PIPELINE_CATALOG = {
    "validate": _catalog_entry(
        "Valider Bronze vers Silver",
        "validate.py",
        partitioned=True,
        required_task_id="validate_bronze_to_silver",
        description=(
            "Vérifie les événements Bronze avec le contrat YAML, écrit les "
            "événements valides en Silver et place les rejets en quarantaine."
        ),
    ),
    "record_metrics": _catalog_entry(
        "Enregistrer les métriques qualité",
        "record_metrics.py",
        partitioned=True,
        description=(
            "Enregistre pour la partition les lignes lues, validées et "
            "rejetées, ainsi que le score de qualité."
        ),
    ),
    "load_silver": _catalog_entry(
        "Charger Silver dans PostgreSQL",
        "load_silver.py",
        partitioned=True,
        required_task_id="load_silver_to_postgres",
        description=(
            "Charge les événements Silver dans PostgreSQL en utilisant "
            "event_id pour éviter les doublons lors des rechargements."
        ),
    ),
    "transform": _catalog_entry(
        "Enrichir les positions",
        "transform.py",
        partitioned=True,
        description=(
            "Enrichit les positions avec la distance au port, la vitesse "
            "et la zone opérationnelle."
        ),
    ),
    "gold": _catalog_entry(
        "Reconstruire les tables Gold",
        "gold.py",
        partitioned=True,
        description=(
            "Reconstruit les agrégats Gold utilisés par le radar, la "
            "répartition par zone et le trafic horaire."
        ),
    ),
    "weather": _catalog_entry(
        "Récupérer la météo",
        "weather.py",
        partitioned=False,
        description=(
            "Récupère les observations météo Open-Meteo et les enregistre "
            "dans PostgreSQL."
        ),
    ),
    "detect_teleportation": _catalog_entry(
        "Détecter les sauts de position",
        "detect_teleportation.py",
        partitioned=True,
        description=(
            "Compare les positions consécutives de chaque MMSI et enregistre "
            "celles dont la vitesse implicite dépasse le seuil."
        ),
        params={
            "vitesse_max_noeuds": {
                "label": "Vitesse maximale plausible (nœuds)",
                "type": "number",
                "min": 0,
                "max": 500,
                "default": 60,
            }
        },
        cli_params={"vitesse_max_noeuds": "--vitesse-max-noeuds"},
    ),
    "zone_alerts": _catalog_entry(
        "Détecter les alertes par zone",
        "zone_alerts.py",
        partitioned=True,
        description=(
            "Compte les navires par zone et enregistre une alerte lorsque "
            "le seuil paramétré est dépassé."
        ),
        params={
            "seuil_au_port": {
                "label": "Seuil AU_PORT (navires)",
                "type": "integer",
                "min": 0,
                "max": 100000,
                "default": None,
                "required": True,
            },
            "seuil_mouillage": {
                "label": "Seuil MOUILLAGE (navires)",
                "type": "integer",
                "min": 0,
                "max": 100000,
                "default": None,
                "required": True,
            },
            "seuil_approche": {
                "label": "Seuil APPROCHE (navires)",
                "type": "integer",
                "min": 0,
                "max": 100000,
                "default": None,
                "required": True,
            },
            "seuil_transit": {
                "label": "Seuil TRANSIT (navires)",
                "type": "integer",
                "min": 0,
                "max": 100000,
                "default": None,
                "required": True,
            },
        },
        cli_params={
            "seuil_au_port": "--seuil-au-port",
            "seuil_mouillage": "--seuil-mouillage",
            "seuil_approche": "--seuil-approche",
            "seuil_transit": "--seuil-transit",
        },
    ),
}

DEFAULT_PIPELINE_SPEC = {
    "version": 1,
    "steps": [
        {
            "id": "validate_bronze_to_silver",
            "type": "validate",
            "params": {"timeout_seconds": 0},
            "depends_on": [],
            "enabled": True,
        },
        {
            "id": "record_pipeline_metrics",
            "type": "record_metrics",
            "params": {"timeout_seconds": 0},
            "depends_on": ["validate_bronze_to_silver"],
            "enabled": True,
        },
        {
            "id": "load_silver_to_postgres",
            "type": "load_silver",
            "params": {"timeout_seconds": 0},
            "depends_on": ["record_pipeline_metrics"],
            "enabled": True,
        },
        {
            "id": "transform_enrich",
            "type": "transform",
            "params": {"timeout_seconds": 0},
            "depends_on": ["load_silver_to_postgres"],
            "enabled": True,
        },
        {
            "id": "build_gold",
            "type": "gold",
            "params": {"timeout_seconds": 0},
            "depends_on": ["transform_enrich"],
            "enabled": True,
        },
        {
            "id": "fetch_weather",
            "type": "weather",
            "params": {"timeout_seconds": 0},
            "depends_on": [],
            "enabled": True,
        },
    ],
}

_STEP_FIELDS = {"id", "type", "params", "depends_on", "enabled"}
_TASK_ID_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,62}\Z")


class PipelineSpecError(ValueError):
    """Raised when a pipeline specification is unsafe or inconsistent."""


def get_default_pipeline_spec():
    return copy.deepcopy(DEFAULT_PIPELINE_SPEC)


def validate_pipeline_spec(spec):
    """Validate a spec and return a normalized copy with parameter defaults."""
    if not isinstance(spec, dict) or set(spec) != {"version", "steps"}:
        raise PipelineSpecError("Spec must contain only 'version' and 'steps'.")
    if (
        isinstance(spec["version"], bool)
        or not isinstance(spec["version"], int)
        or spec["version"] < 1
    ):
        raise PipelineSpecError("'version' must be a positive integer.")
    if not isinstance(spec["steps"], list) or not spec["steps"]:
        raise PipelineSpecError("'steps' must be a non-empty list.")

    normalized_steps = []
    steps_by_id = {}
    for index, step in enumerate(spec["steps"]):
        location = f"steps[{index}]"
        if not isinstance(step, dict) or set(step) != _STEP_FIELDS:
            raise PipelineSpecError(
                f"{location} must contain exactly {sorted(_STEP_FIELDS)}."
            )

        step_id = step["id"]
        if not isinstance(step_id, str) or not _TASK_ID_PATTERN.fullmatch(step_id):
            raise PipelineSpecError(
                f"{location}.id must be a lowercase Airflow-safe identifier."
            )
        if step_id in steps_by_id:
            raise PipelineSpecError(f"Duplicate step id '{step_id}'.")

        step_type = step["type"]
        if not isinstance(step_type, str) or step_type not in PIPELINE_CATALOG:
            raise PipelineSpecError(
                f"Unknown step type '{step_type}' at {location}."
            )
        catalog_entry = PIPELINE_CATALOG[step_type]

        if not isinstance(step["enabled"], bool):
            raise PipelineSpecError(f"{location}.enabled must be a boolean.")
        if not isinstance(step["params"], dict):
            raise PipelineSpecError(f"{location}.params must be a mapping.")
        unknown_params = set(step["params"]) - set(catalog_entry["params"])
        if unknown_params:
            raise PipelineSpecError(
                f"Unknown parameters for type '{step_type}': "
                f"{', '.join(sorted(map(str, unknown_params)))}."
            )

        normalized_params = {}
        for name, schema in catalog_entry["params"].items():
            value = step["params"].get(name, schema["default"])
            if value is None and schema.get("required"):
                raise PipelineSpecError(
                    f"{location}.params.{name} is required."
                )
            parameter_type = schema["type"]
            if parameter_type == "integer":
                valid_type = isinstance(value, int) and not isinstance(value, bool)
            elif parameter_type == "number":
                valid_type = isinstance(value, (int, float)) and not isinstance(
                    value, bool
                )
            elif parameter_type == "string":
                valid_type = isinstance(value, str)
            elif parameter_type == "boolean":
                valid_type = isinstance(value, bool)
            else:
                raise PipelineSpecError(
                    f"Unsupported catalog parameter type '{parameter_type}'."
                )
            if not valid_type:
                raise PipelineSpecError(
                    f"{location}.params.{name} must be {parameter_type}."
                )
            if parameter_type in {"integer", "number"} and not (
                schema["min"] <= value <= schema["max"]
            ):
                raise PipelineSpecError(
                    f"{location}.params.{name} must be between "
                    f"{schema['min']} and {schema['max']}."
                )
            normalized_params[name] = value

        dependencies = step["depends_on"]
        if (
            not isinstance(dependencies, list)
            or any(not isinstance(dependency, str) for dependency in dependencies)
        ):
            raise PipelineSpecError(f"{location}.depends_on must be a list of ids.")
        if len(dependencies) != len(set(dependencies)):
            raise PipelineSpecError(f"{location}.depends_on contains duplicates.")
        if step_id in dependencies:
            raise PipelineSpecError(f"Step '{step_id}' cannot depend on itself.")

        normalized_step = {
            "id": step_id,
            "type": step_type,
            "params": normalized_params,
            "depends_on": list(dependencies),
            "enabled": step["enabled"],
        }
        normalized_steps.append(normalized_step)
        steps_by_id[step_id] = normalized_step

    for step in normalized_steps:
        for dependency in step["depends_on"]:
            if dependency not in steps_by_id:
                raise PipelineSpecError(
                    f"Step '{step['id']}' depends on unknown step '{dependency}'."
                )
            if not steps_by_id[dependency]["enabled"]:
                raise PipelineSpecError(
                    f"Step '{step['id']}' depends on disabled step '{dependency}'."
                )

    for step_type, catalog_entry in PIPELINE_CATALOG.items():
        if not catalog_entry["required"]:
            continue
        required_id = catalog_entry["required_task_id"]
        required_step = steps_by_id.get(required_id)
        if (
            required_step is None
            or required_step["type"] != step_type
            or not required_step["enabled"]
        ):
            raise PipelineSpecError(
                f"Required step '{required_id}' (type '{step_type}') "
                "must be present and enabled."
            )

    remaining_dependencies = {
        step_id: len(step["depends_on"]) for step_id, step in steps_by_id.items()
    }
    dependents = {step_id: [] for step_id in steps_by_id}
    for step in normalized_steps:
        for dependency in step["depends_on"]:
            dependents[dependency].append(step["id"])
    ready = [
        step_id
        for step_id, dependency_count in remaining_dependencies.items()
        if dependency_count == 0
    ]
    visited_count = 0
    while ready:
        step_id = ready.pop()
        visited_count += 1
        for dependent in dependents[step_id]:
            remaining_dependencies[dependent] -= 1
            if remaining_dependencies[dependent] == 0:
                ready.append(dependent)
    if visited_count != len(normalized_steps):
        raise PipelineSpecError("Pipeline dependencies contain a cycle.")

    return {"version": spec["version"], "steps": normalized_steps}


def build_task_plan(spec):
    """Resolve validated step types to static scripts without accepting commands."""
    validated_spec = validate_pipeline_spec(spec)
    return [
        {
            **step,
            "script": PIPELINE_CATALOG[step["type"]]["script"],
            "partitioned": PIPELINE_CATALOG[step["type"]]["partitioned"],
            "cli_params": dict(PIPELINE_CATALOG[step["type"]]["cli_params"]),
        }
        for step in validated_spec["steps"]
        if step["enabled"]
    ]


def load_pipeline_spec(path=None, logger=None):
    """Load a spec; invalid files are logged and replaced by the safe default."""
    logger = logger or logging.getLogger(__name__)
    spec_path = Path(path) if path is not None else PIPELINE_SPEC_PATH
    try:
        raw_spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        return validate_pipeline_spec(raw_spec)
    except (OSError, UnicodeError, yaml.YAMLError, PipelineSpecError) as exc:
        logger.error(
            "Invalid pipeline spec at %s: %s. Falling back to the default spec.",
            spec_path,
            exc,
        )
        return validate_pipeline_spec(get_default_pipeline_spec())
