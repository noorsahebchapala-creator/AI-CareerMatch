"""PDF validation and text extraction service built on PyPDF."""

import hashlib
import io
import re
from dataclasses import dataclass
from typing import Literal

from pypdf import PdfReader
from pypdf.errors import PdfReadError, PdfStreamError

from app.core.security import validate_pdf_magic_bytes

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HORIZONTAL_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")

SCANNED_PDF_WARNING = (
    "No meaningful selectable text was extracted from this PDF. "
    "It appears to be a scanned or image-only document. "
    "PyPDF extracts embedded text only and OCR is not enabled in this version; "
    "please upload a text-based PDF export."
)


class PDFExtractionError(Exception):
    """Base error for PDF validation and extraction failures."""


class PDFValidationError(PDFExtractionError):
    """Raised when the uploaded payload fails format, emptiness, or limit checks."""


class PDFTooLargeError(PDFExtractionError):
    """Raised when the uploaded file exceeds configured size limits."""


class PDFEncryptedError(PDFExtractionError):
    """Raised when the uploaded PDF is encrypted or password-protected."""


class PDFCorruptedError(PDFExtractionError):
    """Raised when the PDF structure or streams cannot be parsed."""


@dataclass(frozen=True)
class PageExtractionResult:
    """Extracted text metadata for a single PDF page."""

    page_number: int
    character_count: int
    text: str


@dataclass(frozen=True)
class PDFExtractionResult:
    """Complete result of PDF validation and text extraction."""

    filename: str
    file_size_bytes: int
    content_hash_sha256: str
    page_count: int
    character_count: int
    word_count: int
    extraction_status: Literal["success", "scanned_or_low_text"]
    is_scanned_or_low_text: bool
    warning: str | None
    extracted_text: str
    pages: list[PageExtractionResult]


def normalize_extracted_text(raw_text: str) -> str:
    """Normalize whitespace and control characters while preserving line breaks."""
    if not raw_text:
        return ""

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS_RE.sub("", text)
    lines = [_HORIZONTAL_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    normalized = "\n".join(lines)
    normalized = _MULTI_NEWLINE_RE.sub("\n\n", normalized)
    return normalized.strip()


def extract_text_from_pdf_bytes(
    content: bytes,
    *,
    filename: str,
    max_pages: int = 50,
    min_text_chars: int = 30,
) -> PDFExtractionResult:
    """Validate PDF bytes and extract normalized text page by page using PyPDF."""
    if not content:
        raise PDFValidationError("Uploaded PDF file is empty.")

    if not validate_pdf_magic_bytes(content):
        raise PDFValidationError("Invalid file content: missing valid %PDF- header.")

    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
    except (PdfReadError, PdfStreamError, ValueError, EOFError, OSError, KeyError, IndexError) as exc:
        raise PDFCorruptedError("Unable to parse PDF file; it may be corrupted or malformed.") from exc

    if reader.is_encrypted:
        raise PDFEncryptedError(
            "Encrypted or password-protected PDFs are not supported. Please upload an unlocked PDF."
        )

    try:
        page_count = len(reader.pages)
    except (PdfReadError, PdfStreamError, ValueError, KeyError, IndexError) as exc:
        raise PDFCorruptedError("Unable to read PDF page tree; the file appears corrupted.") from exc

    if page_count == 0:
        raise PDFCorruptedError("PDF file contains no pages.")

    if page_count > max_pages:
        raise PDFValidationError(f"PDF exceeds the maximum allowed limit of {max_pages} pages.")

    pages: list[PageExtractionResult] = []
    non_empty_page_texts: list[str] = []

    for index, page in enumerate(reader.pages, start=1):
        try:
            raw_page_text = page.extract_text() or ""
        except (PdfReadError, PdfStreamError, ValueError, KeyError, TypeError, IndexError) as exc:
            raise PDFCorruptedError(
                f"Unable to extract text from page {index}; the PDF stream may be corrupted."
            ) from exc

        cleaned_page_text = normalize_extracted_text(raw_page_text)
        pages.append(
            PageExtractionResult(
                page_number=index,
                character_count=len(cleaned_page_text),
                text=cleaned_page_text,
            )
        )
        if cleaned_page_text:
            non_empty_page_texts.append(cleaned_page_text)

    extracted_text = "\n\n".join(non_empty_page_texts)
    non_whitespace_count = len(re.sub(r"\s+", "", extracted_text))
    is_scanned_or_low_text = non_whitespace_count < min_text_chars

    extraction_status: Literal["success", "scanned_or_low_text"] = (
        "scanned_or_low_text" if is_scanned_or_low_text else "success"
    )
    warning = SCANNED_PDF_WARNING if is_scanned_or_low_text else None
    word_count = len(extracted_text.split()) if extracted_text else 0
    content_hash = hashlib.sha256(content).hexdigest()

    return PDFExtractionResult(
        filename=filename,
        file_size_bytes=len(content),
        content_hash_sha256=content_hash,
        page_count=page_count,
        character_count=len(extracted_text),
        word_count=word_count,
        extraction_status=extraction_status,
        is_scanned_or_low_text=is_scanned_or_low_text,
        warning=warning,
        extracted_text=extracted_text,
        pages=pages,
    )

