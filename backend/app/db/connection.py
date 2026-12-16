
"""SQLite database connection utilities."""

import sqlite3
from pathlib import Path

from app.core.config import get_settings


def get_database_path() -> Path:
    """Resolve the SQLite database path from application settings."""
    database_url = get_settings().database_url

    if not database_url.startswith("sqlite:///"):
        raise ValueError("Only SQLite database URLs are supported.")

    database_file = database_url.replace("sqlite:///", "", 1)
    path = Path(database_file)

    if not path.is_absolute():
        path = Path.cwd() / path

    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_connection() -> sqlite3.Connection:
    """Create and return a SQLite database connection."""
    connection = sqlite3.connect(get_database_path())
    connection.row_factory = sqlite3.Row
    return connection
