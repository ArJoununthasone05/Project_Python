"""Lightweight shared UI data models (stdlib-only for fast startup imports)."""

from __future__ import annotations

from dataclasses import dataclass, field
import tkinter as tk


@dataclass
class QueueItem:
    """Represents a single queued video in the Queue / Playlist view."""

    item_id: str
    url: str
    title: str
    channel: str
    duration_str: str
    selected: bool = True
    status: str = "Pending"  # Pending, Downloading, Done, Failed, Cancelled
    status_detail: str = ""
    saved_path: str = ""
    check_var: tk.BooleanVar | None = field(default=None, repr=False)
