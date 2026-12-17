"""Modular GUI views for DevioFetch."""

from __future__ import annotations

from views.downloader_view import DownloaderView
from views.history_view import HistoryView
from views.queue_view import QueueItem, QueueView
from views.settings_view import SettingsView

__all__ = [
    "DownloaderView",
    "HistoryView",
    "QueueItem",
    "QueueView",
    "SettingsView",
]
