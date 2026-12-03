"""Logging with strict content limits (spec 3.4): only timestamp, sha256,
rule name, row counts, status, and short error codes may ever be logged.
Never a cell value, never a patient name. Filenames are logged only if
log_filenames is explicitly enabled (default: off), since a filename may
itself carry identifying information (e.g. a patient's name in the name).
Rotates by size so logs can't grow without bound.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
from pathlib import Path

LOGGER_NAME = "csvdyn"


def default_log_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return base / "csvdyn" / "logs" / "csvdyn.log"


def configure_logging(log_path: Path | None = None) -> logging.Logger:
    log_path = log_path or default_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    handler = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def log_event(
    event: str,
    *,
    source_sha256: str | None = None,
    rule_name: str | None = None,
    rows_in: int | None = None,
    rows_out: int | None = None,
    rows_rejected: int | None = None,
    status: str | None = None,
    error_code: str | None = None,
    filename: str | None = None,
    log_filenames: bool = False,
) -> None:
    """Writes one structured, value-free log line. `filename` is included
    only when log_filenames=True (an explicit, off-by-default opt-in)."""
    parts = [f"event={event}"]
    if source_sha256:
        parts.append(f"sha256={source_sha256[:16]}")
    if rule_name:
        parts.append(f"rule={rule_name}")
    if rows_in is not None:
        parts.append(f"rows_in={rows_in}")
    if rows_out is not None:
        parts.append(f"rows_out={rows_out}")
    if rows_rejected is not None:
        parts.append(f"rows_rejected={rows_rejected}")
    if status:
        parts.append(f"status={status}")
    if error_code:
        parts.append(f"error_code={error_code}")
    if log_filenames and filename:
        parts.append(f"filename={filename}")
    get_logger().info(" ".join(parts))
