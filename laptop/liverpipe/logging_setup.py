"""Idempotent logging helpers for per-case and application logs."""

from __future__ import annotations

import logging
from pathlib import Path

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_case_logging(
    case_id: str,
    log_dir: Path,
    log_filename: str = "pipeline.log",
    level: int = logging.INFO,
) -> logging.Logger:
    """Configure and return an idempotent per-case logger writing to file and stderr.

    Repeated calls with the same ``case_id`` and log file do not attach
    duplicate handlers.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = (log_dir / log_filename).resolve()

    logger = logging.getLogger(f"liverpipe.{case_id}")
    logger.setLevel(level)
    logger.propagate = False

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

    has_file = any(
        isinstance(h, logging.FileHandler) and Path(h.baseFilename).resolve() == log_path
        for h in logger.handlers
    )
    if not has_file:
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    has_stream = any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
        for h in logger.handlers
    )
    if not has_stream:
        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(level)
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

    return logger
