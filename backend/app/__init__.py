"""AI CareerMatch backend application package."""

from pathlib import Path
import sys

# Allow importing `app.*` whether running inside `backend/` or from the repo root.
_BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)
