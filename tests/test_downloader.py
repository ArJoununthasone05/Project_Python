"""Comprehensive pytest suite for downloader.py (normal flows + edge cases)."""

from __future__ import annotations

from io import BytesIO
import math
from pathlib import Path
import subprocess
import threading
from typing import Any
from unittest.mock import MagicMock, patch

from PIL import Image
import pytest
import requests
import yt_dlp

import downloader as dl

# ------------------------------------------------------------------
# URL, Playlist & Cookie Validation
# ------------------------------------------------------------------


class TestURLAndPlaylistValidation:
    @pytest.mark.parametrize(
        "url",
        [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "http://youtu.be/dQw4w9WgXcQ",
            "https://www.tiktok.com/@user/video/123456",
            "  https://vimeo.com/123456789  ",
            "https://sub.domain.co.uk/watch?v=abc",
        ],
    )
    def test_valid_urls(self, url: str) -> None:
        assert dl.is_valid_url(url) is True

    @pytest.mark.parametrize(
        "bad_url",
        [
            None,
            12345,
            [],
            {},
            "",
            "   ",
            "ftp://example.com/v",
            "javascript:alert(1)",
            "not a url",
            "https://example.com/has space",
            "https://localhost",
            "https://-bad.com",
            "https://bad-.com",
            "https://.example.com",
            "https://example.com.",
            "https://a..b.com",
            "https://[invalid-ipv6",
        ],
    )
    def test_invalid_urls(self, bad_url: Any) -> None:
        assert dl.is_valid_url(bad_url) is False

    def test_playlist_detection(self) -> None:
        watch_with_list = "https://www.youtube.com/watch?v=abc12345678&list=PL12345"
        pure_playlist = "https://www.youtube.com/playlist?list=PL12345"
        soundcloud_set = "https://soundcloud.com/artist/sets/my-playlist"
        single_video = "https://www.youtube.com/watch?v=abc12345678"

        assert dl.has_playlist_context(watch_with_list) is True
        assert dl.is_pure_playlist_url(watch_with_list) is False

        assert dl.has_playlist_context(pure_playlist) is True
        assert dl.is_pure_playlist_url(pure_playlist) is True

        assert dl.has_playlist_context(soundcloud_set) is True
        assert dl.is_pure_playlist_url(soundcloud_set) is True

        assert dl.has_playlist_context(single_video) is False
        assert dl.is_pure_playlist_url(single_video) is False

    @pytest.mark.parametrize("bad", [None, "", "   ", 123, "not-a-url"])
    def test_playlist_detection_invalid_inputs(self, bad: Any) -> None:
        assert dl.has_playlist_context(bad) is False
        assert dl.is_pure_playlist_url(bad) is False

    @pytest.mark.parametrize(
        ("selection", "expected"),
        [
            (None, None),
            ("", None),
            ("   ", None),
            (dl.COOKIE_BROWSER_NONE, None),
            ("Chrome", "chrome"),
            ("Firefox", "firefox"),
            ("  EDGE ", "edge"),
            ("brave", "brave"),
            ("Opera", "opera"),
            ("safari", None),
            (123, None),
            (["chrome"], None),
            ({"browser": "chrome"}, None),
        ],
    )
    def test_cookie_browser_resolution(self, selection: Any, expected: str | None) -> None:
        assert dl.resolve_cookie_browser(selection) == expected


# ------------------------------------------------------------------
# Formatters, Labels & Selectors
# ------------------------------------------------------------------


