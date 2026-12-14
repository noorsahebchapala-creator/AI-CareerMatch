"""Tests for application startup, root metadata, and health endpoint."""

from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_root_endpoint_returns_service_metadata() -> None:
    """Verify the root endpoint identifies the service and docs URL."""
    client = TestClient(create_app(Settings(app_env="testing")))

    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "AI CareerMatch"
    assert payload["docs_url"] == "/docs"
    assert payload["health_url"] == "/api/v1/health"


def test_health_endpoint_returns_ok_status() -> None:
    """Verify the versioned health endpoint returns expected configuration fields."""
    client = TestClient(create_app(Settings(app_env="testing", llm_provider="none")))

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "AI CareerMatch"
    assert payload["environment"] == "testing"
    assert payload["llm_provider"] == "none"
    assert isinstance(payload["semantic_matching_enabled"], bool)


def test_backend_package_imports_from_repo_root() -> None:
    """Verify `backend.main` and `backend.app.main` resolve when run from the repo root."""
    repo_root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import backend.main, backend.app.main; assert backend.main.app.title == 'AI CareerMatch'",
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

