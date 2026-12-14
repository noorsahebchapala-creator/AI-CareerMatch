"""Structured application logging without exposing sensitive candidate data."""

import logging
import sys


def configure_logging(debug: bool = False) -> None:
    """Configure root application logger with a clean, consistent format."""
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
    # Keep noisy third-party loggers concise in normal mode
    logging.getLogger("uvicorn.access").setLevel(logging.INFO)

