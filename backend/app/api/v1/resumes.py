
"""Resume upload, extraction, storage, and user history endpoints."""

import logging
import math
import uuid
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
)

from app.api.deps import get_app_settings, get_current_user
from app.core.config import Settings
from app.core.security import has_allowed_extension, sanitize_filename
from app.db.resumes import (
    save_resume,
    get_resume_history,
    get_resume_by_id,
    delete_resume,
)
from app.schemas.resume import (
    ResumePageText,
    ResumeUploadResponse,
    ResumeHistoryItem,
    ResumeHistoryResponse,
    ResumeDetailResponse,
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
    summary="Upload, extract, and save a PDF resume",
)
async def upload_resume_pdf(
    file: UploadFile = File(..., description="PDF resume file"),
    settings: Settings = Depends(get_app_settings),
    current_user: dict = Depends(get_current_user),
) -> ResumeUploadResponse:
    """Validate PDF, extract text, parse details, and save for its owner."""

    if not file.filename:
        raise HTTPException(400, "Filename is required.")

    safe_filename = sanitize_filename(file.filename)

    if not has_allowed_extension(
        safe_filename, settings.allowed_resume_extensions
    ):
        raise HTTPException(400, "Only .pdf files are supported.")

    if file.content_type:
        normalized_content_type = (
            file.content_type.split(";")[0].strip().lower()
        )
        if normalized_content_type not in settings.allowed_resume_content_types:
            raise HTTPException(
                400,
                f"Unsupported content type '{normalized_content_type}'. "
                "Please upload a PDF file.",
            )

    try:
        content = await _read_upload_with_limit(
            file, settings.max_resume_size_bytes
        )
        extraction = extract_text_from_pdf_bytes(
            content,
            filename=safe_filename,
            max_pages=settings.max_pdf_pages,
            min_text_chars=settings.min_extracted_chars_for_text_pdf,
        )
    except PDFTooLargeError as exc:
        raise HTTPException(413, str(exc)) from exc
    except PDFValidationError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (PDFEncryptedError, PDFCorruptedError) as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        await file.close()

    resume_id = str(uuid.uuid4())

    try:
        parsed_resume = parse_resume_text(extraction.extracted_text)
    except Exception as exc:
        logger.exception("Resume parsing failed for resume_id=%s", resume_id)
        raise HTTPException(
            500,
            "Resume text was extracted, but candidate parsing failed.",
        ) from exc

    response = ResumeUploadResponse(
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

    resume_data = response.model_dump()
    resume_data["parsed_resume"] = {
        "name": response.name,
        "email": response.email,
        "phone": response.phone,
        "skills": response.skills,
        "education": response.education,
        "projects": response.projects,
        "experience": response.experience,
    }

    save_resume(current_user["id"], resume_data)

    logger.info(
        "Saved resume record resume_id=%s user_id=%s",
        resume_id,
        current_user["id"],
    )
    return response


@router.get(
    "/history",
    response_model=ResumeHistoryResponse,
    summary="Get the authenticated user's resume history",
)
def resume_history(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=100),
    extraction_status: Literal[
        "success",
        "scanned_or_low_text",
    ] | None = Query(default=None),
    sort_order: Literal["newest", "oldest"] = Query(default="newest"),
    current_user: dict = Depends(get_current_user),
) -> ResumeHistoryResponse:
    """Return filtered, sorted, paginated resume history."""

    result = get_resume_history(
        user_id=current_user["id"],
        limit=limit,
        offset=(page - 1) * limit,
        search=search,
        extraction_status=extraction_status,
        sort_order=sort_order,
    )

    total = result["total_records"]

    return ResumeHistoryResponse(
        total_records=total,
        total_pages=math.ceil(total / limit) if total else 0,
        current_page=page,
        limit=limit,
        items=[
            ResumeHistoryItem(**item)
            for item in result["items"]
        ],
    )


@router.get(
    "/{resume_id}",
    response_model=ResumeDetailResponse,
    summary="Get one of the authenticated user's resumes",
)
def resume_details(
    resume_id: str,
    current_user: dict = Depends(get_current_user),
) -> ResumeDetailResponse:

    resume = get_resume_by_id(current_user["id"], resume_id)

    if resume is None:
        raise HTTPException(404, "Resume not found.")

    return ResumeDetailResponse(**resume)


@router.delete(
    "/{resume_id}",
    summary="Delete one of the authenticated user's resumes",
)
def remove_resume(
    resume_id: str,
    current_user: dict = Depends(get_current_user),
) -> dict:

    deleted = delete_resume(current_user["id"], resume_id)

    if not deleted:
        raise HTTPException(404, "Resume not found.")

    return {
        "message": "Resume deleted successfully.",
        "resume_id": resume_id,
    }
