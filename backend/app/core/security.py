"""Security helpers for upload sanitization and binary file validation."""

import re
from pathlib import PurePosixPath, PureWindowsPath

_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
_DISALLOWED_MAGIC_PREFIXES = (
    b"MZ",        # Windows PE executable / DLL
    b"\x7fELF",   # Linux ELF binary
    b"PK\x03\x04",  # ZIP / DOCX / JAR archive
    b"<html",
    b"<!doctype",
    b"<?xml",
    b"<script",
)


def sanitize_filename(filename: str | None, default_name: str = "resume.pdf") -> str:
    """Return a safe basename stripped of directory traversal and control characters."""
    if not filename:
        return default_name

    # Handle both Windows and POSIX separators regardless of client OS.
    basename = PureWindowsPath(filename).name
    basename = PurePosixPath(basename).name
    cleaned = _UNSAFE_FILENAME_CHARS.sub("_", basename).strip("._ ")
    if not cleaned:
        return default_name
    return cleaned[:128]


def has_allowed_extension(filename: str, allowed_extensions: list[str]) -> bool:
    """Check whether filename ends with one of the allowed lowercase extensions."""
    lowered = filename.lower()
    return any(lowered.endswith(ext.lower()) for ext in allowed_extensions)


def validate_pdf_magic_bytes(content: bytes) -> bool:
    """Verify the payload looks like a genuine PDF rather than a disguised file."""
    if not content:
        return False

    head_lower = content[:64].lstrip().lower()
    if any(head_lower.startswith(prefix.lower()) for prefix in _DISALLOWED_MAGIC_PREFIXES):
        return False

    # Per PDF spec, %PDF- header must appear within the first 1024 bytes.
    return b"%PDF-" in content[:1024]

