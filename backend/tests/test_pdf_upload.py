"""Automated tests for PDF validation, security, extraction, and authentication."""

import hashlib
import io
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

import app.db.connection as db_connection
import app.core.auth_security as auth_security

from app.core.config import Settings
from app.core.security import sanitize_filename, validate_pdf_magic_bytes
from app.main import create_app
from app.services.pdf_extractor import SCANNED_PDF_WARNING, normalize_extracted_text


def _build_pdf_bytes(pages_lines: list[list[str]]) -> bytes:
    """Create a valid in-memory PDF document using ReportLab for tests."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)

    for page_index, lines in enumerate(pages_lines):
        if page_index > 0:
            pdf.showPage()

        y_pos = 750
        for line in lines:
            pdf.drawString(50, y_pos, line)
            y_pos -= 18

    pdf.save()
    return buffer.getvalue()


def _build_vector_only_pdf_bytes() -> bytes:
    """Create a valid PDF with graphics and no embedded text."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.rect(72, 600, 400, 120, stroke=1, fill=0)
    pdf.line(72, 600, 472, 720)
    pdf.save()
    return buffer.getvalue()


def _build_encrypted_pdf_bytes(password: str = "secret123") -> bytes:
    """Create a password-protected PDF using PyPDF."""
    base_pdf = _build_pdf_bytes(
        [["Alex Rivera", "Confidential Synthetic Resume"]]
    )
    writer = PdfWriter(clone_from=io.BytesIO(base_pdf))
    writer.encrypt(password)

    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture
def client_factory(tmp_path, monkeypatch):
    """Create authenticated test clients with an isolated temporary database."""

    db_path = tmp_path / "test_resumes.db"

    monkeypatch.setattr(
        db_connection,
        "get_database_path",
        lambda: db_path,
    )

    settings_holder = {}

    monkeypatch.setattr(
        auth_security,
        "get_settings",
        lambda: settings_holder["settings"],
    )

    clients = []

    def create_authenticated_client(**overrides):
        settings = Settings(
            app_env="testing",
            jwt_secret_key="test-only-secret-key-at-least-32-bytes-long",
            **overrides,
        )

        settings_holder["settings"] = settings

        client = TestClient(create_app(settings))
        client.__enter__()

        register_response = client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Resume Test User",
                "email": "resume-test@example.com",
                "password": "TestPassword123!",
            },
        )

        assert register_response.status_code == 201, (
            f"Test user registration failed: {register_response.text}"
        )

        login_response = client.post(
            "/api/v1/auth/login",
            json={
                "email": "resume-test@example.com",
                "password": "TestPassword123!",
            },
        )

        assert login_response.status_code == 200, (
            f"Test user login failed: {login_response.text}"
        )

        token = login_response.json()["access_token"]

        client.headers.update(
            {"Authorization": f"Bearer {token}"}
        )

        clients.append(client)
        return client

    yield create_authenticated_client

    for client in clients:
        client.close()


def test_sanitize_filename_blocks_traversal_and_unsafe_chars() -> None:
    """Ensure directory traversal and invalid characters are removed."""
    assert sanitize_filename("../../etc/passwd.pdf") == "passwd.pdf"
    assert sanitize_filename(
        r"C:\Users\demo\my resume (v1).pdf"
    ) == "my_resume_v1_.pdf"
    assert sanitize_filename("   ") == "resume.pdf"
    assert sanitize_filename(None) == "resume.pdf"


def test_validate_pdf_magic_bytes_accepts_pdf_and_rejects_disguised_files() -> None:
    """Ensure genuine PDF headers pass while disguised files fail."""
    valid_pdf = _build_pdf_bytes([["Sample Resume Content"]])

    assert validate_pdf_magic_bytes(valid_pdf) is True
    assert validate_pdf_magic_bytes(b"") is False
    assert validate_pdf_magic_bytes(b"MZ\x90\x00%PDF-1.7fake") is False
    assert validate_pdf_magic_bytes(b"PK\x03\x04%PDF-1.7fake") is False
    assert validate_pdf_magic_bytes(b"<html>%PDF-1.7</html>") is False
    assert validate_pdf_magic_bytes(
        b"Just plain text pretending to be a resume"
    ) is False


