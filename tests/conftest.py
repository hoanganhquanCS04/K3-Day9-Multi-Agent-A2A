import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"
INPUT_DIR = REPO_ROOT / "input"


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return DATA_DIR


@pytest.fixture(scope="session")
def dataset(data_dir: Path):
    from src.domain.loader import load_dataset

    return load_dataset(data_dir)


@pytest.fixture(scope="session")
def cases() -> list[dict]:
    """All 50 input cases, sorted by case_id."""
    paths = sorted(INPUT_DIR.glob("EC_*.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


@pytest.fixture(scope="session")
def case_by_id(cases: list[dict]) -> dict[str, dict]:
    return {c["case_id"]: c for c in cases}
