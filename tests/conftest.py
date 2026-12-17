"""Shared pytest fixtures for DevioFetch test isolation."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

import downloader as dl
import logger as app_logger
import ui_icons


@pytest.fixture(autouse=True)
def _isolate_global_state() -> Iterator[None]:
    """Reset shared caches and logging handlers before and after every test."""
    app_logger.close_logging()
    dl._ffmpeg_checked = False
    dl._ffmpeg_path_cache = None
    ui_icons.clear_icon_cache()
    yield
    app_logger.close_logging()
    dl._ffmpeg_checked = False
    dl._ffmpeg_path_cache = None
    ui_icons.clear_icon_cache()
