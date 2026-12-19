
"""Tests for resume storage, history, search, filtering, sorting, and ownership."""

import io

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

import app.db.connection as db_connection
import app.core.auth_security as auth_security

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Create an isolated test database."""

    test_database = tmp_path / "test_resumes.db"

    monkeypatch.setattr(
        db_connection,
        "get_database_path",
        lambda: test_database,
    )

    test_settings = Settings(
        app_env="testing",
        jwt_secret_key="test-only-secret-key-at-least-32-bytes-long",
    )

    monkeypatch.setattr(
        auth_security,
        "get_settings",
        lambda: test_settings,
    )

    with TestClient(create_app(test_settings)) as test_client:
        yield test_client


def _register_and_login(client, name, email):
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": name,
            "email": email,
            "password": "TestPass123!",
        },
    )
    assert registration.status_code == 201

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "TestPass123!",
        },
    )
    assert login.status_code == 200

    return login.json()["access_token"]


def _build_pdf(lines=None):
    """Build a PDF with the supplied text."""

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)

    if lines is None:
        lines = [
            "ALEX RIVERA",
            "Email: alex.rivera@example.com",
            "Skills: Python, FastAPI, SQL",
            "Education: Bachelor of Technology",
        ]

    y = 750
    for line in lines:
        pdf.drawString(50, y, line)
        y -= 25

    pdf.save()
    return buffer.getvalue()


def _upload_resume(
    client,
    token,
    filename="alex_resume.pdf",
    pdf_bytes=None,
):
    """Upload a PDF using the supplied filename and content."""

    if pdf_bytes is None:
        pdf_bytes = _build_pdf()

    return client.post(
        "/api/v1/resumes/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                filename,
                pdf_bytes,
                "application/pdf",
            )
        },
    )


def _history(client, token, **params):
    """Get authenticated resume history with optional query parameters."""

    return client.get(
        "/api/v1/resumes/history",
        headers={"Authorization": f"Bearer {token}"},
        params=params,
    )


def test_resume_upload_is_saved_in_user_history(client):
    token = _register_and_login(
        client, "Student One", "one@example.com"
    )

    upload = _upload_resume(client, token)
    assert upload.status_code == 200
    resume_id = upload.json()["resume_id"]

    history = _history(client, token)

    assert history.status_code == 200
    data = history.json()
    assert data["total_records"] == 1
    assert data["items"][0]["resume_id"] == resume_id


def test_user_can_view_own_resume_details(client):
    token = _register_and_login(
        client, "Student One", "one@example.com"
    )

    upload = _upload_resume(client, token)
    resume_id = upload.json()["resume_id"]

    response = client.get(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["resume_id"] == resume_id
    assert "ALEX RIVERA" in response.json()["extracted_text"]


def test_user_cannot_view_another_users_resume(client):
    token_one = _register_and_login(
        client, "Student One", "one@example.com"
    )
    token_two = _register_and_login(
        client, "Student Two", "two@example.com"
    )

    upload = _upload_resume(client, token_one)
    resume_id = upload.json()["resume_id"]

    response = client.get(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {token_two}"},
    )

    assert response.status_code == 404


def test_user_cannot_delete_another_users_resume(client):
    token_one = _register_and_login(
        client, "Student One", "one@example.com"
    )
    token_two = _register_and_login(
        client, "Student Two", "two@example.com"
    )

    upload = _upload_resume(client, token_one)
    resume_id = upload.json()["resume_id"]

    response = client.delete(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {token_two}"},
    )

    assert response.status_code == 404

    owner_check = client.get(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {token_one}"},
    )
    assert owner_check.status_code == 200


def test_owner_can_delete_own_resume(client):
    token = _register_and_login(
        client, "Student One", "one@example.com"
    )

    upload = _upload_resume(client, token)
    resume_id = upload.json()["resume_id"]

    deletion = client.delete(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert deletion.status_code == 200
    assert deletion.json()["resume_id"] == resume_id

    details = client.get(
        f"/api/v1/resumes/{resume_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert details.status_code == 404


def test_resume_history_requires_authentication(client):
    response = client.get("/api/v1/resumes/history")
    assert response.status_code == 401


def test_resume_history_search_by_filename(client):
    token = _register_and_login(
        client, "Student One", "one@example.com"
    )

    first = _upload_resume(
        client, token, filename="python_developer.pdf"
    )
    second = _upload_resume(
        client, token, filename="java_developer.pdf"
    )

    assert first.status_code == 200
    assert second.status_code == 200

    response = _history(
        client, token, search="python"
    )

    assert response.status_code == 200
    data = response.json()
    assert data["total_records"] == 1
    assert data["items"][0]["filename"] == "python_developer.pdf"


def test_resume_history_filter_by_extraction_status(client):
    token = _register_and_login(
        client, "Student One", "one@example.com"
    )

    successful_upload = _upload_resume(
        client, token, filename="complete_resume.pdf"
    )

    scanned_upload = _upload_resume(
        client,
        token,
        filename="scanned_resume.pdf",
        pdf_bytes=_build_pdf(["X"]),
    )

    assert successful_upload.status_code == 200
    assert scanned_upload.status_code == 200

    assert successful_upload.json()["extraction_status"] == "success"
    assert scanned_upload.json()["extraction_status"] == "scanned_or_low_text"

    response = _history(
        client, token, extraction_status="scanned_or_low_text"
    )

    assert response.status_code == 200
    data = response.json()
    assert data["total_records"] == 1
    assert data["items"][0]["filename"] == "scanned_resume.pdf"


def test_resume_history_sort_newest_and_oldest(client):
    token = _register_and_login(
        client, "Student One", "one@example.com"
    )

    first = _upload_resume(
        client, token, filename="first_resume.pdf"
    )
    second = _upload_resume(
        client, token, filename="second_resume.pdf"
    )
    third = _upload_resume(
        client, token, filename="third_resume.pdf"
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 200

    newest = _history(client, token, sort_order="newest")
    oldest = _history(client, token, sort_order="oldest")

    assert newest.status_code == 200
    assert oldest.status_code == 200

    newest_ids = [
        item["resume_id"] for item in newest.json()["items"]
    ]
    oldest_ids = [
        item["resume_id"] for item in oldest.json()["items"]
    ]

    assert newest_ids == [
        third.json()["resume_id"],
        second.json()["resume_id"],
        first.json()["resume_id"],
    ]

    assert oldest_ids == [
        first.json()["resume_id"],
        second.json()["resume_id"],
        third.json()["resume_id"],
    ]


def test_resume_history_pagination(client):
    token = _register_and_login(
        client, "Student One", "one@example.com"
    )

    for index in range(5):
        upload = _upload_resume(
            client, token, filename=f"resume_{index}.pdf"
        )
        assert upload.status_code == 200

    first_page = _history(
        client, token, page=1, limit=2
    )
    second_page = _history(
        client, token, page=2, limit=2
    )
    third_page = _history(
        client, token, page=3, limit=2
    )

    assert first_page.status_code == 200
    assert second_page.status_code == 200
    assert third_page.status_code == 200

    assert first_page.json()["total_records"] == 5
    assert first_page.json()["total_pages"] == 3
    assert first_page.json()["current_page"] == 1
    assert len(first_page.json()["items"]) == 2
    assert len(second_page.json()["items"]) == 2
    assert len(third_page.json()["items"]) == 1


def test_resume_history_only_shows_authenticated_users_resumes(client):
    token_one = _register_and_login(
        client, "Student One", "one@example.com"
    )
    token_two = _register_and_login(
        client, "Student Two", "two@example.com"
    )

    upload_one = _upload_resume(
        client, token_one, filename="student_one_resume.pdf"
    )
    upload_two = _upload_resume(
        client, token_two, filename="student_two_resume.pdf"
    )

    assert upload_one.status_code == 200
    assert upload_two.status_code == 200

    history_one = _history(client, token_one)
    history_two = _history(client, token_two)

    assert history_one.status_code == 200
    assert history_two.status_code == 200

    assert history_one.json()["total_records"] == 1
    assert history_two.json()["total_records"] == 1

    assert (
        history_one.json()["items"][0]["filename"]
        == "student_one_resume.pdf"
    )
    assert (
        history_two.json()["items"][0]["filename"]
        == "student_two_resume.pdf"
    )
