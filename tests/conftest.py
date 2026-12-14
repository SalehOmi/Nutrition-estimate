import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Every test gets its own empty SQLite database."""
    path = tmp_path / 'test.db'
    monkeypatch.setenv('MEALWISE_DB_PATH', str(path))
    return path
