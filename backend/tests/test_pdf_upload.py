"""Automated tests for Phase 2 PDF validation, security, and PyPDF extraction."""

import hashlib
import io
import logging
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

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
    """Create a valid PDF with drawn graphics and no embedded text (simulates a scan)."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    pdf.rect(72, 600, 400, 120, stroke=1, fill=0)
    pdf.line(72, 600, 472, 720)
    pdf.save()
    return buffer.getvalue()


def _build_encrypted_pdf_bytes(password: str = "secret123") -> bytes:
    """Create a password-protected PDF using PyPDF."""
    base_pdf = _build_pdf_bytes([["Alex Rivera", "Confidential Synthetic Resume"]])
    writer = PdfWriter(clone_from=io.BytesIO(base_pdf))
    writer.encrypt(password)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_sanitize_filename_blocks_traversal_and_unsafe_chars() -> None:
    """Ensure directory traversal and invalid characters are removed from filenames."""
    assert sanitize_filename("../../etc/passwd.pdf") == "passwd.pdf"
    assert sanitize_filename(r"C:\Users\demo\my resume (v1).pdf") == "my_resume_v1_.pdf"
    assert sanitize_filename("   ") == "resume.pdf"
    assert sanitize_filename(None) == "resume.pdf"


def test_validate_pdf_magic_bytes_accepts_pdf_and_rejects_disguised_files() -> None:
    """Ensure genuine PDF headers pass while executables, zips, and text fail."""
    valid_pdf = _build_pdf_bytes([["Sample Resume Content"]])
    assert validate_pdf_magic_bytes(valid_pdf) is True
    assert validate_pdf_magic_bytes(b"") is False
    assert validate_pdf_magic_bytes(b"MZ\x90\x00%PDF-1.7fake") is False
    assert validate_pdf_magic_bytes(b"PK\x03\x04%PDF-1.7fake") is False
    assert validate_pdf_magic_bytes(b"<html>%PDF-1.7</html>") is False
    assert validate_pdf_magic_bytes(b"Just plain text pretending to be a resume") is False


def test_normalize_extracted_text_preserves_lines_and_cleans_spacing() -> None:
    """Ensure line endings and excess spacing normalize without collapsing lines."""
    raw = "ALEX   RIVERA\r\n\r\n\r\nSkills:\tPython,   FastAPI\x00  "
    assert normalize_extracted_text(raw) == "ALEX RIVERA\n\nSkills:\tPython, FastAPI"


def test_upload_valid_multipage_pdf_extracts_text_and_metadata(caplog) -> None:
    """Upload a multi-page synthetic PDF and verify text, page breakdown, and safe logs."""
    client = TestClient(create_app(Settings(app_env="testing")))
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
            files={"file": ("../../alex_resume.pdf", pdf_bytes, "application/pdf")},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["filename"] == "alex_resume.pdf"
    assert payload["file_size_bytes"] == len(pdf_bytes)
    assert payload["content_hash_sha256"] == hashlib.sha256(pdf_bytes).hexdigest()
    assert payload["page_count"] == 2
    assert payload["extraction_status"] == "success"
    assert payload["is_scanned_or_low_text"] is False
    assert payload["warning"] is None
    assert "ALEX RIVERA" in payload["extracted_text"]
    assert "PostgreSQL" in payload["extracted_text"]
    assert len(payload["pages"]) == 2
    assert payload["pages"][0]["page_number"] == 1
    assert payload["pages"][1]["page_number"] == 2

    # Ensure candidate PII and resume text are never written to application logs.
    log_output = caplog.text
    assert "alex.rivera@example.com" not in log_output
    assert "ALEX RIVERA" not in log_output


def test_synthetic_sample_resume_fixture_is_extractable() -> None:
    """Verify the tracked synthetic demo resume PDF parses cleanly via the upload API."""
    sample_path = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "data"
        / "sample_resumes"
        / "synthetic_ai_engineer_resume.pdf"
    )
    assert sample_path.exists()

    client = TestClient(create_app(Settings(app_env="testing")))
    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": (sample_path.name, sample_path.read_bytes(), "application/pdf")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["page_count"] == 2
    assert payload["extraction_status"] == "success"
    assert "TECHNICAL SKILLS" in payload["extracted_text"]


def test_upload_scanned_or_image_only_pdf_returns_clear_ocr_warning() -> None:
    """Ensure PDFs without selectable text return a clear OCR limitation warning."""
    client = TestClient(create_app(Settings(app_env="testing")))
    scanned_bytes = _build_vector_only_pdf_bytes()

    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("scanned_resume.pdf", scanned_bytes, "application/pdf")},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["page_count"] == 1
    assert payload["extraction_status"] == "scanned_or_low_text"
    assert payload["is_scanned_or_low_text"] is True
    assert payload["warning"] == SCANNED_PDF_WARNING
    assert payload["extracted_text"] == ""


def test_upload_empty_pdf_returns_400() -> None:
    """Reject empty 0-byte uploads cleanly."""
    client = TestClient(create_app(Settings(app_env="testing")))

    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )

    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_upload_non_pdf_extension_and_disguised_bytes_return_400() -> None:
    """Reject non-PDF extensions, invalid content types, and spoofed PDF bytes."""
    client = TestClient(create_app(Settings(app_env="testing")))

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
        files={"file": ("fake.pdf", b"NOT A REAL PDF FILE", "application/pdf")},
    )
    assert fake_pdf.status_code == 400
    assert "%PDF-" in fake_pdf.json()["detail"]


def test_upload_corrupted_pdf_returns_422() -> None:
    """Reject corrupted PDFs with a safe 422 error instead of crashing."""
    client = TestClient(create_app(Settings(app_env="testing")))
    corrupted_bytes = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%corrupted-stream"

    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("corrupted.pdf", corrupted_bytes, "application/pdf")},
    )

    assert response.status_code == 422
    assert "corrupted" in response.json()["detail"].lower()


def test_upload_encrypted_pdf_returns_422() -> None:
    """Reject password-protected PDFs with an explicit message."""
    client = TestClient(create_app(Settings(app_env="testing")))
    encrypted_bytes = _build_encrypted_pdf_bytes()

    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("locked.pdf", encrypted_bytes, "application/pdf")},
    )

    assert response.status_code == 422
    assert "encrypted" in response.json()["detail"].lower()


def test_upload_oversized_pdf_returns_413() -> None:
    """Enforce configured maximum upload file size before full parsing."""
    client = TestClient(create_app(Settings(app_env="testing", max_resume_size_mb=1)))
    oversized_payload = b"%PDF-1.7\n" + (b"0" * (1024 * 1024 + 100))

    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("large.pdf", oversized_payload, "application/pdf")},
    )

    assert response.status_code == 413
    assert "maximum allowed size" in response.json()["detail"].lower()


def test_upload_exceeding_page_limit_returns_400() -> None:
    """Reject PDFs exceeding configured max_pdf_pages safety guard."""
    client = TestClient(create_app(Settings(app_env="testing", max_pdf_pages=2)))
    three_page_pdf = _build_pdf_bytes([["Page 1"], ["Page 2"], ["Page 3"]])

    response = client.post(
        "/api/v1/resumes/upload",
        files={"file": ("many_pages.pdf", three_page_pdf, "application/pdf")},
    )

    assert response.status_code == 400
    assert "2 pages" in response.json()["detail"].lower()

