"""Centralized Ocean Studio color tokens, reusable tooltip widget, and OS helpers."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tkinter as tk
from typing import Any

import customtkinter as ctk

# ------------------------------------------------------------------
# Ocean Studio Color System — (Light Mode, Dark Mode)
# ------------------------------------------------------------------

FONT_FAMILY = "Segoe UI"

COLOR_BG = ("#F3F7FB", "#0B1120")
COLOR_SIDEBAR = ("#FFFFFF", "#0F172A")
COLOR_CARD = ("#FFFFFF", "#151F32")
COLOR_SURFACE = ("#F0F5FA", "#0D1526")
COLOR_SURFACE_ELEVATED = ("#E2ECF5", "#1E2D45")
COLOR_BORDER = ("#D6E2EE", "#24344D")
COLOR_BORDER_SUBTLE = ("#E6EFF7", "#1B2940")

COLOR_TEXT_PRIMARY = ("#0F172A", "#F8FAFC")
COLOR_TEXT_SECONDARY = ("#475569", "#94A3B8")
COLOR_TEXT_MUTED = ("#64748B", "#64748B")

# Primary Ocean Blue (Navigation, Fetch, Progress, Highlights)
COLOR_ACCENT = "#0284C7"
COLOR_ACCENT_HOVER = "#0369A1"
COLOR_ACCENT_BRIGHT = ("#0284C7", "#38BDF8")
COLOR_ACCENT_SOFT = ("#E0F2FE", "#0F2942")
COLOR_SEG_SELECTED = ("#BAE6FD", "#0284C7")
COLOR_SEG_SELECTED_HOVER = ("#7DD3FC", "#0369A1")

# Secondary Teal-Emerald CTA (Primary Download Actions & Success)
COLOR_CTA = "#0D9488"
COLOR_CTA_HOVER = "#0F766E"
COLOR_TEAL_SOFT = ("#CCFBF1", "#0D2F30")
COLOR_TEAL_TEXT = ("#0F766E", "#2DD4BF")

COLOR_NAV_HOVER = ("#EDF4FB", "#162236")
COLOR_BTN_SECONDARY = ("#EEF4FA", "#1B283D")
COLOR_BTN_SECONDARY_HOVER = ("#DFECF7", "#243550")

# Red reserved exclusively for destructive / stop actions
COLOR_DANGER = ("#DC2626", "#E11D48")
COLOR_DANGER_HOVER = ("#B91C1C", "#BE123C")

COLOR_SUCCESS = ("#0F766E", "#2DD4BF")
COLOR_SUCCESS_BG = ("#CCFBF1", "#0D2F30")
COLOR_WARNING = ("#B45309", "#FBBF24")
COLOR_WARNING_BG = ("#FEF3C7", "#2B2212")
COLOR_INFO = ("#0369A1", "#38BDF8")
COLOR_INFO_BG = ("#E0F2FE", "#0F2942")
COLOR_ERROR = ("#DC2626", "#FB7185")
COLOR_ERROR_BG = ("#FEE2E2", "#33141E")

CARD_RADIUS = 14
CONTROL_RADIUS = 9
THUMBNAIL_SIZE = (240, 135)
THUMBNAIL_RADIUS = 10

_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)")


def sanitize_geometry(
    raw_geometry: str | None,
    *,
    max_width: int = 2560,
    max_height: int = 1440,
) -> str:
    """Clamp saved logical window geometry to safe bounds fitting the current display."""
    upper_w = max(960, min(2560, max_width))
    upper_h = max(700, min(1440, max_height))
    default_w = min(1080, upper_w)
    default_h = min(760, upper_h)
    if not isinstance(raw_geometry, str) or not raw_geometry.strip():
        return f"{default_w}x{default_h}"
    match = _GEOMETRY_RE.match(raw_geometry.strip())
    if not match:
        return f"{default_w}x{default_h}"
    w = max(960, min(upper_w, int(match.group(1))))
    h = max(700, min(upper_h, int(match.group(2))))
    return f"{w}x{h}"


def _safe_path(raw: str | Path | None) -> Path | None:
    if not isinstance(raw, (str, Path)):
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return Path(text)
    except ValueError:
        return None


def _path_exists(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        return path.exists()
    except (OSError, ValueError):
        return False


def open_media_file(file_path: str | Path | None) -> bool:
    """Open a media file in the OS default player. Returns False if missing."""
    target = _safe_path(file_path)
    if target is None:
        return False
    try:
        if not target.exists() or not target.is_file():
            return False
    except (OSError, ValueError):
        return False
    if sys.platform == "win32":
        os.startfile(str(target))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return True


def open_in_file_manager(file_path: str | Path | None, save_dir: str | Path | None) -> bool:
    """Reveal file in OS file manager (highlighting it on Windows), or open save_dir."""
    target_file = _safe_path(file_path)
    target_dir = _safe_path(save_dir)

    if sys.platform == "win32":
        if target_file is not None and _path_exists(target_file):
            subprocess.Popen(["explorer", "/select,", str(target_file)])
            return True
        if target_dir is not None and _path_exists(target_dir):
            os.startfile(str(target_dir))
            return True
        return False

    resolved: Path | None = None
    if target_dir is not None and _path_exists(target_dir):
        resolved = target_dir
    elif target_file is not None and _path_exists(target_file.parent):
        resolved = target_file.parent
    if resolved is None:
        return False
    cmd = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([cmd, str(resolved)])
    return True


class ToolTip:
    """Lightweight floating hover tooltip for icon buttons."""

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self._widget = widget
        self._text = text
        self._tip_win: tk.Toplevel | None = None
        self._after_id: str | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    def _schedule(self, _event: tk.Event[Any]) -> None:
        self._cancel()
        self._after_id = self._widget.after(420, self._show)

    def _cancel(self) -> None:
        if self._after_id is not None:
            try:
                self._widget.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _show(self) -> None:
        self._after_id = None
        if self._tip_win is not None:
            return
        try:
            if not self._widget.winfo_exists():
                return
            x = self._widget.winfo_rootx() + self._widget.winfo_width() // 2
            y = self._widget.winfo_rooty() + self._widget.winfo_height() + 6
        except tk.TclError:
            return

        is_dark = ctk.get_appearance_mode().lower() == "dark"
        bg = "#1E2D45" if is_dark else "#0F172A"

        win = tk.Toplevel(self._widget)
        win.wm_overrideredirect(True)
        win.wm_attributes("-topmost", True)
        lbl = tk.Label(
            win,
            text=self._text,
            bg=bg,
            fg="#F8FAFC",
            font=(FONT_FAMILY, 9, "bold"),
            padx=9,
            pady=4,
            relief="flat",
        )
        lbl.pack()
        win.update_idletasks()
        tip_w = win.winfo_reqwidth()
        win.wm_geometry(f"+{max(4, x - tip_w // 2)}+{y}")
        self._tip_win = win

    def _hide(self, _event: tk.Event[Any] | None = None) -> None:
        self._cancel()
        if self._tip_win is not None:
            try:
                self._tip_win.destroy()
            except tk.TclError:
                pass
            self._tip_win = None
