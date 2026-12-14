"""ASGI entrypoint supporting execution from both `backend/` and the project root."""

from pathlib import Path
import sys

_BACKEND_DIR = str(Path(__file__).resolve().parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.main import app, create_app  # noqa: E402

__all__ = ["app", "create_app"]