class TestFormattersAndQualityExtraction:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (0, "00:00"),
            (5.9, "00:05"),
            (65, "01:05"),
            (3661, "1:01:01"),
            (None, "Unknown"),
            (-1, "Unknown"),
            (-0.1, "Unknown"),
            (True, "Unknown"),
            (False, "Unknown"),
            ("65", "Unknown"),
            ([], "Unknown"),
            (math.nan, "Unknown"),
            (math.inf, "Unknown"),
            (-math.inf, "Unknown"),
        ],
    )
    def test_format_duration_edge_cases(self, seconds: Any, expected: str) -> None:
        assert dl.format_duration(seconds) == expected

    @pytest.mark.parametrize(
        ("num_bytes", "expected"),
        [
            (512, "512 B"),
            (2048, "2 KB"),
            (1024 * 1024 * 10, "10.0 MB"),
            (1024**3 * 2.5, "2.5 GB"),
            (1024**4 * 1.2, "1.2 TB"),
            (0, "--"),
            (-100, "--"),
            (None, "--"),
            (True, "--"),
            (False, "--"),
            ("1024", "--"),
            (math.nan, "--"),
            (math.inf, "--"),
            (-math.inf, "--"),
        ],
    )
    def test_format_filesize_edge_cases(self, num_bytes: Any, expected: str) -> None:
        assert dl.format_filesize(num_bytes) == expected

    @pytest.mark.parametrize(
        ("speed", "expected"),
        [
            (500, "500 B/s"),
            (4096, "4 KB/s"),
            (1024 * 1024 * 2.5, "2.50 MB/s"),
            (1024**3 * 1.25, "1.25 GB/s"),
            (0, "--"),
            (-50.0, "--"),
            (None, "--"),
            (True, "--"),
            ("fast", "--"),
            (math.nan, "--"),
            (math.inf, "--"),
        ],
    )
    def test_format_speed_edge_cases(self, speed: Any, expected: str) -> None:
        assert dl.format_speed(speed) == expected

    @pytest.mark.parametrize(
        ("eta", "expected"),
        [
            (0, "00:00"),
            (90, "01:30"),
            (3605, "1:00:05"),
            (-1, "--"),
            (-100.5, "--"),
            (None, "--"),
            (True, "--"),
            ("90", "--"),
            (math.nan, "--"),
            (math.inf, "--"),
        ],
    )
    def test_format_eta_edge_cases(self, eta: Any, expected: str) -> None:
        assert dl.format_eta(eta) == expected

    @pytest.mark.parametrize(
        ("height", "expected"),
        [
            (4320, "4320p (8K)"),
            (2160, "2160p (4K)"),
            (1440, "1440p (2K)"),
            (1080, "1080p (Full HD)"),
            (720, "720p (HD)"),
            (480, "480p"),
            (144, "144p"),
        ],
    )
    def test_resolution_short_label_valid(self, height: int, expected: str) -> None:
        assert dl.resolution_short_label(height) == expected

    @pytest.mark.parametrize("bad_height", [0, -720, True, False, None, "1080", 1080.5])
    def test_resolution_short_label_invalid_raises(self, bad_height: Any) -> None:
        with pytest.raises(ValueError):
            dl.resolution_short_label(bad_height)

    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("Best Available", None),
            ("Best / 1080p", 1080),
            ("best quality", None),
            ("2160p (4K) 60fps • ~420 MB", 2160),
            ("720p (HD)", 720),
            ("no height here", None),
            ("", None),
            ("   ", None),
            (None, None),
            (1080, None),
            ([], None),
        ],
    )
    def test_parse_height_from_quality(self, label: Any, expected: int | None) -> None:
        assert dl.parse_height_from_quality(label) == expected

    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("1080p (Full HD) • ~118 MB", "1080p (Full HD)"),
            ("  720p (HD)  ", "720p (HD)"),
            ("", ""),
            (None, ""),
            (123, ""),
        ],
    )
    def test_clean_quality_label(self, label: Any, expected: str) -> None:
        assert dl.clean_quality_label(label) == expected

    def test_build_video_format_selector(self) -> None:
        assert "height<=2160" in dl.build_video_format_selector(2160, ffmpeg_installed=True)
        assert "bestvideo[ext=mp4]" in dl.build_video_format_selector(None, ffmpeg_installed=True)
        assert dl.build_video_format_selector(None, ffmpeg_installed=False) == "best[ext=mp4]/best"
        assert "bestvideo" not in dl.build_video_format_selector(720, ffmpeg_installed=False)

    @pytest.mark.parametrize("bad_height", [0, -1080, True, False, "1080"])
    def test_build_video_format_selector_invalid_height(self, bad_height: Any) -> None:
        with pytest.raises(ValueError):
            dl.build_video_format_selector(bad_height, ffmpeg_installed=True)

    def test_extract_quality_options_with_and_without_ffmpeg(self) -> None:
        fake_info = {
            "duration": 100,
            "formats": [
                {"vcodec": "none", "acodec": "mp4a", "ext": "m4a", "abr": 128, "filesize": 1_600_000},
                {"vcodec": "avc1", "acodec": "none", "ext": "mp4", "height": 2160, "fps": 60, "filesize": 100_000_000},
                {"vcodec": "avc1", "acodec": "none", "ext": "mp4", "height": 1440, "fps": 30, "filesize": 50_000_000},
                {"vcodec": "avc1", "acodec": "none", "ext": "mp4", "height": 1080, "fps": 60, "filesize": 25_000_000},
                {"vcodec": "avc1", "acodec": "mp4a", "ext": "mp4", "height": 720, "fps": 30, "filesize": 15_000_000},
            ],
        }
        opts_ff, audio_bytes = dl._extract_quality_options(fake_info, ffmpeg_installed=True)
        assert audio_bytes == 1_600_000
        assert [o.height for o in opts_ff] == [2160, 1440, 1080, 720]
        assert opts_ff[0].estimated_bytes == 101_600_000
        assert "4K" in opts_ff[0].display_label
        assert "60fps" in opts_ff[0].display_label

        opts_no_ff, _ = dl._extract_quality_options(fake_info, ffmpeg_installed=False)
        assert [o.height for o in opts_no_ff] == [720]

    def test_extract_quality_options_portrait_vertical_shorts(self) -> None:
        shorts_info = {
            "duration": 43,
            "formats": [
                {"vcodec": "none", "acodec": "mp4a", "ext": "m4a", "abr": 128, "filesize": 700_000},
                {
                    "vcodec": "av01",
                    "acodec": "none",
                    "ext": "mp4",
                    "width": 2160,
                    "height": 3840,
                    "fps": 60,
                    "filesize": 65_000_000,
                },
                {
                    "vcodec": "avc1",
                    "acodec": "none",
                    "ext": "mp4",
                    "width": 1080,
                    "height": 1920,
                    "fps": 60,
                    "filesize": 18_000_000,
                },
                {
                    "vcodec": "avc1",
                    "acodec": "none",
                    "ext": "mp4",
                    "width": 720,
                    "height": 1280,
                    "fps": 30,
                    "filesize": 8_000_000,
                },
            ],
        }
        opts, _ = dl._extract_quality_options(shorts_info, ffmpeg_installed=True)
        assert [o.height for o in opts] == [2160, 1080, 720]
        assert [o.stream_height for o in opts] == [3840, 1920, 1280]
        assert opts[0].short_label == "2160p (4K) 60fps"
        assert opts[1].short_label == "1080p (Full HD) 60fps"
        assert opts[2].short_label == "720p (HD)"

    @pytest.mark.parametrize(
        "malformed_info",
        [
            None,
            {},
            {"formats": None},
            {"formats": []},
            {"formats": "not-a-list"},
            {
                "duration": -10,
                "formats": [
                    None,
                    "bad-entry",
                    {"vcodec": "none", "acodec": "mp4a", "abr": "N/A", "tbr": math.nan},
                    {"vcodec": "avc1", "acodec": "none", "height": True, "fps": "60"},
                    {"vcodec": "avc1", "acodec": "none", "height": 100, "fps": 60},
                ],
            },
        ],
    )
    def test_extract_quality_options_malformed_falls_back_cleanly(self, malformed_info: Any) -> None:
        options, audio_bytes = dl._extract_quality_options(malformed_info, ffmpeg_installed=True)
        assert len(options) == 1
        assert options[0].short_label == dl.QUALITY_BEST
        assert options[0].height is None
        assert audio_bytes is None

    def test_estimate_stream_bytes_from_bitrate_and_invalid_inputs(self) -> None:
        assert dl._estimate_stream_bytes({"tbr": 800}, 10) == 1_000_000
        assert dl._estimate_stream_bytes({"filesize": -50, "tbr": 800}, 10) == 1_000_000
        assert dl._estimate_stream_bytes({"filesize": True}, 10) is None
        assert dl._estimate_stream_bytes({"tbr": math.nan}, 10) is None
        assert dl._estimate_stream_bytes({"tbr": 800}, -10) is None
        assert dl._estimate_stream_bytes("bad", 10) is None  # type: ignore[arg-type]


