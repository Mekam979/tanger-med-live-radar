import json
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sample_event():
    sample_path = ROOT / "data" / "sample_ais.jsonl"
    with sample_path.open(encoding="utf-8") as sample_file:
        line = next((line for line in sample_file if line.strip()), None)
    assert line is not None, "data/sample_ais.jsonl must contain a sample event"
    return json.loads(line)


@pytest.fixture
def sample_contract():
    contract_path = ROOT / "contracts" / "contract.yaml"
    with contract_path.open(encoding="utf-8") as contract_file:
        return yaml.safe_load(contract_file)
