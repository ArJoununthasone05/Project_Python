"""Comprehensive pytest suite for SettingsManager, HistoryManager, app_paths, and logger."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import threading
from typing import Any
from unittest.mock import patch

import pytest

import app_paths
from history_manager import HistoryManager, measure_file_size
import logger as app_logger
from settings_manager import SettingsManager, resolve_save_dir

# ------------------------------------------------------------------
# SettingsManager & resolve_save_dir
# ------------------------------------------------------------------


class TestSettingsManager:
    def test_defaults_save_and_reload(self, tmp_path: Path) -> None:
        sf = tmp_path / "settings.json"
        mgr = SettingsManager(sf)

        defaults = mgr.load()
        assert defaults["appearance_mode"] == "Dark"
        assert defaults["format_type"] == "MP4 Video"
        assert defaults["cookies_browser"] == "None (Default)"
        assert Path(defaults["save_dir"]).is_dir()

        mgr.save(
            {
                "appearance_mode": "Light",
                "audio_bitrate": "320 kbps",
                "cookies_browser": "Firefox",
                "save_dir": str(tmp_path),
                "unknown_extra_key": "ignored",
                "format_type": 12345,  # wrong type -> ignored
            }
        )
        reloaded = SettingsManager(sf).load()
        assert reloaded["appearance_mode"] == "Light"
        assert reloaded["audio_bitrate"] == "320 kbps"
        assert reloaded["cookies_browser"] == "Firefox"
        assert reloaded["save_dir"] == str(tmp_path)
        assert reloaded["format_type"] == "MP4 Video"
        assert "unknown_extra_key" not in reloaded

    @pytest.mark.parametrize(
        "corrupt_payload",
        [
            b"{broken json",
            b"null",
            b"[1, 2, 3]",
            b'{"appearance_mode": "Neon", "format_type": 999, "quality": null}',
            b"\xff\xfe\x00invalid-utf8-bytes",
        ],
    )
    def test_corrupt_or_invalid_settings_file_recovers_safely(
        self,
        tmp_path: Path,
        corrupt_payload: bytes,
    ) -> None:
        sf = tmp_path / "settings.json"
        sf.write_bytes(corrupt_payload)
        recovered = SettingsManager(sf).load()
        assert recovered["appearance_mode"] == "Dark"
        assert recovered["format_type"] == "MP4 Video"
        assert Path(recovered["save_dir"]).is_dir()

    def test_invalid_constructor_and_save_arguments(self, tmp_path: Path) -> None:
        with pytest.raises(TypeError):
            SettingsManager(12345)  # type: ignore[arg-type]

        mgr = SettingsManager(tmp_path / "settings.json")
        bad_updates_list: list[Any] = [None, [], "Dark", 42]
        for bad_updates in bad_updates_list:
            with pytest.raises(TypeError):
                mgr.save(bad_updates)

        # Invalid appearance_mode in save is ignored
        mgr.save({"appearance_mode": "Light"})
        after = mgr.save({"appearance_mode": "InvalidMode"})
        assert after["appearance_mode"] == "Light"

    def test_resolve_save_dir_edge_cases(self, tmp_path: Path) -> None:
        assert resolve_save_dir(str(tmp_path)) == str(tmp_path)
        assert resolve_save_dir(tmp_path) == str(tmp_path)

        file_path = tmp_path / "not_a_dir.txt"
        file_path.write_text("x", encoding="utf-8")

        bad_dirs: list[Any] = [None, "", "   ", str(file_path), str(tmp_path / "missing"), "bad\x00path", 123, []]
        for bad in bad_dirs:
            resolved = resolve_save_dir(bad)
            assert Path(resolved).is_dir()


# ------------------------------------------------------------------
# HistoryManager & measure_file_size
# ------------------------------------------------------------------


class TestHistoryManager:
    def test_measure_file_size_edge_cases(self, tmp_path: Path) -> None:
        sample = tmp_path / "clip.mp4"
        sample.write_bytes(b"x" * 4096)
        empty = tmp_path / "empty.mp4"
        empty.write_bytes(b"")

        assert measure_file_size(str(sample)) == 4096
        assert measure_file_size(sample) == 4096
        assert measure_file_size(str(empty)) == 0
        assert measure_file_size(str(tmp_path)) is None
        assert measure_file_size(str(tmp_path / "missing.mp4")) is None
        assert measure_file_size(None) is None
        assert measure_file_size("") is None
        assert measure_file_size("   ") is None
        assert measure_file_size("bad\x00file") is None
        assert measure_file_size(123) is None  # type: ignore[arg-type]

    def test_crud_and_edge_case_arguments(self, tmp_path: Path) -> None:
        with pytest.raises(TypeError):
            HistoryManager(12345)  # type: ignore[arg-type]

        hf = tmp_path / "history.json"
        sample = tmp_path / "clip.mp4"
        sample.write_bytes(b"x" * 2048)

        hm = HistoryManager(hf)
        assert hm.load_history() == []

        e1 = hm.add_entry(
            title="First",
            channel="Ch1",
            url="https://example.com/1",
            duration="01:00",
            format_type="MP4 Video",
            quality="1080p",
            file_path=str(sample),
            save_dir=str(tmp_path),
        )
        e2 = hm.add_entry(
            title="Zero Byte Explicit",
            channel="Ch2",
            url="https://example.com/2",
            duration="02:00",
            format_type="MP3 Audio",
            quality="320 kbps",
            file_path="",
            save_dir=str(tmp_path),
            file_size=0,
        )

        items = hm.load_history()
        assert [i["title"] for i in items] == ["Zero Byte Explicit", "First"]
        assert items[0]["file_size"] == 0
        assert items[1]["file_size"] == 2048

        # Negative / bool / wrong-type file_size rejected
        for bad_size in (-1, -999, True, False, "1024", 12.5):
            with pytest.raises(ValueError):
                hm.add_entry(
                    title="Bad",
                    channel="Ch",
                    url="https://example.com/bad",
                    duration="00:10",
                    format_type="MP4 Video",
                    quality="720p",
                    file_path="",
                    save_dir=str(tmp_path),
                    file_size=bad_size,  # type: ignore[arg-type]
                )

        # No-op delete edge cases
        hm.delete_entry("")
        hm.delete_entry(None)  # type: ignore[arg-type]
        hm.delete_entry("non-existent-id")
        assert len(hm.load_history()) == 2

        hm.delete_entry(e1["id"])
        assert [i["id"] for i in hm.load_history()] == [e2["id"]]

        hm.clear_history()
        assert hm.load_history() == []

    @pytest.mark.parametrize(
        ("payload", "expected_len"),
        [
            (b"{broken json", 0),
            (b'{"not": "a list"}', 0),
            (b"null", 0),
            (b"\xff\xfe\x00bad-utf8", 0),
            (b'[null, 123, "str", {"id": "valid-1", "title": "Kept"}]', 1),
        ],
    )
    def test_corrupt_and_mixed_history_json_handled_cleanly(
        self,
        tmp_path: Path,
        payload: bytes,
        expected_len: int,
    ) -> None:
        hf = tmp_path / "history.json"
        hf.write_bytes(payload)
        hm = HistoryManager(hf)
        entries = hm.load_history()
        assert len(entries) == expected_len
        if expected_len == 1:
            assert entries[0]["id"] == "valid-1"

    def test_mtime_cache_invalidation_on_external_edit(self, tmp_path: Path) -> None:
        hf = tmp_path / "history.json"
        hm = HistoryManager(hf)
        hm.add_entry(
            title="Cached",
            channel="Ch",
            url="https://example.com/a",
            duration="01:00",
            format_type="MP4 Video",
            quality="720p",
            file_path="",
            save_dir=str(tmp_path),
        )
        assert len(hm.load_history()) == 1

        hf.write_text(json.dumps([]), encoding="utf-8")
        st = hf.stat()
        os.utime(hf, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
        assert hm.load_history() == []

    def test_thread_safe_concurrent_adds(self, tmp_path: Path) -> None:
        hf = tmp_path / "history.json"
        hm = HistoryManager(hf)
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            try:
                hm.add_entry(
                    title=f"Item {idx}",
                    channel="Ch",
                    url=f"https://example.com/{idx}",
                    duration="00:30",
                    format_type="MP4 Video",
                    quality="1080p",
                    file_path="",
                    save_dir=str(tmp_path),
                )
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == []
        assert len(hm.load_history()) == 12


# ------------------------------------------------------------------
# app_paths & logger
# ------------------------------------------------------------------


class TestAppPathsAndLogger:
    def test_source_paths_and_filename_validation(self) -> None:
        assert app_paths.is_frozen() is False
        assert app_paths.get_resource_dir().is_dir()
        assert app_paths.get_data_dir().is_dir()
        assert app_paths.get_resource_path("app_icon.png").name == "app_icon.png"
        assert app_paths.get_data_path("settings.json").name == "settings.json"

        for bad_name in ("", "   ", None, 123):
            with pytest.raises(ValueError):
                app_paths.get_resource_path(bad_name)  # type: ignore[arg-type]
            with pytest.raises(ValueError):
                app_paths.get_data_path(bad_name)  # type: ignore[arg-type]

    def test_frozen_paths_and_bundled_ffmpeg_priority(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        meipass_dir = tmp_path / "meipass"
        meipass_dir.mkdir()
        exe_dir = tmp_path / "exe_dir"
        exe_dir.mkdir()
        appdata_dir = tmp_path / "appdata"
        appdata_dir.mkdir()

        monkeypatch.setattr(app_paths.sys, "frozen", True, raising=False)
        monkeypatch.setattr(app_paths.sys, "_MEIPASS", str(meipass_dir), raising=False)
        monkeypatch.setattr(app_paths.sys, "executable", str(exe_dir / "DevioFetch.exe"))

        assert app_paths.is_frozen() is True
        assert app_paths.get_resource_dir() == meipass_dir
        assert app_paths.get_data_dir() == exe_dir

        # Simulate read-only install dir (e.g. Program Files) -> fallback to APPDATA/DevioFetch
        monkeypatch.setenv("APPDATA", str(appdata_dir))
        with patch.object(app_paths, "_is_dir_writable", return_value=False):
            fallback = app_paths.get_data_dir()
            assert fallback == appdata_dir / app_paths.APP_NAME
            assert fallback.is_dir()

        # Bundled bin/ffmpeg.exe takes priority over system PATH
        bin_dir = exe_dir / "bin"
        bin_dir.mkdir()
        exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        bundled_ffmpeg = bin_dir / exe_name
        bundled_ffmpeg.write_bytes(b"fake-bin")
        with patch.object(app_paths.shutil, "which", return_value="C:\\system\\ffmpeg.exe"):
            assert app_paths.find_ffmpeg_executable() == str(bundled_ffmpeg)

    def test_rotating_logger_normal_and_edge_cases(self, tmp_path: Path) -> None:
        log_path = tmp_path / "test_deviofetch.log"
        root = app_logger.setup_logging(log_file=log_path, level=logging.DEBUG)
        assert root.level == logging.DEBUG

        log = app_logger.get_logger("unit_test")
        log.info("Hello rotating logger")
        # Empty module name returns root logger cleanly
        assert app_logger.get_logger("   ").name == "deviofetch"

        app_logger.close_logging()
        assert log_path.exists()
        assert "Hello rotating logger" in log_path.read_text(encoding="utf-8")

        # Invalid argument types rejected clearly
        with pytest.raises(TypeError):
            app_logger.setup_logging(log_file=123)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            app_logger.setup_logging(log_file=log_path, level=True)
        with pytest.raises(TypeError):
            app_logger.get_logger(None)  # type: ignore[arg-type]

        # Broken handler during close_logging does not raise
        class BrokenHandler(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                pass

            def flush(self) -> None:
                raise OSError("disk full")

            def close(self) -> None:
                raise ValueError("already closed")

        logging.getLogger("deviofetch").addHandler(BrokenHandler())
        app_logger.close_logging()
