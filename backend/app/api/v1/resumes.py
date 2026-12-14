"""Resume upload and PDF text extraction endpoints."""

import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.api.deps import get_app_settings
from app.core.config import Settings
from app.core.security import has_allowed_extension, sanitize_filename
from app.schemas.resume import ResumePageText, ResumeUploadResponse
from app.services.pdf_extractor import (
    PDFCorruptedError,
    PDFEncryptedError,
    PDFTooLargeError,
    PDFValidationError,
    extract_text_from_pdf_bytes,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/resumes", tags=["Resumes"])

_UPLOAD_CHUNK_SIZE = 64 * 1024  # 64 KB incremental read to cap memory usage early


async def _read_upload_with_limit(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an uploaded file incrementally and abort if it exceeds max_bytes."""
    chunks: list[bytes] = []
    total_size = 0

    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_bytes:
            raise PDFTooLargeError(
                f"Uploaded file exceeds the maximum allowed size of {max_bytes // (1024 * 1024)} MB."
            )
        chunks.append(chunk)

    return b"".join(chunks)


@router.post(
    "/upload",
    response_model=ResumeUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload a PDF resume and extract text for review",
)
async def upload_resume_pdf(
    file: UploadFile = File(..., description="PDF resume file to validate and extract"),
    settings: Settings = Depends(get_app_settings),
) -> ResumeUploadResponse:
    """Validate an uploaded PDF resume and return extracted text and metadata."""
    safe_filename = sanitize_filename(file.filename)

    if not file.filename or not has_allowed_extension(
        safe_filename, settings.allowed_resume_extensions
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pdf files are supported.",
        )

    if file.content_type:
        normalized_content_type = file.content_type.split(";")[0].strip().lower()
        if normalized_content_type not in settings.allowed_resume_content_types:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported content type '{normalized_content_type}'. Please upload a PDF file.",
            )

    try:
        content = await _read_upload_with_limit(file, settings.max_resume_size_bytes)
        extraction = extract_text_from_pdf_bytes(
            content,
            filename=safe_filename,
            max_pages=settings.max_pdf_pages,
            min_text_chars=settings.min_extracted_chars_for_text_pdf,
        )
    except PDFTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except PDFValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except (PDFEncryptedError, PDFCorruptedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    finally:
        await file.close()

    resume_id = str(uuid.uuid4())

    # Log non-PII operational metadata only; never log extracted candidate text.
    logger.info(
        "Processed PDF upload resume_id=%s filename=%s size_bytes=%d pages=%d status=%s",
        resume_id,
        extraction.filename,
        extraction.file_size_bytes,
        extraction.page_count,
        extraction.extraction_status,
    )

    return ResumeUploadResponse(
        resume_id=resume_id,
        filename=extraction.filename,
        file_size_bytes=extraction.file_size_bytes,
        content_hash_sha256=extraction.content_hash_sha256,
        page_count=extraction.page_count,
        character_count=extraction.character_count,
        word_count=extraction.word_count,
        extraction_status=extraction.extraction_status,
        is_scanned_or_low_text=extraction.is_scanned_or_low_text,
        warning=extraction.warning,
        extracted_text=extraction.extracted_text,
        pages=[
            ResumePageText(
                page_number=page.page_number,
                character_count=page.character_count,
                text=page.text,
            )
            for page in extraction.pages
        ],
    )

