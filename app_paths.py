"""Cross-environment path helpers supporting both source Python and PyInstaller .exe builds."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys

APP_NAME = "DevioFetch"


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller frozen executable."""
    return bool(getattr(sys, "frozen", False))


def get_resource_dir() -> Path:
    """Return directory holding read-only bundled assets (icons, etc.)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _is_dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".deviofetch_probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def get_data_dir() -> Path:
    """Return writable directory for settings, download history, and log files."""
    if is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        if _is_dir_writable(exe_dir):
            return exe_dir
        appdata = os.environ.get("APPDATA")
        fallback = (Path(appdata) / APP_NAME) if appdata else (Path.home() / f".{APP_NAME.lower()}")
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback
    return Path(__file__).resolve().parent


def get_resource_path(filename: str) -> Path:
    """Resolve a bundled read-only asset path."""
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("filename must be a non-empty string")
    return get_resource_dir() / filename


def get_data_path(filename: str) -> Path:
    """Resolve a writable user-data file path."""
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("filename must be a non-empty string")
    return get_data_dir() / filename


def find_ffmpeg_executable() -> str | None:
    """Locate ffmpeg in local bundled bin/ folders first, then on system PATH."""
    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    candidates = [
        get_data_dir() / "bin" / exe_name,
        get_resource_dir() / "bin" / exe_name,
    ]
    if is_frozen():
        candidates.insert(0, Path(sys.executable).resolve().parent / "bin" / exe_name)
    for cand in candidates:
        try:
            if cand.is_file():
                return str(cand)
        except OSError:
            continue
    return shutil.which("ffmpeg")


APP_ICON_ICO = get_resource_path("app_icon.ico")
APP_ICON_PNG = get_resource_path("app_icon.png")
SETTINGS_FILE = get_data_path("settings.json")
HISTORY_FILE = get_data_path("download_history.json")
LOG_FILE = get_data_path("deviofetch.log")
