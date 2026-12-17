"""Local JSON persistence for user preferences and application settings."""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading
from typing import Any

from app_paths import SETTINGS_FILE
from logger import get_logger

_log = get_logger("settings")

DEFAULT_SETTINGS: dict[str, Any] = {
    "appearance_mode": "Dark",
    "save_dir": "",
    "format_type": "MP4 Video",
    "quality": "Best Available",
    "audio_bitrate": "192 kbps",
    "cookies_browser": "None (Default)",
    "window_geometry": "1080x760",
}


def resolve_save_dir(candidate: str | Path | None) -> str:
    """Return candidate if it is an existing directory, otherwise ~/Downloads or ~."""
    if isinstance(candidate, (str, Path)):
        raw = str(candidate).strip()
        if raw:
            try:
                cand_path = Path(raw)
                if cand_path.exists() and cand_path.is_dir():
                    return str(cand_path)
            except (OSError, ValueError):
                pass
    default_downloads = Path.home() / "Downloads"
    try:
        if default_downloads.exists() and default_downloads.is_dir():
            return str(default_downloads)
    except OSError:
        pass
    return str(Path.home())


def _is_valid_setting_value(key: str, value: Any) -> bool:
    default_val = DEFAULT_SETTINGS.get(key)
    if default_val is None:
        return False
    if isinstance(default_val, int) and isinstance(value, bool):
        return False
    return isinstance(value, type(default_val))


class SettingsManager:
    """Thread-safe manager for reading and saving user settings in JSON."""

    def __init__(self, settings_file: Path | str | None = None) -> None:
        if settings_file is None:
            self.settings_file = SETTINGS_FILE
        elif isinstance(settings_file, (Path, str)):
            self.settings_file = Path(settings_file)
        else:
            raise TypeError("settings_file must be a Path, str, or None")
        self._lock = threading.Lock()
        self._cache: dict[str, Any] | None = None

    def load(self) -> dict[str, Any]:
        """Load persisted settings merged with defaults."""
        with self._lock:
            merged = self._read_unlocked()
            merged["save_dir"] = resolve_save_dir(merged.get("save_dir"))
            if merged["appearance_mode"] not in {"Dark", "Light"}:
                merged["appearance_mode"] = "Dark"
            self._cache = dict(merged)
            return dict(merged)

    def save(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Merge updates into settings and persist atomically."""
        if not isinstance(updates, dict):
            raise TypeError("updates must be a dictionary")
        with self._lock:
            if self._cache is None:
                current = self._read_unlocked()
            else:
                current = dict(self._cache)
            for key, value in updates.items():
                if key in DEFAULT_SETTINGS and _is_valid_setting_value(key, value):
                    if key == "appearance_mode" and value not in {"Dark", "Light"}:
                        continue
                    current[key] = value
            self._cache = dict(current)
            self._write_unlocked(current)
            return dict(current)

    def _read_unlocked(self) -> dict[str, Any]:
        merged = dict(DEFAULT_SETTINGS)
        if self.settings_file.exists():
            try:
                data = json.loads(self.settings_file.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    for key in DEFAULT_SETTINGS:
                        if key in data and _is_valid_setting_value(key, data[key]):
                            merged[key] = data[key]
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                _log.warning("Failed to parse settings file %s: %s", self.settings_file, exc)
        return merged

    def _write_unlocked(self, data: dict[str, Any]) -> None:
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.settings_file.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.settings_file)
