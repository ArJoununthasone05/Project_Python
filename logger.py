"""Centralized rotating file logger for DevioFetch."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import threading

from app_paths import LOG_FILE

_ROOT_LOGGER_NAME = "deviofetch"
_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_setup_lock = threading.Lock()


def _has_real_handler(root: logging.Logger) -> bool:
    return any(isinstance(h, RotatingFileHandler) for h in root.handlers)


def setup_logging(log_file: Path | str | None = None, level: int = logging.INFO) -> logging.Logger:
    """Configure the shared rotating file logger once (1 MB max, 3 backups)."""
    if log_file is None:
        target = LOG_FILE
    elif isinstance(log_file, Path):
        target = log_file
    elif isinstance(log_file, str):
        target = Path(log_file.strip()) if log_file.strip() else LOG_FILE
    else:
        raise TypeError("log_file must be a Path, str, or None")

    if isinstance(level, bool) or not isinstance(level, int):
        raise TypeError("level must be an integer logging level")

    root = logging.getLogger(_ROOT_LOGGER_NAME)
    root.setLevel(level)
    root.propagate = False

    with _setup_lock:
        if _has_real_handler(root):
            return root
        # Replace any placeholder NullHandler with a RotatingFileHandler
        for h in list(root.handlers):
            if isinstance(h, logging.NullHandler):
                root.removeHandler(h)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                target,
                maxBytes=1_000_000,
                backupCount=3,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
            root.addHandler(handler)
        except (OSError, ValueError):
            root.addHandler(logging.NullHandler())

    return root


def get_logger(module_name: str) -> logging.Logger:
    """Return a child logger without triggering file I/O at import time."""
    if not isinstance(module_name, str):
        raise TypeError("module_name must be a string")
    root = logging.getLogger(_ROOT_LOGGER_NAME)
    root.propagate = False
    with _setup_lock:
        if not root.handlers:
            root.addHandler(logging.NullHandler())
    cleaned = module_name.strip()
    if not cleaned:
        return root
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{cleaned}")


def close_logging() -> None:
    """Flush and close all active DevioFetch file log handlers cleanly."""
    root = logging.getLogger(_ROOT_LOGGER_NAME)
    with _setup_lock:
        for handler in list(root.handlers):
            try:
                handler.flush()
                handler.close()
            except (OSError, ValueError):
                pass
            root.removeHandler(handler)
        root.addHandler(logging.NullHandler())
