"""Local JSON persistence for download history."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import threading
import uuid
from typing import Any


class HistoryManager:
    """Thread-safe manager for storing and reading download history in JSON."""

    def __init__(self, history_file: Path | str | None = None) -> None:
        if history_file is None:
            history_file = Path(__file__).resolve().parent / "download_history.json"
        self.history_file = Path(history_file)
        self._lock = threading.Lock()

    def load_history(self) -> list[dict[str, Any]]:
        """Return all history entries, newest first."""
        with self._lock:
            if not self.history_file.exists():
                return []
            try:
                raw = self.history_file.read_text(encoding="utf-8")
                data = json.loads(raw)
                if isinstance(data, list):
                    return data
                return []
            except (OSError, json.JSONDecodeError):
                return []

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
    ) -> dict[str, Any]:
        """Insert a new download entry at the top of the history file."""
        entry: dict[str, Any] = {
            "id": str(uuid.uuid4()),
            "title": title,
            "channel": channel,
            "url": url,
            "duration": duration,
            "format_type": format_type,
            "quality": quality,
            "file_path": file_path,
            "save_dir": save_dir,
            "downloaded_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        with self._lock:
            entries = self._read_unlocked()
            entries.insert(0, entry)
            self._write_unlocked(entries)
        return entry

    def delete_entry(self, entry_id: str) -> None:
        """Delete a single history entry by its ID."""
        with self._lock:
            entries = [e for e in self._read_unlocked() if e.get("id") != entry_id]
            self._write_unlocked(entries)

    def clear_history(self) -> None:
        """Remove all saved history entries."""
        with self._lock:
            self._write_unlocked([])

    def _read_unlocked(self) -> list[dict[str, Any]]:
        if not self.history_file.exists():
            return []
        try:
            data = json.loads(self.history_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _write_unlocked(self, entries: list[dict[str, Any]]) -> None:
        self.history_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.history_file.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(entries, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.history_file)
