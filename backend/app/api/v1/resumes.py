
"""Resume upload and PDF text extraction endpoints."""

import logging
import uuid

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)

from app.api.deps import get_app_settings
from app.core.config import Settings
from app.core.security import (
    has_allowed_extension,
    sanitize_filename,
)
from app.schemas.resume import (
    ResumePageText,
    ResumeUploadResponse,
)
from app.services.pdf_extractor import (
    PDFCorruptedError,
    PDFEncryptedError,
    PDFTooLargeError,
    PDFValidationError,
    extract_text_from_pdf_bytes,
)
from app.services.resume_parser import parse_resume_text


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/resumes", tags=["Resumes"])

_UPLOAD_CHUNK_SIZE = 64 * 1024


async def _read_upload_with_limit(
    upload: UploadFile,
    max_bytes: int,
) -> bytes:
    """Read uploaded file incrementally and enforce size limit."""

    chunks: list[bytes] = []
    total_size = 0

    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_SIZE)

        if not chunk:
            break

        total_size += len(chunk)

        if total_size > max_bytes:
            raise PDFTooLargeError(
                "Uploaded file exceeds the maximum allowed size of "
                f"{max_bytes // (1024 * 1024)} MB."
            )

        chunks.append(chunk)

    return b"".join(chunks)


@router.post(
    "/upload",
    response_model=ResumeUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload a PDF resume and extract candidate information",
)
async def upload_resume_pdf(
    file: UploadFile = File(..., description="PDF resume file"),
    settings: Settings = Depends(get_app_settings),
) -> ResumeUploadResponse:
    """
    Validate PDF, extract its text, and parse candidate information.
    """

    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename is required.",
        )

    safe_filename = sanitize_filename(file.filename)

    if not has_allowed_extension(
        safe_filename,
        settings.allowed_resume_extensions,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pdf files are supported.",
        )

    if file.content_type:
        normalized_content_type = (
            file.content_type.split(";")[0].strip().lower()
        )

        if (
            normalized_content_type
            not in settings.allowed_resume_content_types
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Unsupported content type '{normalized_content_type}'. "
                    "Please upload a PDF file."
                ),
            )

    try:
        content = await _read_upload_with_limit(
            file,
            settings.max_resume_size_bytes,
        )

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

    # Generate a unique ID for this resume.
    resume_id = str(uuid.uuid4())

    # Parse candidate details from extracted PDF text.
    try:
        parsed_resume = parse_resume_text(
            extraction.extracted_text
        )

    except Exception:
        logger.exception(
            "Resume parsing failed for resume_id=%s",
            resume_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Resume text was extracted, but candidate parsing failed.",
        )

    # Log parsing status without exposing personal information.
    logger.info(
        "Parser diagnostic: name_found=%s email_found=%s "
        "phone_found=%s skills_count=%d",
        bool(parsed_resume.get("name")),
        bool(parsed_resume.get("email")),
        bool(parsed_resume.get("phone")),
        len(parsed_resume.get("skills", [])),
    )

    logger.info(
        "Processed PDF upload resume_id=%s filename=%s "
        "size_bytes=%d pages=%d status=%s",
        resume_id,
        extraction.filename,
        extraction.file_size_bytes,
        extraction.page_count,
        extraction.extraction_status,
    )

    # Return PDF extraction data and parsed candidate information.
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
        name=parsed_resume.get("name"),
        email=parsed_resume.get("email"),
        phone=parsed_resume.get("phone"),
        skills=parsed_resume.get("skills", []),
        education=parsed_resume.get("education"),
        projects=parsed_resume.get("projects"),
        experience=parsed_resume.get("experience"),
    )