# ------------------------------------------------------------------
# Error Classification, Filesystem Helpers, FFmpeg & Updater
# ------------------------------------------------------------------


class TestHelpersAndErrorClassification:
    def test_classify_errors(self) -> None:
        assert isinstance(dl._classify_yt_dlp_error(Exception("ffmpeg not found")), dl.FFmpegMissingError)
        assert isinstance(dl._classify_yt_dlp_error(Exception("urlopen error timed out")), dl.NetworkError)
        assert isinstance(
            dl._classify_yt_dlp_error(Exception("\x1b[31mERROR: Private video\x1b[0m")),
            dl.InvalidURLError,
        )
        cookie_err = dl._classify_yt_dlp_error(Exception("Could not copy Chrome cookie database"))
        assert isinstance(cookie_err, dl.DownloadError)
        assert "cookies" in str(cookie_err).lower()

        forbidden_err = dl._classify_yt_dlp_error(
            Exception("ERROR: unable to download video data: HTTP Error 403: Forbidden")
        )
        assert type(forbidden_err) is dl.DownloadError
        assert "403" in str(forbidden_err)
        assert "cookies" in str(forbidden_err).lower()

        perm_err = dl._classify_yt_dlp_error(PermissionError("Permission denied"))
        assert isinstance(perm_err, dl.DownloadError)
        assert "destination folder" in str(perm_err).lower()

        existing = dl.NetworkError("already classified")
        assert dl._classify_yt_dlp_error(existing) is existing

        empty_err = dl._classify_yt_dlp_error(Exception(""))
        assert isinstance(empty_err, dl.DownloadError)
        assert "unexpected error" in str(empty_err).lower()

    def test_js_runtimes_detection_and_common_opts(self) -> None:
        with patch.object(
            dl.shutil,
            "which",
            side_effect=lambda name: r"C:\Program Files\nodejs\node.exe" if name == "node" else None,
        ):
            runtimes = dl.get_available_js_runtimes(refresh=True)
            assert runtimes == {"node": {"path": r"C:\Program Files\nodejs\node.exe"}}

            downloader = dl.VideoDownloader()
            opts: dict[str, Any] = {}
            downloader._apply_common_ydl_opts(opts)
            assert opts["js_runtimes"] == {"node": {"path": r"C:\Program Files\nodejs\node.exe"}}
            assert opts["remote_components"] == ["ejs:github"]

        with patch.object(dl.shutil, "which", return_value=None):
            assert dl.get_available_js_runtimes(refresh=True) == {}
            downloader = dl.VideoDownloader()
            opts_empty: dict[str, Any] = {}
            downloader._apply_common_ydl_opts(opts_empty)
            assert "js_runtimes" not in opts_empty
            assert "remote_components" not in opts_empty
        dl.get_available_js_runtimes(refresh=True)

    def test_strip_ansi_edge_cases(self) -> None:
        assert dl._strip_ansi("\x1b[31m hello \x1b[0m") == "hello"
        assert dl._strip_ansi(None) == ""  # type: ignore[arg-type]
        assert dl._strip_ansi(123) == ""  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            ({"downloaded_bytes": 50, "total_bytes": 200}, 0.25),
            ({"downloaded_bytes": 500, "total_bytes": 200}, 1.0),
            ({"downloaded_bytes": 50, "total_bytes_estimate": 100}, 0.5),
            ({"_percent_str": "\x1b[32m42.5%\x1b[0m"}, 0.425),
            ({"_percent_str": "150%"}, 1.0),
            ({"_percent_str": "-20%"}, 0.0),
            ({"_percent_str": "nan"}, 0.0),
            ({"_percent_str": "invalid"}, 0.0),
            ({}, 0.0),
        ],
    )
    def test_parse_progress_ratio(self, payload: dict[str, Any], expected: float) -> None:
        assert dl._parse_progress_ratio(payload) == pytest.approx(expected)

    def test_build_download_ydl_opts_and_resolve_filepath(self, tmp_path: Path) -> None:
        def noop(_d: dict[str, Any]) -> None:
            return None
        mp3_opts = dl._build_download_ydl_opts(
            dest_path=tmp_path,
            format_type=dl.FORMAT_MP3,
            quality=dl.BITRATE_320,
            max_height=None,
            audio_bitrate=dl.BITRATE_320,
            ffmpeg_installed=True,
            progress_hook=noop,
            postprocessor_hook=noop,
        )
        assert mp3_opts["format"] == "bestaudio/best"
        assert mp3_opts["postprocessors"][0]["preferredquality"] == "320"

        mp4_opts = dl._build_download_ydl_opts(
            dest_path=tmp_path,
            format_type=dl.FORMAT_MP4,
            quality="1080p (Full HD)",
            max_height=1080,
            audio_bitrate=dl.BITRATE_192,
            ffmpeg_installed=True,
            progress_hook=noop,
            postprocessor_hook=noop,
        )
        assert mp4_opts["merge_output_format"] == "mp4"
        assert "height<=1080" in mp4_opts["format"]

        fake_ydl = MagicMock()
        fake_ydl.prepare_filename.return_value = str(tmp_path / "clip.webm")
        assert (
            dl._resolve_downloaded_filepath(
                fake_ydl,
                {"requested_downloads": [{"filepath": str(tmp_path / "exact.mp4")}]},
                "",
                format_type=dl.FORMAT_MP4,
                ffmpeg_installed=True,
            )
            == str(tmp_path / "exact.mp4")
        )
        assert (
            dl._resolve_downloaded_filepath(
                fake_ydl,
                {"title": "clip"},
                "",
                format_type=dl.FORMAT_MP3,
                ffmpeg_installed=True,
            )
            == str(tmp_path / "clip.mp3")
        )
        assert (
            dl._resolve_downloaded_filepath(
                fake_ydl,
                None,
                str(tmp_path / "already.mp4"),
                format_type=dl.FORMAT_MP4,
                ffmpeg_installed=True,
            )
            == str(tmp_path / "already.mp4")
        )

    def test_cleanup_partial_files_and_edge_cases(self, tmp_path: Path) -> None:
        part = tmp_path / "movie.mp4.part"
        ytdl = tmp_path / "movie.mp4.ytdl"
        frag = tmp_path / "movie.mp4.part-Frag1"
        done = tmp_path / "movie.mp4"
        part.write_bytes(b"partial")
        ytdl.write_bytes(b"meta")
        frag.write_bytes(b"frag")
        done.write_bytes(b"complete")

        dl._cleanup_partial_files({str(done), str(frag), "", "bad\x00path", None})  # type: ignore[arg-type]
        assert not part.exists()
        assert not ytdl.exists()
        assert not frag.exists()
        assert done.exists()

    def test_is_writable_directory_edge_cases(self, tmp_path: Path) -> None:
        assert dl.is_writable_directory(tmp_path) is True
        assert dl.is_writable_directory(str(tmp_path)) is True

        sample_file = tmp_path / "file.txt"
        sample_file.write_text("hi", encoding="utf-8")
        assert dl.is_writable_directory(sample_file) is False
        assert dl.is_writable_directory(tmp_path / "missing_dir") is False
        assert dl.is_writable_directory("") is False
        assert dl.is_writable_directory("   ") is False
        assert dl.is_writable_directory("bad\x00dir") is False
        assert dl.is_writable_directory(None) is False  # type: ignore[arg-type]
        assert dl.is_writable_directory(123) is False  # type: ignore[arg-type]

    def test_ffmpeg_cache_and_refresh(self) -> None:
        with patch.object(dl, "find_ffmpeg_executable", return_value="C:\\bin\\ffmpeg.exe") as mock_find:
            assert dl.is_ffmpeg_available(refresh=True) is True
            assert dl.is_ffmpeg_available() is True
            assert mock_find.call_count == 1
            assert dl.is_ffmpeg_available(refresh=True) is True
            assert mock_find.call_count == 2

    def test_yt_dlp_version_and_update_paths(self) -> None:
        assert len(dl.get_yt_dlp_version()) > 0

        with patch.object(dl, "is_frozen", return_value=True):
            ok, msg = dl.update_yt_dlp()
            assert ok is False
            assert ".exe" in msg

        with (
            patch.object(dl, "is_frozen", return_value=False),
            patch.object(
                dl.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 0, stdout="Requirement already satisfied", stderr=""),
            ),
        ):
            ok, msg = dl.update_yt_dlp()
            assert ok is True
            assert "up to date" in msg.lower()

        with (
            patch.object(dl, "is_frozen", return_value=False),
            patch.object(
                dl.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 1, stdout="", stderr="Network unreachable"),
            ),
        ):
            ok, msg = dl.update_yt_dlp()
            assert ok is False
            assert "Network unreachable" in msg

        with (
            patch.object(dl, "is_frozen", return_value=False),
            patch.object(dl.subprocess, "run", side_effect=subprocess.TimeoutExpired(["pip"], 120)),
        ):
            ok, msg = dl.update_yt_dlp()
            assert ok is False
            assert "Update failed" in msg


