"""Comprehensive pytest suite for theme helpers, cached icons, and modular 4-view GUI edge cases."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from PIL import Image
import pytest

from downloader import FORMAT_MP3, FORMAT_MP4, DownloadError
from history_manager import HistoryManager
import logger as app_logger
import main as app_mod
from settings_manager import SettingsManager
import theme
import ui_icons
from views.history_view import HISTORY_PAGE_SIZE
from views.queue_view import QUEUE_PAGE_SIZE

# ------------------------------------------------------------------
# Theme Helpers & OS Launchers
# ------------------------------------------------------------------


class TestThemeHelpers:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (None, "1080x760"),
            ("", "1080x760"),
            ("   ", "1080x760"),
            ("bad", "1080x760"),
            ("-100x-200", "1080x760"),
            (12345, "1080x760"),
            ([], "1080x760"),
            ("0x0", "960x700"),
            ("400x300", "960x700"),
            ("9999x9999", "2560x1440"),
            ("1280x820+50+40", "1280x820"),
        ],
    )
    def test_sanitize_geometry(self, raw: Any, expected: str) -> None:
        assert theme.sanitize_geometry(raw) == expected

    def test_sanitize_geometry_clamps_to_screen_bounds(self) -> None:
        assert theme.sanitize_geometry("1902x1093", max_width=1413, max_height=825) == "1413x825"
        assert theme.sanitize_geometry("1080x760", max_width=1413, max_height=825) == "1080x760"

    def test_open_media_file_edge_cases(self, tmp_path: Path) -> None:
        assert theme.open_media_file(None) is False
        assert theme.open_media_file("") is False
        assert theme.open_media_file("   ") is False
        assert theme.open_media_file("bad\x00file.mp4") is False
        assert theme.open_media_file(123) is False  # type: ignore[arg-type]
        assert theme.open_media_file(tmp_path) is False  # directory, not a file
        assert theme.open_media_file(tmp_path / "missing.mp4") is False

        clip = tmp_path / "clip.mp4"
        clip.write_bytes(b"mp4")
        with (
            patch.object(theme.os, "startfile", create=True) as mock_start,
            patch.object(theme.subprocess, "Popen") as mock_popen,
        ):
            assert theme.open_media_file(clip) is True
            assert mock_start.called or mock_popen.called

    def test_open_in_file_manager_edge_cases(self, tmp_path: Path) -> None:
        assert theme.open_in_file_manager(None, None) is False
        assert theme.open_in_file_manager("", "") is False
        assert theme.open_in_file_manager("bad\x00path", "bad\x00dir") is False
        assert theme.open_in_file_manager(tmp_path / "no.mp4", tmp_path / "no_dir") is False

        with (
            patch.object(theme.os, "startfile", create=True) as mock_start,
            patch.object(theme.subprocess, "Popen") as mock_popen,
        ):
            assert theme.open_in_file_manager("", tmp_path) is True
            assert mock_start.called or mock_popen.called


# ------------------------------------------------------------------
# Vector Icons & Thumbnail Processing
# ------------------------------------------------------------------


class TestIconsAndThumbnails:
    def test_apply_rounded_corners_normal_and_edge_cases(self) -> None:
        img = Image.new("RGB", (60, 40), color=(20, 100, 200))
        try:
            rounded = ui_icons.apply_rounded_corners(img, radius=10)
            rounded2 = ui_icons.apply_rounded_corners(img, radius=10)
            assert rounded.size == (60, 40)
            assert rounded.mode == "RGBA"
            assert ui_icons._rounded_corner_mask_cached.cache_info().hits >= 1
            rounded.close()
            rounded2.close()

            # Zero radius and oversized radius clamped safely
            zero_r = ui_icons.apply_rounded_corners(img, radius=0)
            assert zero_r.mode == "RGBA"
            zero_r.close()

            huge_r = ui_icons.apply_rounded_corners(img, radius=999)
            assert huge_r.size == (60, 40)
            huge_r.close()

            with pytest.raises(ValueError):
                ui_icons.apply_rounded_corners(img, radius=-1)
            with pytest.raises(ValueError):
                ui_icons.apply_rounded_corners(img, radius=True)
        finally:
            img.close()

        with pytest.raises(TypeError):
            ui_icons.apply_rounded_corners(None)  # type: ignore[arg-type]

    def test_placeholder_and_icon_cache_deduplication(self) -> None:
        dark_img = ui_icons.create_placeholder_thumbnail((240, 135), dark=True, radius=10)
        light_img = ui_icons.create_placeholder_thumbnail((240, 135), dark=False, radius=10)
        try:
            assert dark_img.size == (240, 135)
            assert dark_img.mode == "RGBA"
            assert light_img.mode == "RGBA"
        finally:
            dark_img.close()
            light_img.close()

        icon = ui_icons.make_dual_icon(ui_icons.draw_settings_icon, "#FFFFFF", "#FFFFFF", size=17)
        assert icon._light_image is icon._dark_image
        info = ui_icons._render_vector_icon_cached.cache_info()
        assert info.misses == 1

    @pytest.mark.parametrize("bad_size", [(0, 10), (-10, 50), (True, 20)])
    def test_placeholder_invalid_size_raises(self, bad_size: Any) -> None:
        with pytest.raises(ValueError):
            ui_icons.create_placeholder_thumbnail(size=bad_size)

    def test_placeholder_wrong_size_type_and_negative_radius(self) -> None:
        with pytest.raises(TypeError):
            ui_icons.create_placeholder_thumbnail(size="240x135")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ui_icons.create_placeholder_thumbnail(size=(40, 40), radius=-5)

    def test_make_dual_icon_invalid_inputs(self) -> None:
        with pytest.raises(TypeError):
            ui_icons.make_dual_icon("not-callable", "#FFF", "#FFF")  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ui_icons.make_dual_icon(ui_icons.draw_download_icon, "", "#FFF")
        with pytest.raises(ValueError):
            ui_icons.make_dual_icon(ui_icons.draw_download_icon, "#FFF", "#FFF", size=0)
        with pytest.raises(ValueError):
            ui_icons.make_dual_icon(ui_icons.draw_download_icon, "#FFF", "#FFF", size=True)

    def test_build_app_icons_missing_and_corrupt_brand_fallback(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing_icon.png"
        icons_missing = ui_icons.build_app_icons(missing)
        assert icons_missing.has_custom_brand is False

        corrupt = tmp_path / "corrupt_icon.png"
        corrupt.write_bytes(b"not-a-valid-png")
        icons_corrupt = ui_icons.build_app_icons(corrupt)
        assert icons_corrupt.has_custom_brand is False


# ------------------------------------------------------------------
# Modular 4-View GUI Smoke & Edge Cases
# ------------------------------------------------------------------


class TestGUISmokeAndEdgeCases:
    def test_modular_lazy_views_pagination_and_edge_cases(self, tmp_path: Path) -> None:
        sf = tmp_path / "settings.json"
        hf = tmp_path / "history.json"
        lf = tmp_path / "app.log"

        entries: list[dict[str, Any]] = [
            {
                "id": f"id-{i}",
                "title": f"Video {i}",
                "channel": f"Channel {i % 3}",
                "url": f"https://www.youtube.com/watch?v=vid{i:08d}",
                "duration": "03:00",
                "format_type": FORMAT_MP4 if i % 2 == 0 else FORMAT_MP3,
                "quality": "1080p" if i % 2 == 0 else "320 kbps",
                "file_path": str(tmp_path / f"missing_{i}.mp4"),
                "save_dir": str(tmp_path),
                "file_size": 10_000_000,
                "downloaded_at": "2026-12-17 10:00",
            }
            for i in range(44)
        ]
        # Add a malformed/partial history entry with invalid path & negative file_size
        entries.insert(
            0,
            {
                "id": "malformed-entry",
                "title": None,
                "file_path": "bad\x00path",
                "file_size": -999,
            },
        )
        hf.write_text(json.dumps(entries), encoding="utf-8")

        with (
            patch.object(app_mod, "SettingsManager", lambda: SettingsManager(sf)),
            patch.object(app_mod, "HistoryManager", lambda: HistoryManager(hf)),
            patch.object(app_mod, "setup_logging", lambda: app_logger.setup_logging(lf)),
            patch("views.settings_view.messagebox.showerror"),
            patch("views.queue_view.messagebox.showwarning"),
        ):
            app = app_mod.VideoDownloaderApp()
            app.withdraw()
            app.update()

            # Secondary views must be lazily deferred at startup
            assert app.queue_view is None
            assert app.history_view is None
            assert app.settings_view is None

            # Font size clamping edge case
            assert app.font(0).cget("size") == 1

            # Invalid / duplicate queue URL handling
            assert app.add_video_to_queue(url="", title="Empty", channel="Ch", duration_str="00:10") is False
            assert app.add_video_to_queue(url="   ", title="Space", channel="Ch", duration_str="00:10") is False

            # 1) Queue View lazy build + pagination + empty error message safety
            app.show_view("queue")
            assert app.queue_view is not None
            for i in range(40):
                added = app.add_video_to_queue(
                    url=f"https://www.youtube.com/watch?v=q{i:010d}",
                    title=f"Queued Video {i}",
                    channel="Playlist Ch",
                    duration_str="04:00",
                    rerender=False,
                )
                assert added is True
            # Duplicate rejected
            assert (
                app.add_video_to_queue(
                    url="https://www.youtube.com/watch?v=q0000000000",
                    title="Dup",
                    channel="Playlist Ch",
                    duration_str="04:00",
                    rerender=False,
                )
                is False
            )
            app.queue_view.render_list()
            app.update()
            first_page_children = list(app.queue_view.queue_scroll.winfo_children())
            assert len(first_page_children) == QUEUE_PAGE_SIZE + 1
            first_card_before = first_page_children[0]
            app.queue_view.load_more()
            after_load_more = list(app.queue_view.queue_scroll.winfo_children())
            assert len(after_load_more) == 40
            # Incremental pagination must keep previously rendered cards intact
            assert after_load_more[0] is first_card_before

            # O(1) queue mutations & index consistency
            first_item = app.queue_items[0]
            assert app.get_queue_item(first_item.item_id) is first_item
            first_item.status = "Done"
            assert app.clear_done_queue_items() == 1
            assert app.get_queue_item(first_item.item_id) is None
            # URL can be re-added once removed
            assert (
                app.add_video_to_queue(
                    url=first_item.url,
                    title="Re-added",
                    channel="Ch",
                    duration_str="01:00",
                    rerender=False,
                )
                is True
            )

            # Test _queue_worker handles DownloadError("") without IndexError
            with patch.object(app.downloader, "download", side_effect=DownloadError("")):
                app.queue_view._queue_worker(
                    [("item-1", "https://www.youtube.com/watch?v=fail0000001", "Fail Clip", "Ch", "01:00")],
                    FORMAT_MP4,
                    "Best Available",
                    "None (Default)",
                    str(tmp_path),
                )
                app.update()

            # 2) History View lazy build + malformed entry safety + incremental pagination + filtering
            app.show_view("history")
            assert app.history_view is not None
            app.update()
            hist_page_1 = list(app.history_view.history_scroll.winfo_children())
            assert len(hist_page_1) == HISTORY_PAGE_SIZE + 1
            hist_first_card = hist_page_1[0]
            app.history_view.load_more()
            hist_page_2 = list(app.history_view.history_scroll.winfo_children())
            assert len(hist_page_2) == HISTORY_PAGE_SIZE * 2 + 1
            assert hist_page_2[0] is hist_first_card

            # Pure filter_entries helper checks
            mixed_entries: list[Any] = [
                {"title": "Song", "channel": "A", "format_type": FORMAT_MP3},
                None,
                {"title": "Clip", "format_type": FORMAT_MP4},
            ]
            filtered_mp3 = app.history_view.filter_entries(
                mixed_entries,
                query="song",
                fmt_filter="MP3",
            )
            assert len(filtered_mp3) == 1

            app.history_filter_var.set("MP3")
            app.history_search_var.set("Video 1")
            app.history_view.apply_filter()
            app.update()
            assert len(app.history_view.history_scroll.winfo_children()) > 0

            # 3) Settings View lazy build + cookies persistence + empty update message edge case
            app.show_view("settings")
            assert app.settings_view is not None
            assert app.settings_view.update_ytdlp_btn.cget("image") is app.icons.reload_white
            app.cookies_browser_var.set("Firefox")
            app.settings_view._on_cookies_changed("Firefox")
            app.settings_view._on_update_finished(False, "")
            app.update()

            # Keyboard shortcuts Ctrl+1..4 are bound on the root window
            for key_num in ("1", "2", "3", "4"):
                assert app.bind(f"<Control-Key-{key_num}>")

            # 4) Downloader View interactions + stacking order check + empty quality options edge case
            app.show_view("downloader")
            stack_order = app.tk.splitlist(app.tk.call("winfo", "children", app.main_container._w))
            assert stack_order[-1] == str(app.downloader_view._parent_frame)
            app.downloader_view._populate_dynamic_video_qualities([])
            app.format_var.set(FORMAT_MP3)
            app.downloader_view._on_format_changed(FORMAT_MP3)
            app.format_var.set(FORMAT_MP4)
            app.downloader_view._on_format_changed(FORMAT_MP4)
            app.downloader_view._on_download_success("Test Video", str(tmp_path / "out.mp4"))
            app.downloader_view._on_clear_url_clicked()

            # Test Light <-> Dark toggling via theme switch and Settings segmented button
            app.set_appearance_mode("Light")
            app.update()
            assert app.theme_switch_var.get() == "Light"
            assert app.cget("bg") == theme.COLOR_BG[0]

            app.theme_switch.toggle()
            app.update()
            assert app.theme_switch_var.get() == "Dark"
            assert app.cget("bg") == theme.COLOR_BG[1]

            app.theme_switch.toggle()
            app.update()
            assert app.theme_switch_var.get() == "Light"
            assert app.cget("bg") == theme.COLOR_BG[0]

            app._on_close()
            app_logger.close_logging()

        saved_cfg = SettingsManager(sf).load()
        assert saved_cfg["cookies_browser"] == "Firefox"
        assert saved_cfg["appearance_mode"] == "Light"