def test_normalize_extracted_text_preserves_lines_and_cleans_spacing() -> None:
    """Ensure line endings and excess spacing normalize correctly."""
    raw = "ALEX   RIVERA\r\n\r\n\r\nSkills:\tPython,   FastAPI\x00  "

    assert normalize_extracted_text(raw) == (
        "ALEX RIVERA\n\nSkills:\tPython, FastAPI"
    )


def test_upload_valid_multipage_pdf_extracts_text_and_metadata(
    caplog,
    client_factory,
) -> None:
    """Upload a multi-page PDF and verify text, metadata, and safe logs."""
    client = client_factory()

    pdf_bytes = _build_pdf_bytes(
        [
            [
                "ALEX RIVERA",
                "Email: alex.rivera@example.com",
                "Skills: Python, FastAPI, PostgreSQL, Scikit-learn",
            ],
            [
                "EXPERIENCE",
                "Software Engineering Intern - Synthetic Corp (2025)",
                "Built automated document processing pipelines.",
            ],
        ]
    )

    with caplog.at_level(logging.INFO):
        response = client.post(
            "/api/v1/resumes/upload",
            files={
                "file": (
                    "../../alex_resume.pdf",
                    pdf_bytes,
                    "application/pdf",
                )
            },
        )

    assert response.status_code == 200

    payload = response.json()

    assert payload["filename"] == "alex_resume.pdf"
    assert payload["file_size_bytes"] == len(pdf_bytes)
    assert payload["content_hash_sha256"] == hashlib.sha256(
        pdf_bytes
    ).hexdigest()
    assert payload["page_count"] == 2
    assert payload["extraction_status"] == "success"
    assert payload["is_scanned_or_low_text"] is False
    assert payload["warning"] is None
    assert "ALEX RIVERA" in payload["extracted_text"]
    assert "PostgreSQL" in payload["extracted_text"]
    assert len(payload["pages"]) == 2
    assert payload["pages"][0]["page_number"] == 1
    assert payload["pages"][1]["page_number"] == 2

    log_output = caplog.text
    assert "alex.rivera@example.com" not in log_output
    assert "ALEX RIVERA" not in log_output


