"""Local JSON persistence for download history with mtime-aware caching."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import threading
from typing import Any
import uuid

from app_paths import HISTORY_FILE
from logger import get_logger

_log = get_logger("history")


def measure_file_size(file_path: str | Path | None) -> int | None:
    """Return file size in bytes if file_path exists, otherwise None."""
    if not isinstance(file_path, (str, Path)):
        return None
    raw = str(file_path).strip()
    if not raw:
        return None
    try:
        p = Path(raw)
        if p.exists() and p.is_file():
            return p.stat().st_size
    except (OSError, ValueError):
        pass
    return None


class HistoryManager:
    """Thread-safe manager for storing and reading download history in JSON."""

    def __init__(self, history_file: Path | str | None = None) -> None:
        if history_file is None:
            self.history_file = HISTORY_FILE
        elif isinstance(history_file, (Path, str)):
            self.history_file = Path(history_file)
        else:
            raise TypeError("history_file must be a Path, str, or None")
        self._lock = threading.Lock()
        self._cache: list[dict[str, Any]] | None = None
        self._cache_mtime_ns: int | None = None
        self._mutation_seq: int = 0

    def get_version_token(self) -> tuple[int | None, int | None, int]:
        """Return a lightweight change token (mtime_ns, size, mutation_seq) without parsing JSON."""
        try:
            st = self.history_file.stat()
            return (st.st_mtime_ns, st.st_size, self._mutation_seq)
        except OSError:
            return (None, None, self._mutation_seq)

    def load_history(self) -> list[dict[str, Any]]:
        """Return all history entries, newest first (using mtime-validated cache)."""
        with self._lock:
            return list(self._read_unlocked())

    def add_entry(
        self,
        *,
        title: str,
        channel: str,
        url: str,
        duration: str,
        format_type: str,
        quality: str,
        file_path: str,
        save_dir: str,
        file_size: int | None = None,
    ) -> dict[str, Any]:
        """Insert a new download entry at the top of the history file."""
        if file_size is not None:
            if isinstance(file_size, bool) or not isinstance(file_size, int) or file_size < 0:
                raise ValueError("file_size must be a non-negative integer or None")
            resolved_size: int | None = file_size
        else:
            resolved_size = measure_file_size(file_path)

        entry: dict[str, Any] = {
            "id": str(uuid.uuid4()),
            "title": str(title) if title is not None else "",
            "channel": str(channel) if channel is not None else "",
            "url": str(url) if url is not None else "",
            "duration": str(duration) if duration is not None else "",
            "format_type": str(format_type) if format_type is not None else "",
            "quality": str(quality) if quality is not None else "",
            "file_path": str(file_path) if file_path is not None else "",
            "save_dir": str(save_dir) if save_dir is not None else "",
            "file_size": resolved_size,
            "downloaded_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        with self._lock:
            entries = list(self._read_unlocked())
            entries.insert(0, entry)
            self._write_unlocked(entries)
        return dict(entry)

    def delete_entry(self, entry_id: str) -> None:
        """Delete a single history entry by its ID."""
        if not isinstance(entry_id, str) or not entry_id:
            return
        with self._lock:
            entries = [e for e in self._read_unlocked() if e.get("id") != entry_id]
            self._write_unlocked(entries)

    def clear_history(self) -> None:
        """Remove all saved history entries."""
        with self._lock:
            self._write_unlocked([])

    def _current_mtime_ns(self) -> int | None:
        try:
            return self.history_file.stat().st_mtime_ns
        except OSError:
            return None

    def _read_unlocked(self) -> list[dict[str, Any]]:
        mtime_ns = self._current_mtime_ns()
        if mtime_ns is None:
            self._cache = []
            self._cache_mtime_ns = None
            return []

        if self._cache is not None and self._cache_mtime_ns == mtime_ns:
            return self._cache

        try:
            data = json.loads(self.history_file.read_text(encoding="utf-8"))
            parsed = [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            _log.warning("Failed to parse history file %s: %s", self.history_file, exc)
            parsed = []

        self._cache = parsed
        self._cache_mtime_ns = mtime_ns
        return parsed

    def _write_unlocked(self, entries: list[dict[str, Any]]) -> None:
        self.history_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.history_file.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(entries, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.history_file)
        self._mutation_seq += 1
        self._cache = list(entries)
        self._cache_mtime_ns = self._current_mtime_ns()