# ------------------------------------------------------------------
# VideoDownloader Flows (fetch_info, fetch_playlist, fetch_thumbnail, download)
# ------------------------------------------------------------------


class TestVideoDownloaderFlows:
    @pytest.mark.parametrize("bad_url", [None, "", "   ", 12345, "not-a-url"])
    def test_invalid_url_rejected_across_methods(self, bad_url: Any, tmp_path: Path) -> None:
        vd = dl.VideoDownloader()
        try:
            with pytest.raises(dl.InvalidURLError):
                vd.fetch_info(bad_url)
            with pytest.raises(dl.InvalidURLError):
                vd.fetch_playlist(bad_url)
            with pytest.raises(dl.InvalidURLError):
                vd.download(
                    url=bad_url,
                    format_type=dl.FORMAT_MP4,
                    quality=dl.QUALITY_BEST,
                    output_dir=tmp_path,
                )
        finally:
            vd.close()

    def test_fetch_info_normal_live_playlist_unwrap_and_empty_info(self) -> None:
        payloads: list[Any] = [
            {
                "_type": "playlist",
                "entries": [
                    None,
                    {
                        "id": "abc123",
                        "title": "Unwrapped Video",
                        "uploader": "CreatorX",
                        "duration": 125.7,
                        "is_live": False,
                        "thumbnail": "https://img.example.com/t.jpg",
                        "formats": [],
                    },
                ],
            },
            {
                "id": "live1",
                "title": "Live Stream",
                "is_live": True,
                "duration": -5,
                "formats": [],
            },
            {"_type": "playlist", "entries": [None]},
            None,
        ]

        class FakeYDL:
            def __init__(self, _opts: dict[str, Any]) -> None:
                pass

            def __enter__(self) -> FakeYDL:
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(self, _url: str, download: bool = False) -> Any:
                return payloads.pop(0)

        vd = dl.VideoDownloader()
        try:
            with patch.object(dl.yt_dlp, "YoutubeDL", FakeYDL):
                v1 = vd.fetch_info("https://www.youtube.com/watch?v=abc123")
                assert v1.title == "Unwrapped Video"
                assert v1.channel == "CreatorX"
                assert v1.duration_seconds == 125
                assert v1.duration_str == "02:05"
                assert v1.has_playlist_param is True

                v2 = vd.fetch_info("https://www.youtube.com/watch?v=live1")
                assert v2.duration_seconds is None
                assert v2.duration_str == "LIVE"
                assert v2.channel == "Unknown Channel"

                with pytest.raises(dl.InvalidURLError):
                    vd.fetch_info("https://www.youtube.com/playlist?list=EMPTY")

                with pytest.raises(dl.InvalidURLError):
                    vd.fetch_info("https://www.youtube.com/watch?v=missing")
        finally:
            vd.close()

    def test_fetch_playlist_edge_cases(self) -> None:
        vd = dl.VideoDownloader()
        try:
            for bad_max in (0, -5, True, False, "10"):
                with pytest.raises(ValueError):
                    vd.fetch_playlist("https://www.youtube.com/playlist?list=PL1", max_items=bad_max)  # type: ignore[arg-type]

            captured: list[dict[str, Any]] = []

            class FakeYDL:
                def __init__(self, opts: dict[str, Any]) -> None:
                    self.opts = opts
                    captured.append(opts)

                def __enter__(self) -> FakeYDL:
                    return self

                def __exit__(self, *_args: object) -> None:
                    return None

                def extract_info(self, url: str, download: bool = False) -> dict[str, Any]:
                    if "empty" in url:
                        return {
                            "title": "Empty PL",
                            "entries": [
                                None,
                                {"title": "[Private video]", "url": "vid1"},
                                {"title": "[Deleted video]", "url": "vid2"},
                            ],
                        }
                    if "single" in url:
                        return {"id": "single12345", "title": "Solo Clip", "webpage_url": url, "duration": 42}
                    return {
                        "title": "Demo Playlist",
                        "channel": "Demo Channel",
                        "entries": [
                            {
                                "id": "vid11111111",
                                "title": "First Video",
                                "duration": 90,
                                "url": "vid11111111",
                                "thumbnails": [{"url": "https://img.example.com/1.jpg"}],
                            },
                            {"id": "vid22222222", "title": "[Private video]", "duration": 60, "url": "vid22222222"},
                            {"id": "vid33333333", "title": "Third Video", "duration": 120, "url": "vid33333333"},
                        ],
                    }

            with patch.object(dl.yt_dlp, "YoutubeDL", FakeYDL):
                pl = vd.fetch_playlist(
                    "https://www.youtube.com/playlist?list=PL123",
                    max_items=1,
                    cookies_browser="Firefox",
                )
                assert pl.title == "Demo Playlist"
                assert len(pl.entries) == 1
                assert pl.entries[0].url == "https://www.youtube.com/watch?v=vid11111111"
                assert pl.entries[0].thumbnail_url == "https://img.example.com/1.jpg"
                assert captured[-1]["cookiesfrombrowser"] == ("firefox",)

                single_pl = vd.fetch_playlist("https://www.youtube.com/watch?v=single12345")
                assert len(single_pl.entries) == 1
                assert single_pl.entries[0].title == "Solo Clip"

                with pytest.raises(dl.InvalidURLError):
                    vd.fetch_playlist("https://www.youtube.com/playlist?list=empty")
        finally:
            vd.close()

    def test_fetch_thumbnail_success_and_edge_cases(self) -> None:
        buf = BytesIO()
        Image.new("RGB", (64, 64), color=(10, 120, 200)).save(buf, format="PNG")
        valid_png = buf.getvalue()

        vd = dl.VideoDownloader()
        try:
            for bad_size in ((0, 10), (-10, 50), (True, 20), (10,), "240x135"):
                with pytest.raises(ValueError):
                    vd.fetch_thumbnail("https://example.com/a.png", size=bad_size)  # type: ignore[arg-type]

            assert vd.fetch_thumbnail(None) is None
            assert vd.fetch_thumbnail("not-a-url") is None

            # Valid image response
            mock_resp = MagicMock()
            mock_resp.__enter__.return_value = mock_resp
            mock_resp.iter_content.return_value = [b"", valid_png]
            with patch.object(vd._session, "get", return_value=mock_resp):
                img = vd.fetch_thumbnail("https://example.com/ok.png", size=(120, 80))
                assert img is not None
                assert img.size == (120, 80)
                img.close()

            # Corrupt bytes -> None
            mock_corrupt = MagicMock()
            mock_corrupt.__enter__.return_value = mock_corrupt
            mock_corrupt.iter_content.return_value = [b"not an image"]
            with patch.object(vd._session, "get", return_value=mock_corrupt):
                assert vd.fetch_thumbnail("https://example.com/corrupt.png") is None

            # Oversized payload (> 10 MB) -> None
            mock_huge = MagicMock()
            mock_huge.__enter__.return_value = mock_huge
            mock_huge.iter_content.return_value = [b"x" * (dl._MAX_THUMBNAIL_BYTES + 1)]
            with patch.object(vd._session, "get", return_value=mock_huge):
                assert vd.fetch_thumbnail("https://example.com/huge.png") is None

            # Request error -> None
            with patch.object(vd._session, "get", side_effect=requests.ConnectionError("offline")):
                assert vd.fetch_thumbnail("https://example.com/offline.png") is None
        finally:
            vd.close()

    def test_download_validation_progress_cancellation_and_errors(self, tmp_path: Path) -> None:
        vd = dl.VideoDownloader()
        try:
            # Invalid format_type
            with pytest.raises(ValueError):
                vd.download(
                    url="https://www.youtube.com/watch?v=vid11111111",
                    format_type="AVI",
                    quality=dl.QUALITY_BEST,
                    output_dir=tmp_path,
                )

            # Invalid max_height
            with pytest.raises(ValueError):
                vd.download(
                    url="https://www.youtube.com/watch?v=vid11111111",
                    format_type=dl.FORMAT_MP4,
                    quality=dl.QUALITY_BEST,
                    max_height=-720,
                    output_dir=tmp_path,
                )

            # Missing / invalid output_dir
            for bad_dir in ("", None, str(tmp_path / "does_not_exist"), "bad\x00dir", 123):
                with pytest.raises(dl.DownloadError):
                    vd.download(
                        url="https://www.youtube.com/watch?v=vid11111111",
                        format_type=dl.FORMAT_MP4,
                        quality=dl.QUALITY_BEST,
                        output_dir=bad_dir,  # type: ignore[arg-type]
                    )

            # MP3 without FFmpeg -> FFmpegMissingError
            with patch.object(dl, "get_ffmpeg_path", return_value=None):
                with pytest.raises(dl.FFmpegMissingError):
                    vd.download(
                        url="https://www.youtube.com/watch?v=vid11111111",
                        format_type=dl.FORMAT_MP3,
                        quality=dl.BITRATE_192,
                        output_dir=tmp_path,
                    )

            # Successful MP3 download with progress & postprocessor hooks (including weird hook payloads)
            captured: list[dict[str, Any]] = []
            progress_events: list[dl.ProgressInfo] = []

            class FakeYDL:
                def __init__(self, opts: dict[str, Any]) -> None:
                    self.opts = opts
                    captured.append(opts)

                def __enter__(self) -> FakeYDL:
                    return self

                def __exit__(self, *_args: object) -> None:
                    return None

                def extract_info(self, _url: str, download: bool = True) -> dict[str, Any]:
                    for hook in self.opts.get("progress_hooks", []):
                        hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100, "speed": 1024, "eta": 10})
                        hook({"status": "downloading", "downloaded_bytes": -5, "total_bytes": 0, "_percent_str": "\x1b[32m75.5%\x1b[0m"})
                        hook({"status": "downloading", "_percent_str": "nan"})
                        hook({"status": "finished", "filename": str(tmp_path / "song.webm")})
                    for pp_hook in self.opts.get("postprocessor_hooks", []):
                        pp_hook({"status": "started", "info_dict": {"filepath": str(tmp_path / "song.mp3")}})
                    return {"requested_downloads": [{"filepath": str(tmp_path / "song.mp3")}]}

            with (
                patch.object(dl.yt_dlp, "YoutubeDL", FakeYDL),
                patch.object(dl, "get_ffmpeg_path", return_value="C:\\bin\\ffmpeg.exe"),
            ):
                saved = vd.download(
                    url="https://www.youtube.com/watch?v=vid11111111",
                    format_type=dl.FORMAT_MP3,
                    quality=dl.BITRATE_320,
                    audio_bitrate=dl.BITRATE_320,
                    cookies_browser="Chrome",
                    output_dir=tmp_path,
                    on_progress=progress_events.append,
                )
                assert saved == str(tmp_path / "song.mp3")
                assert captured[-1]["postprocessors"][0]["preferredquality"] == "320"
                assert captured[-1]["cookiesfrombrowser"] == ("chrome",)
                assert captured[-1]["ffmpeg_location"] == "C:\\bin"
                assert progress_events[0].percent == pytest.approx(0.5)
                assert progress_events[1].percent == pytest.approx(0.755)
                assert progress_events[2].percent == 0.0
                assert progress_events[-1].status == "finished"

            # Pre-set cancel event
            cancel_ev = threading.Event()
            cancel_ev.set()
            with patch.object(dl, "get_ffmpeg_path", return_value="C:\\bin\\ffmpeg.exe"):
                with pytest.raises(dl.DownloadCancelledError):
                    vd.download(
                        url="https://www.youtube.com/watch?v=vid11111111",
                        format_type=dl.FORMAT_MP4,
                        quality=dl.QUALITY_BEST,
                        output_dir=tmp_path,
                        cancel_event=cancel_ev,
                    )

            # Mid-download cancellation cleans .part file
            part_file = tmp_path / "partial_video.mp4.part"
            part_file.write_bytes(b"half")
            mid_cancel = threading.Event()

            class MidCancelYDL:
                def __init__(self, opts: dict[str, Any]) -> None:
                    self.opts = opts

                def __enter__(self) -> MidCancelYDL:
                    return self

                def __exit__(self, *_args: object) -> None:
                    return None

                def extract_info(self, _url: str, download: bool = True) -> dict[str, Any]:
                    hook = self.opts["progress_hooks"][0]
                    hook({"status": "downloading", "filename": str(tmp_path / "partial_video.mp4"), "downloaded_bytes": 10, "total_bytes": 100})
                    mid_cancel.set()
                    hook({"status": "downloading", "filename": str(tmp_path / "partial_video.mp4"), "downloaded_bytes": 20, "total_bytes": 100})
                    return {}

            with (
                patch.object(dl.yt_dlp, "YoutubeDL", MidCancelYDL),
                patch.object(dl, "get_ffmpeg_path", return_value="C:\\bin\\ffmpeg.exe"),
            ):
                with pytest.raises(dl.DownloadCancelledError):
                    vd.download(
                        url="https://www.youtube.com/watch?v=vid11111111",
                        format_type=dl.FORMAT_MP4,
                        quality=dl.QUALITY_BEST,
                        output_dir=tmp_path,
                        cancel_event=mid_cancel,
                    )
                assert not part_file.exists()

            # yt-dlp DownloadError mapped to NetworkError
            class ErrorYDL:
                def __init__(self, _opts: dict[str, Any]) -> None:
                    pass

                def __enter__(self) -> ErrorYDL:
                    return self

                def __exit__(self, *_args: object) -> None:
                    return None

                def extract_info(self, _url: str, download: bool = True) -> dict[str, Any]:
                    raise yt_dlp.utils.DownloadError("ERROR: connection timed out")

            with (
                patch.object(dl.yt_dlp, "YoutubeDL", ErrorYDL),
                patch.object(dl, "get_ffmpeg_path", return_value="C:\\bin\\ffmpeg.exe"),
            ):
                with pytest.raises(dl.NetworkError):
                    vd.download(
                        url="https://www.youtube.com/watch?v=vid11111111",
                        format_type=dl.FORMAT_MP4,
                        quality=dl.QUALITY_BEST,
                        output_dir=tmp_path,
                    )
        finally:
            vd.close()