def test_synthetic_sample_resume_fixture_is_extractable(
    client_factory,
) -> None:
    """Verify the tracked synthetic demo resume PDF parses cleanly."""
    sample_path = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "data"
        / "sample_resumes"
        / "synthetic_ai_engineer_resume.pdf"
    )

    assert sample_path.exists()

    client = client_factory()

    response = client.post(
        "/api/v1/resumes/upload",
        files={
            "file": (
                sample_path.name,
                sample_path.read_bytes(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 200

    payload = response.json()
    assert payload["page_count"] == 2
    assert payload["extraction_status"] == "success"
    assert "TECHNICAL SKILLS" in payload["extracted_text"]


def test_upload_scanned_or_image_only_pdf_returns_clear_ocr_warning(
    client_factory,
) -> None:
    """Ensure PDFs without selectable text return an OCR warning."""
    client = client_factory()
    scanned_bytes = _build_vector_only_pdf_bytes()

    response = client.post(
        "/api/v1/resumes/upload",
        files={
            "file": (
                "scanned_resume.pdf",
                scanned_bytes,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 200

    payload = response.json()
    assert payload["page_count"] == 1
    assert payload["extraction_status"] == "scanned_or_low_text"
    assert payload["is_scanned_or_low_text"] is True
    assert payload["warning"] == SCANNED_PDF_WARNING
    assert payload["extracted_text"] == ""


def test_upload_empty_pdf_returns_400(client_factory) -> None:
    """Reject empty 0-byte uploads cleanly."""
    client = client_factory()

    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )

    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_upload_non_pdf_extension_and_disguised_bytes_return_400(
    client_factory,
) -> None:
    """Reject non-PDF extensions, invalid content types, and spoofed bytes."""
    client = client_factory()

    wrong_ext = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("resume.txt", b"Plain text resume", "text/plain")},
    )
    assert wrong_ext.status_code == 400

    wrong_mime = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("resume.pdf", b"%PDF-1.7", "image/png")},
    )
    assert wrong_mime.status_code == 400

    fake_pdf = client.post(
        "/api/v1/resumes/upload",
        files={
            "file": (
                "fake.pdf",
                b"NOT A REAL PDF FILE",
                "application/pdf",
            )
        },
    )

    assert fake_pdf.status_code == 400
    assert "%PDF-" in fake_pdf.json()["detail"]


def test_upload_corrupted_pdf_returns_422(client_factory) -> None:
    """Reject corrupted PDFs with a safe 422 error."""
    client = client_factory()

    corrupted_bytes = (
        b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>"
        b"\nendobj\n%%corrupted-stream"
    )

    response = client.post(
        "/api/v1/resumes/upload",
        files={
            "file": (
                "corrupted.pdf",
                corrupted_bytes,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 422
    assert "corrupted" in response.json()["detail"].lower()


def test_upload_encrypted_pdf_returns_422(client_factory) -> None:
    """Reject password-protected PDFs with an explicit message."""
    client = client_factory()
    encrypted_bytes = _build_encrypted_pdf_bytes()

    response = client.post(
        "/api/v1/resumes/upload",
        files={
            "file": (
                "locked.pdf",
                encrypted_bytes,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 422
    assert "encrypted" in response.json()["detail"].lower()


def test_upload_oversized_pdf_returns_413(client_factory) -> None:
    """Enforce configured maximum upload size."""
    client = client_factory(max_resume_size_mb=1)

    oversized_payload = b"%PDF-1.7\n" + (
        b"0" * (1024 * 1024 + 100)
    )

    response = client.post(
        "/api/v1/resumes/upload",
        files={
            "file": (
                "large.pdf",
                oversized_payload,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
    assert "maximum allowed size" in response.json()["detail"].lower()


def test_upload_exceeding_page_limit_returns_400(client_factory) -> None:
    """Reject PDFs exceeding the configured maximum page count."""
    client = client_factory(max_pdf_pages=2)

    three_page_pdf = _build_pdf_bytes(
        [["Page 1"], ["Page 2"], ["Page 3"]]
    )

    response = client.post(
        "/api/v1/resumes/upload",
        files={
            "file": (
                "many_pages.pdf",
                three_page_pdf,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 400
    assert "2 pages" in response.json()["detail"].lower()

"""Tests for resume storage, history, ownership, and deletion."""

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
    """Create an isolated test database and authenticated test client."""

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
    """Register a test user and return an access token."""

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


def _build_pdf():
    """Build a small synthetic resume PDF."""

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)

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


def _upload_resume(client, token):
    """Upload a test resume and return its response."""

    return client.post(
        "/api/v1/resumes/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "alex_resume.pdf",
                _build_pdf(),
                "application/pdf",
            )
        },
    )


def test_resume_upload_is_saved_in_user_history(client):
    """Uploaded resume should appear in the owner's history."""

    token = _register_and_login(
        client, "Student One", "one@example.com"
    )

    upload = _upload_resume(client, token)

    assert upload.status_code == 200
    resume_id = upload.json()["resume_id"]

    history = client.get(
        "/api/v1/resumes/history",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert history.status_code == 200
    data = history.json()

    assert data["total_records"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["resume_id"] == resume_id
    assert data["items"][0]["filename"] == "alex_resume.pdf"


def test_user_can_view_own_resume_details(client):
    """Owner should be able to retrieve the stored resume."""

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
    """A user must not access another user's resume."""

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
    """A user must not delete another user's resume."""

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
    """Owner should be able to delete their resume."""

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
    """Resume history must reject unauthenticated requests."""

    response = client.get("/api/v1/resumes/history")

    assert response.status_code == 401
