"""Application configuration resolved dynamically from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = BASE_DIR / "data" / "shop_ledger.db"
FRONTEND_DIR = BASE_DIR / "frontend"


def get_db_path() -> Path:
    """Return the active SQLite database path."""
    raw = os.getenv("SHOP_DB_PATH")
    return Path(raw) if raw else DEFAULT_DB_PATH


def get_data_dir() -> Path:
    """Return the seed CSV data directory."""
    raw = os.getenv("SHOP_DATA_DIR")
    return Path(raw) if raw else DEFAULT_DATA_DIR


def should_seed_on_startup() -> bool:
    """Return whether empty tables should be seeded from CSV on startup."""
    return os.getenv("SHOP_SEED_ON_STARTUP", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
