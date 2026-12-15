"""Pytest fixtures providing isolated temporary SQLite databases."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJ_DIR = Path(__file__).resolve().parent.parent
if str(PROJ_DIR) not in sys.path:
    sys.path.insert(0, str(PROJ_DIR))

from backend.app import app  # noqa: E402
from backend.db import init_db  # noqa: E402


@pytest.fixture()
def empty_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Provide a TestClient backed by an empty, isolated temporary SQLite database."""
    db_file = tmp_path / "empty_ledger.db"
    monkeypatch.setenv("SHOP_DB_PATH", str(db_file))
    monkeypatch.setenv("SHOP_SEED_ON_STARTUP", "false")
    init_db(db_path=db_file, seed=False)
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def seeded_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Provide a TestClient backed by an isolated SQLite DB seeded from data/*.csv."""
    db_file = tmp_path / "seeded_ledger.db"
    monkeypatch.setenv("SHOP_DB_PATH", str(db_file))
    monkeypatch.setenv("SHOP_SEED_ON_STARTUP", "true")
    init_db(db_path=db_file, seed=True)
    with TestClient(app) as client:
        yield client
