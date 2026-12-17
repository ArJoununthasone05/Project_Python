"""Video metadata extraction, playlist parsing, and downloading backend powered by yt-dlp."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import TYPE_CHECKING, Any, TypeGuard
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageOps, UnidentifiedImageError

from app_paths import find_ffmpeg_executable, is_frozen
from logger import get_logger

if TYPE_CHECKING:
    import requests

_log = get_logger("downloader")
_import_lock = threading.Lock()
_yt_dlp_mod: Any = None
_requests_mod: Any = None


def _get_yt_dlp() -> Any:
    """Lazily import yt_dlp on first use to keep GUI startup fast."""
    global _yt_dlp_mod
    if _yt_dlp_mod is None:
        with _import_lock:
            if _yt_dlp_mod is None:
                import yt_dlp as _mod

                _yt_dlp_mod = _mod
    return _yt_dlp_mod


def _get_requests() -> Any:
    """Lazily import requests on first use to keep GUI startup fast."""
    global _requests_mod
    if _requests_mod is None:
        with _import_lock:
            if _requests_mod is None:
                import requests as _mod

                _requests_mod = _mod
    return _requests_mod


def warmup_backend() -> None:
    """Pre-import heavy network modules off the GUI thread after startup."""
    _get_yt_dlp()
    _get_requests()


def __getattr__(name: str) -> Any:
    if name == "yt_dlp":
        return _get_yt_dlp()
    if name == "requests":
        return _get_requests()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


FORMAT_MP4 = "MP4 Video"
FORMAT_MP3 = "MP3 Audio"

QUALITY_BEST = "Best Available"
QUALITY_2160 = "2160p (4K)"
QUALITY_1440 = "1440p (2K)"
QUALITY_1080 = "1080p (Full HD)"
QUALITY_720 = "720p (HD)"
QUALITY_480 = "480p"
QUALITY_360 = "360p"

DEFAULT_VIDEO_QUALITIES: list[str] = [
    QUALITY_BEST,
    QUALITY_2160,
    QUALITY_1440,
    QUALITY_1080,
    QUALITY_720,
    QUALITY_480,
    QUALITY_360,
]

QUALITY_HEIGHT_MAP: dict[str, int | None] = {
    QUALITY_BEST: None,
    "Best / 1080p": 1080,
    QUALITY_2160: 2160,
    QUALITY_1440: 1440,
    QUALITY_1080: 1080,
    QUALITY_720: 720,
    QUALITY_480: 480,
    QUALITY_360: 360,
}

BITRATE_320 = "320 kbps"
BITRATE_192 = "192 kbps"
BITRATE_128 = "128 kbps"

AUDIO_BITRATE_OPTIONS: list[str] = [
    BITRATE_320,
    BITRATE_192,
    BITRATE_128,
]

AUDIO_BITRATE_MAP: dict[str, str] = {
    BITRATE_320: "320",
    BITRATE_192: "192",
    BITRATE_128: "128",
}

COOKIE_BROWSER_NONE = "None (Default)"
COOKIE_BROWSER_OPTIONS: list[str] = [
    COOKIE_BROWSER_NONE,
    "Chrome",
    "Edge",
    "Firefox",
    "Brave",
    "Opera",
]

COOKIE_BROWSER_MAP: dict[str, str | None] = {
    COOKIE_BROWSER_NONE: None,
    "Chrome": "chrome",
    "Edge": "edge",
    "Firefox": "firefox",
    "Brave": "brave",
    "Opera": "opera",
}

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_HOST_LABEL_RE = re.compile(r"^[a-zA-Z0-9-]{1,63}$")
_HEIGHT_IN_LABEL_RE = re.compile(r"(\d{3,4})p", re.IGNORECASE)
_MAX_THUMBNAIL_BYTES = 10 * 1024 * 1024  # 10 MB safety cap
_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}


class DownloadError(Exception):
    """Base exception for downloader failures."""


class InvalidURLError(DownloadError):
    """Raised when the provided URL is invalid or unsupported."""


class NetworkError(DownloadError):
    """Raised when a network or connection error occurs."""


class FFmpegMissingError(DownloadError):
    """Raised when FFmpeg is required for an operation but not installed."""


class DownloadCancelledError(DownloadError):
    """Raised when the user cancels an active download."""


@dataclass
class QualityOption:
    """Represents a selectable video resolution with optional estimated size."""

    display_label: str
    short_label: str
    height: int | None
    estimated_bytes: int | None = None
    fps: int | None = None
    stream_height: int | None = None


@dataclass
class VideoInfo:
    """Metadata extracted from a video URL."""

    url: str
    title: str
    channel: str
    duration_seconds: int | None
    duration_str: str
    thumbnail_url: str | None
    webpage_url: str
    video_id: str
    available_qualities: list[QualityOption] = field(default_factory=list)
    audio_estimated_bytes: int | None = None
    has_playlist_param: bool = False


@dataclass
class PlaylistEntry:
    """Represents a single video item inside a fetched playlist."""

    url: str
    title: str
    channel: str
    duration_str: str
    video_id: str
    thumbnail_url: str | None = None


@dataclass
class PlaylistInfo:
    """Metadata and items extracted from a playlist URL."""

    title: str
    channel: str
    url: str
    entries: list[PlaylistEntry]


@dataclass
class ProgressInfo:
    """Normalized progress update emitted during downloads."""

    status: str
    percent: float  # 0.0 to 1.0
    percent_str: str
    speed_str: str
    eta_str: str
    message: str


def is_valid_url(url: str) -> bool:
    """Return True if the string is a valid HTTP(S) URL (YouTube, TikTok, etc.)."""
    if not isinstance(url, str):
        return False
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        return False
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    hostname = parsed.hostname
    if not hostname or "." not in hostname or hostname.startswith(".") or hostname.endswith("."):
        return False
    labels = hostname.split(".")
    if len(labels) < 2 or any(
        not label or label.startswith("-") or label.endswith("-") or not _HOST_LABEL_RE.match(label)
        for label in labels
    ):
        return False
    return True


def has_playlist_context(url: str) -> bool:
    """Return True if the URL contains a playlist reference (pure playlist or watch+list)."""
    if not is_valid_url(url):
        return False
    parsed = urlparse(url.strip())
    qs = parse_qs(parsed.query)
    if qs.get("list"):
        return True
    lowered_path = parsed.path.lower()
    return "/playlist" in lowered_path or "/sets/" in lowered_path


def is_pure_playlist_url(url: str) -> bool:
    """Return True if the URL points directly to a playlist page rather than a single video."""
    if not is_valid_url(url):
        return False
    parsed = urlparse(url.strip())
    lowered_path = parsed.path.lower().rstrip("/")
    qs = parse_qs(parsed.query)
    if lowered_path.endswith("/playlist") and qs.get("list"):
        return True
    if "/sets/" in lowered_path:
        return True
    return False


def is_writable_directory(path: Path | str) -> bool:
    """Return True if path exists, is a directory, and allows creating files."""
    if not isinstance(path, (Path, str)):
        return False
    raw = str(path).strip()
    if not raw:
        return False
    try:
        target = Path(raw)
        if not target.exists() or not target.is_dir():
            return False
        fd, tmp_name = tempfile.mkstemp(prefix=".deviofetch_write_test_", dir=str(target))
        os.close(fd)
        os.unlink(tmp_name)
        return True
    except (OSError, ValueError):
        return False


_ffmpeg_cache_lock = threading.Lock()
_ffmpeg_path_cache: str | None = None
_ffmpeg_checked: bool = False


def get_ffmpeg_path(*, refresh: bool = False) -> str | None:
    """Return path to ffmpeg executable (bundled bin/ or PATH), cached."""
    global _ffmpeg_path_cache, _ffmpeg_checked
    with _ffmpeg_cache_lock:
        if refresh or not _ffmpeg_checked:
            _ffmpeg_path_cache = find_ffmpeg_executable()
            _ffmpeg_checked = True
            _log.info("FFmpeg detection: %s", _ffmpeg_path_cache or "Not found")
        return _ffmpeg_path_cache


def is_ffmpeg_available(*, refresh: bool = False) -> bool:
    """Return True if the ffmpeg executable is discoverable (cached)."""
    return get_ffmpeg_path(refresh=refresh) is not None


_js_runtimes_lock = threading.Lock()
_js_runtimes_cache: dict[str, dict[str, str | None]] | None = None
_JS_RUNTIME_BINS: tuple[tuple[str, str], ...] = (
    ("deno", "deno"),
    ("node", "node"),
    ("bun", "bun"),
    ("quickjs", "qjs"),
    ("quickjs", "quickjs"),
)


def get_available_js_runtimes(*, refresh: bool = False) -> dict[str, dict[str, str | None]]:
    """Detect installed JS runtimes supported by yt-dlp's YouTube challenge solver (cached)."""
    global _js_runtimes_cache
    with _js_runtimes_lock:
        if refresh or _js_runtimes_cache is None:
            found: dict[str, dict[str, str | None]] = {}
            for runtime_key, exe_name in _JS_RUNTIME_BINS:
                if runtime_key in found:
                    continue
                resolved = shutil.which(exe_name)
                if resolved:
                    found[runtime_key] = {"path": resolved}
            _js_runtimes_cache = found
            _log.info("JS runtimes detected: %s", ", ".join(found.keys()) or "None")
        return {k: dict(v) for k, v in _js_runtimes_cache.items()}


def resolve_cookie_browser(selection: str | None) -> str | None:
    """Convert UI browser label or slug into a yt-dlp cookiesfrombrowser name."""
    if not isinstance(selection, str) or not selection.strip():
        return None
    if selection in COOKIE_BROWSER_MAP:
        return COOKIE_BROWSER_MAP[selection]
    lowered = selection.strip().lower()
    if lowered in {"chrome", "edge", "firefox", "brave", "opera"}:
        return lowered
    return None


def get_yt_dlp_version() -> str:
    """Return currently installed yt-dlp version string."""
    ydl_mod = _get_yt_dlp()
    return str(getattr(ydl_mod.version, "__version__", "unknown"))


def update_yt_dlp() -> tuple[bool, str]:
    """Upgrade yt-dlp via pip when running from source Python."""
    if is_frozen():
        return (
            False,
            "Automatic pip updates are unavailable in the standalone .exe build.\n"
            "Download the latest DevioFetch release to update yt-dlp.",
        )

    _log.info("Attempting yt-dlp upgrade via pip")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        _log.error("yt-dlp update process failed: %s", exc, exc_info=True)
        return False, f"Update failed: {exc}"

    output = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    if proc.returncode != 0:
        _log.error("pip upgrade yt-dlp exited %s: %s", proc.returncode, stderr or output)
        return False, stderr or output or "pip returned a non-zero exit code."

    if "already satisfied" in output.lower() and "successfully installed" not in output.lower():
        return True, f"yt-dlp is already up to date ({get_yt_dlp_version()})."

    _log.info("yt-dlp upgraded successfully via pip")
    return True, "yt-dlp updated successfully. Restart DevioFetch to apply the new version."


def build_video_format_selector(max_height: int | None, ffmpeg_installed: bool) -> str:
    """Build a yt-dlp format selector string for MP4 downloads."""
    if max_height is not None:
        if isinstance(max_height, bool) or not isinstance(max_height, int) or max_height <= 0:
            raise ValueError("max_height must be a positive integer or None")
    if ffmpeg_installed:
        if max_height is None:
            return (
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio/"
                "best[ext=mp4]/best"
            )
        return (
            f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]/"
            f"bestvideo[height<={max_height}]+bestaudio/"
            f"best[height<={max_height}][ext=mp4]/"
            f"best[height<={max_height}]/best"
        )
    if max_height is None:
        return "best[ext=mp4]/best"
    return (
        f"best[height<={max_height}][ext=mp4]/"
        f"best[height<={max_height}]/"
        f"best[ext=mp4]/best"
    )


def _is_finite_number(value: Any) -> TypeGuard[int | float]:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _to_positive_float(value: Any) -> float | None:
    if _is_finite_number(value) and value > 0:
        return float(value)
    return None


def format_duration(seconds: int | float | None) -> str:
    """Format duration in seconds into MM:SS or H:MM:SS."""
    if not _is_finite_number(seconds) or seconds < 0:
        return "Unknown"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_filesize(num_bytes: int | float | None) -> str:
    """Format a byte count into a readable string (e.g., '145.2 MB')."""
    value = _to_positive_float(num_bytes)
    if value is None:
        return "--"
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit in ("B", "KB"):
                return f"{value:.0f} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return "--"


def format_speed(speed_bytes: int | float | None) -> str:
    """Format bytes/second into a human-readable download speed string."""
    value = _to_positive_float(speed_bytes)
    if value is None:
        return "--"
    units = ("B/s", "KB/s", "MB/s", "GB/s")
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            return f"{value:.2f} {unit}" if unit in ("MB/s", "GB/s") else f"{value:.0f} {unit}"
        value /= 1024.0
    return "--"


def format_eta(eta_seconds: int | float | None) -> str:
    """Format ETA in seconds as MM:SS or H:MM:SS."""
    if not _is_finite_number(eta_seconds):
        return "--"
    assert eta_seconds is not None
    if eta_seconds < 0:
        return "--"
    return format_duration(eta_seconds)


def resolution_short_label(height: int) -> str:
    """Return a clean human-friendly resolution label for a pixel height."""
    if isinstance(height, bool) or not isinstance(height, int) or height <= 0:
        raise ValueError("height must be a positive integer")
    if height >= 4320:
        return f"{height}p (8K)"
    if height >= 2160:
        return f"{height}p (4K)"
    if height >= 1440:
        return f"{height}p (2K)"
    if height >= 1080:
        return f"{height}p (Full HD)"
    if height >= 720:
        return f"{height}p (HD)"
    return f"{height}p"


def parse_height_from_quality(quality_label: str | None) -> int | None:
    """Extract numeric height from any quality label, or None for 'Best Available'."""
    if not isinstance(quality_label, str) or not quality_label.strip():
        return None
    if quality_label in QUALITY_HEIGHT_MAP:
        return QUALITY_HEIGHT_MAP[quality_label]
    if quality_label.strip().lower().startswith("best"):
        return None
    match = _HEIGHT_IN_LABEL_RE.search(quality_label)
    if match:
        return int(match.group(1))
    return None


def clean_quality_label(quality_label: str | None) -> str:
    """Strip estimated size suffix (e.g. ' • ~120 MB') for compact history badges."""
    if not isinstance(quality_label, str):
        return ""
    if "•" in quality_label:
        return quality_label.split("•", 1)[0].strip()
    return quality_label.strip()


def _estimate_stream_bytes(fmt: dict[str, Any], duration: int | float | None) -> int | None:
    if not isinstance(fmt, dict):
        return None
    size = _to_positive_float(fmt.get("filesize")) or _to_positive_float(fmt.get("filesize_approx"))
    if size is not None:
        return int(size)
    tbr = (
        _to_positive_float(fmt.get("tbr"))
        or _to_positive_float(fmt.get("vbr"))
        or _to_positive_float(fmt.get("abr"))
    )
    dur = _to_positive_float(duration)
    if tbr is not None and dur is not None:
        return int((tbr * 1000.0 / 8.0) * dur)
    return None


def _extract_quality_options(
    info: dict[str, Any],
    ffmpeg_installed: bool,
) -> tuple[list[QualityOption], int | None]:
    """Build real available resolution options and estimated audio size from yt-dlp info."""
    if not isinstance(info, dict):
        info = {}
    raw_formats = info.get("formats")
    formats = [f for f in raw_formats if isinstance(f, dict)] if isinstance(raw_formats, list) else []
    duration = info.get("duration")

    best_audio_bytes: int | None = None
    best_audio_score = -1.0
    for fmt in formats:
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        if vcodec == "none" and acodec and acodec != "none":
            abr = _to_positive_float(fmt.get("abr")) or _to_positive_float(fmt.get("tbr")) or 0.0
            ext_bonus = 20.0 if fmt.get("ext") == "m4a" else 0.0
            score = abr + ext_bonus
            if score > best_audio_score:
                best_audio_score = score
                best_audio_bytes = _estimate_stream_bytes(fmt, duration)

    # Pick best video stream candidate per standard nominal resolution
    # (using min(width, height) for portrait/vertical videos like Shorts & TikTok)
    best_by_res: dict[int, tuple[tuple[int, float, float], dict[str, Any], int]] = {}
    for fmt in formats:
        vcodec = fmt.get("vcodec")
        acodec = fmt.get("acodec")
        raw_height = fmt.get("height")
        raw_width = fmt.get("width")
        if (
            not vcodec
            or vcodec == "none"
            or isinstance(raw_height, bool)
            or not isinstance(raw_height, int)
            or raw_height < 144
        ):
            continue
        is_progressive = bool(acodec and acodec != "none")
        if not ffmpeg_installed and not is_progressive:
            continue

        if not isinstance(raw_width, bool) and isinstance(raw_width, int) and raw_width >= 144:
            nominal_res = min(raw_width, raw_height)
        else:
            nominal_res = raw_height

        ext_pref = 1 if fmt.get("ext") == "mp4" else 0
        fps = _to_positive_float(fmt.get("fps")) or 0.0
        tbr = _to_positive_float(fmt.get("tbr")) or _to_positive_float(fmt.get("vbr")) or 0.0
        video_score = (ext_pref, fps, tbr)

        existing = best_by_res.get(nominal_res)
        if existing is None or video_score > existing[0]:
            best_by_res[nominal_res] = (video_score, fmt, raw_height)

    options: list[QualityOption] = []
    for nominal_res in sorted(best_by_res.keys(), reverse=True):
        _, fmt, raw_height = best_by_res[nominal_res]
        is_progressive = bool(fmt.get("acodec") and fmt.get("acodec") != "none")
        vid_bytes = _estimate_stream_bytes(fmt, duration)
        if vid_bytes is not None and not is_progressive and best_audio_bytes is not None:
            total_bytes: int | None = vid_bytes + best_audio_bytes
        else:
            total_bytes = vid_bytes

        fps_val = _to_positive_float(fmt.get("fps"))
        fps_int = int(round(fps_val)) if fps_val is not None and fps_val >= 48 else None
        short = resolution_short_label(nominal_res)
        if fps_int:
            short = f"{short} {fps_int}fps"

        if total_bytes:
            display = f"{short} • ~{format_filesize(total_bytes)}"
        else:
            display = short

        options.append(
            QualityOption(
                display_label=display,
                short_label=short,
                height=nominal_res,
                estimated_bytes=total_bytes,
                fps=fps_int,
                stream_height=raw_height,
            )
        )

    if not options:
        fallback_bytes = _estimate_stream_bytes(info, duration)
        display = (
            f"{QUALITY_BEST} • ~{format_filesize(fallback_bytes)}"
            if fallback_bytes
            else QUALITY_BEST
        )
        options.append(
            QualityOption(
                display_label=display,
                short_label=QUALITY_BEST,
                height=None,
                estimated_bytes=fallback_bytes,
            )
        )

    return options, best_audio_bytes


def _strip_ansi(text: str) -> str:
    if not isinstance(text, str):
        return ""
    return _ANSI_RE.sub("", text).strip()


_COOKIE_MARKERS: tuple[str, ...] = (
    "could not copy chrome cookie database",
    "could not find chrome cookies",
    "failed to decrypt with dpapi",
    "cookie database",
    "cookiesfrombrowser",
)

_FORBIDDEN_MARKERS: tuple[str, ...] = (
    "http error 403",
    "403: forbidden",
    "status code 403",
)

_NETWORK_MARKERS: tuple[str, ...] = (
    "unable to download webpage",
    "unable to download api page",
    "unable to download video data",
    "urlopen error",
    "getaddrinfo failed",
    "name or service not known",
    "temporary failure in name resolution",
    "connection reset",
    "connection refused",
    "connection aborted",
    "timed out",
    "network is unreachable",
    "no route to host",
    "ssl",
    "failed to resolve",
    "proxy error",
    "transporterror",
    "remotedisconnected",
    "max retries exceeded",
)

_PERMISSION_MARKERS: tuple[str, ...] = (
    "permission denied",
    "errno 13",
    "winerror 5",
    "read-only file system",
    "no space left on device",
)

_INVALID_URL_MARKERS: tuple[str, ...] = (
    "unsupported url",
    "is not a valid url",
    "incomplete youtube id",
    "video unavailable",
    "private video",
    "this video is private",
    "this video is unavailable",
    "video is no longer available",
    "sign in to confirm",
    "login required",
    "members-only",
    "not available in your country",
    "account associated with this video has been terminated",
    "http error 404",
    "status code 404",
)


def _classify_yt_dlp_error(exc: Exception) -> DownloadError:
    """Map yt-dlp and OS/network exceptions to clearer domain exceptions."""
    if isinstance(exc, DownloadError):
        return exc

    message = _strip_ansi(str(exc))
    if message.startswith("ERROR:"):
        message = message[len("ERROR:"):].strip()
    lowered = message.lower()

    if "ffmpeg" in lowered or "ffprobe" in lowered or "postprocessing" in lowered:
        return FFmpegMissingError(
            "FFmpeg is missing or could not be executed. Install FFmpeg and add it to your system PATH."
        )

    if any(marker in lowered for marker in _COOKIE_MARKERS):
        return DownloadError(
            "Could not read cookies from the selected browser.\n\n"
            "On Windows, close Chrome/Edge while downloading, or switch Browser Cookies "
            "to Firefox or None in Settings."
        )

    if any(marker in lowered for marker in _FORBIDDEN_MARKERS):
        return DownloadError(
            "Access denied by the media server (HTTP 403 Forbidden).\n\n"
            "Some protected or newly uploaded videos require an authenticated session. "
            "Enable Browser Cookies in Settings (close Chrome, Edge, or Brave before downloading, "
            "or use Firefox), or try updating yt-dlp."
        )

    if any(marker in lowered for marker in _NETWORK_MARKERS):
        return NetworkError(
            "Network error while contacting the video server. Please check your internet connection and try again."
        )

    if any(marker in lowered for marker in _PERMISSION_MARKERS):
        return DownloadError(
            f"Could not write to the destination folder. Please choose another save location.\n({message})"
        )

    if any(marker in lowered for marker in _INVALID_URL_MARKERS):
        return InvalidURLError(message)

    return DownloadError(message or "An unexpected error occurred while processing the video.")


def _parse_progress_ratio(data: dict[str, Any]) -> float:
    """Compute normalized [0.0, 1.0] download progress ratio from a yt-dlp hook dict."""
    downloaded = _to_positive_float(data.get("downloaded_bytes")) or 0.0
    total = (
        _to_positive_float(data.get("total_bytes"))
        or _to_positive_float(data.get("total_bytes_estimate"))
        or 0.0
    )
    if total > 0:
        return max(0.0, min(1.0, downloaded / total))
    raw_pct = _strip_ansi(str(data.get("_percent_str") or "0")).rstrip("%")
    try:
        parsed_pct = float(raw_pct)
        return max(0.0, min(1.0, parsed_pct / 100.0)) if math.isfinite(parsed_pct) else 0.0
    except ValueError:
        return 0.0


def _validate_destination_dir(output_dir: str | Path) -> Path:
    """Validate that output_dir exists, is a directory, and is writable."""
    if not isinstance(output_dir, (str, Path)) or not str(output_dir).strip():
        raise DownloadError("Please select a valid destination folder.")
    try:
        dest_path = Path(str(output_dir).strip())
        exists_dir = dest_path.exists() and dest_path.is_dir()
    except (OSError, ValueError) as exc:
        raise DownloadError("Please select a valid destination folder.") from exc
    if not exists_dir:
        raise DownloadError("Please select a valid destination folder.")
    if not is_writable_directory(dest_path):
        raise DownloadError(
            "The selected save folder is not writable. Please choose another Save Location."
        )
    return dest_path


def _build_download_ydl_opts(
    *,
    dest_path: Path,
    format_type: str,
    quality: str,
    max_height: int | None,
    audio_bitrate: str,
    ffmpeg_installed: bool,
    progress_hook: Callable[[dict[str, Any]], None],
    postprocessor_hook: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Build yt-dlp options dictionary for an MP4 or MP3 download."""
    ydl_opts: dict[str, Any] = {
        "outtmpl": str(dest_path / "%(title).180B.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 20,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
        "restrictfilenames": False,
        "windowsfilenames": True,
    }
    if format_type == FORMAT_MP3:
        bitrate_num = AUDIO_BITRATE_MAP.get(audio_bitrate, "192")
        ydl_opts["format"] = "bestaudio/best"
        ydl_opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": bitrate_num,
            }
        ]
    else:
        resolved_height = max_height if max_height is not None else parse_height_from_quality(quality)
        ydl_opts["format"] = build_video_format_selector(resolved_height, ffmpeg_installed)
        if ffmpeg_installed:
            ydl_opts["merge_output_format"] = "mp4"
    return ydl_opts


def _resolve_downloaded_filepath(
    ydl: Any,
    info: dict[str, Any] | None,
    current_path: str,
    *,
    format_type: str,
    ffmpeg_installed: bool,
) -> str:
    """Resolve the final output file path from yt-dlp info or fallback filename preparation."""
    if isinstance(info, dict):
        req_dls = info.get("requested_downloads") or []
        if req_dls and isinstance(req_dls[0], dict) and req_dls[0].get("filepath"):
            return str(req_dls[0]["filepath"])
        if not current_path:
            prepared = str(ydl.prepare_filename(info))
            if format_type == FORMAT_MP3:
                return str(Path(prepared).with_suffix(".mp3"))
            if ffmpeg_installed:
                return str(Path(prepared).with_suffix(".mp4"))
            return prepared
    return current_path


def _cleanup_partial_files(paths: set[str]) -> None:
    """Remove leftover temporary .part / .ytdl files after a cancelled download."""
    candidates: set[Path] = set()
    for raw in paths:
        if not isinstance(raw, str) or not raw:
            continue
        try:
            p = Path(raw)
        except ValueError:
            continue
        candidates.add(p)
        if not raw.endswith(".part"):
            candidates.add(Path(f"{raw}.part"))
        if not raw.endswith(".ytdl"):
            candidates.add(Path(f"{raw}.ytdl"))

    for cand in candidates:
        try:
            if cand.exists() and cand.is_file() and (
                cand.name.endswith(".part")
                or cand.name.endswith(".ytdl")
                or ".part-Frag" in cand.name
            ):
                cand.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass


class VideoDownloader:
    """Encapsulates metadata fetching, playlist parsing, thumbnail loading, and downloading."""

    def __init__(self) -> None:
        self._session_obj: requests.Session | None = None

    @property
    def _session(self) -> requests.Session:
        if self._session_obj is None:
            req_mod = _get_requests()
            session: requests.Session = req_mod.Session()
            session.headers.update(_BROWSER_HEADERS)
            self._session_obj = session
        return self._session_obj

    def close(self) -> None:
        """Close the pooled HTTP session cleanly if it was created."""
        session = self._session_obj
        if session is None:
            return
        self._session_obj = None
        req_mod = _get_requests()
        try:
            session.close()
        except (OSError, req_mod.RequestException) as exc:
            _log.debug("Ignoring HTTP session close error: %s", exc)

    def _apply_common_ydl_opts(
        self,
        ydl_opts: dict[str, Any],
        *,
        cookies_browser: str | None = None,
    ) -> None:
        ffmpeg_path = get_ffmpeg_path()
        if ffmpeg_path:
            ydl_opts["ffmpeg_location"] = str(Path(ffmpeg_path).parent)
        js_runtimes = get_available_js_runtimes()
        if js_runtimes:
            ydl_opts["js_runtimes"] = js_runtimes
            ydl_opts["remote_components"] = ["ejs:github"]
        browser_slug = resolve_cookie_browser(cookies_browser)
        if browser_slug:
            _log.info("Using cookies from browser: %s", browser_slug)
            ydl_opts["cookiesfrombrowser"] = (browser_slug,)

    def _extract_ydl_info(
        self,
        url: str,
        ydl_opts: dict[str, Any],
        *,
        context: str,
    ) -> Any:
        """Run yt-dlp metadata extraction with unified domain error classification."""
        ydl_mod = _get_yt_dlp()
        try:
            with ydl_mod.YoutubeDL(ydl_opts) as ydl:
                return ydl.extract_info(url, download=False)
        except ydl_mod.utils.DownloadError as exc:
            _log.error("%s yt-dlp error for %s: %s", context, url, exc, exc_info=True)
            raise _classify_yt_dlp_error(exc) from exc
        except (ydl_mod.utils.YoutubeDLError, OSError, ValueError, KeyError, RuntimeError) as exc:
            _log.error("%s error for %s: %s", context, url, exc, exc_info=True)
            raise _classify_yt_dlp_error(exc) from exc

    def fetch_info(self, url: str, *, cookies_browser: str | None = None) -> VideoInfo:
        """Fetch video metadata and available qualities without downloading the media."""
        if not isinstance(url, str):
            raise InvalidURLError("Please enter a valid video URL (starting with http:// or https://).")
        cleaned_url = url.strip()
        if not is_valid_url(cleaned_url):
            raise InvalidURLError("Please enter a valid video URL (starting with http:// or https://).")

        ydl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
            "socket_timeout": 15,
        }
        self._apply_common_ydl_opts(ydl_opts, cookies_browser=cookies_browser)
        info = self._extract_ydl_info(cleaned_url, ydl_opts, context="fetch_info")

        if not isinstance(info, dict) or not info:
            raise InvalidURLError("Could not retrieve metadata for the provided URL.")

        was_playlist = info.get("_type") == "playlist"
        if was_playlist and info.get("entries") is not None:
            raw_entries = info.get("entries")
            first_entry = (
                next((e for e in raw_entries if isinstance(e, dict) and e), None)
                if isinstance(raw_entries, list)
                else None
            )
            if not first_entry:
                raise InvalidURLError("The provided playlist does not contain any downloadable videos.")
            info = first_entry

        duration_seconds = info.get("duration")
        duration_int = (
            int(duration_seconds)
            if _is_finite_number(duration_seconds) and duration_seconds >= 0
            else None
        )
        duration_str = "LIVE" if info.get("is_live") else format_duration(duration_seconds)

        channel = (
            info.get("channel")
            or info.get("uploader")
            or info.get("creator")
            or "Unknown Channel"
        )

        qualities, audio_bytes = _extract_quality_options(info, is_ffmpeg_available())

        return VideoInfo(
            url=cleaned_url,
            title=str(info.get("title") or "Untitled Video"),
            channel=str(channel),
            duration_seconds=duration_int,
            duration_str=duration_str,
            thumbnail_url=info.get("thumbnail") if isinstance(info.get("thumbnail"), str) else None,
            webpage_url=str(info.get("webpage_url") or cleaned_url),
            video_id=str(info.get("id") or ""),
            available_qualities=qualities,
            audio_estimated_bytes=audio_bytes,
            has_playlist_param=was_playlist or has_playlist_context(cleaned_url),
        )

    def fetch_playlist(
        self,
        url: str,
        max_items: int = 150,
        *,
        cookies_browser: str | None = None,
    ) -> PlaylistInfo:
        """Quickly fetch playlist entries using flat extraction."""
        if isinstance(max_items, bool) or not isinstance(max_items, int) or max_items <= 0:
            raise ValueError("max_items must be a positive integer")
        if not isinstance(url, str):
            raise InvalidURLError("Please enter a valid playlist or video URL.")
        cleaned_url = url.strip()
        if not is_valid_url(cleaned_url):
            raise InvalidURLError("Please enter a valid playlist or video URL.")

        ydl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": False,
            "extract_flat": "in_playlist",
            "skip_download": True,
            "socket_timeout": 20,
            "playlistend": max_items,
        }
        self._apply_common_ydl_opts(ydl_opts, cookies_browser=cookies_browser)
        info = self._extract_ydl_info(cleaned_url, ydl_opts, context="fetch_playlist")

        if not isinstance(info, dict) or not info:
            raise InvalidURLError("Could not retrieve playlist metadata.")

        raw_entries = info.get("entries")
        if raw_entries is None:
            # Single video URL passed to playlist loader -> wrap as 1-item playlist
            raw_entries = [info]
            playlist_title = str(info.get("title") or "Single Video")
        else:
            playlist_title = str(info.get("title") or "Untitled Playlist")

        playlist_channel = str(
            info.get("channel") or info.get("uploader") or "Playlist"
        )

        entries: list[PlaylistEntry] = []
        for raw in raw_entries:
            if not isinstance(raw, dict):
                continue
            title = str(raw.get("title") or "").strip()
            if title in {"[Private video]", "[Deleted video]"}:
                continue

            vid_id = str(raw.get("id") or "").strip()
            entry_url = str(raw.get("webpage_url") or raw.get("url") or "").strip()
            if entry_url and not is_valid_url(entry_url):
                # Flat YouTube extractor often stores bare 11-char video ID in `url`
                if vid_id:
                    entry_url = f"https://www.youtube.com/watch?v={vid_id}"
                else:
                    entry_url = f"https://www.youtube.com/watch?v={entry_url}"
            if not entry_url or not is_valid_url(entry_url):
                continue

            thumb_url = raw.get("thumbnail")
            if not thumb_url and isinstance(raw.get("thumbnails"), list) and raw["thumbnails"]:
                last_thumb = raw["thumbnails"][-1]
                if isinstance(last_thumb, dict):
                    thumb_url = last_thumb.get("url")

            entries.append(
                PlaylistEntry(
                    url=entry_url,
                    title=title or f"Video {vid_id or len(entries) + 1}",
                    channel=str(
                        raw.get("channel")
                        or raw.get("uploader")
                        or playlist_channel
                    ),
                    duration_str=format_duration(raw.get("duration")),
                    video_id=vid_id,
                    thumbnail_url=thumb_url,
                )
            )
            if len(entries) >= max_items:
                break

        if not entries:
            raise InvalidURLError("No downloadable videos were found in this playlist.")

        return PlaylistInfo(
            title=playlist_title,
            channel=playlist_channel,
            url=cleaned_url,
            entries=entries,
        )

    def fetch_thumbnail(
        self,
        thumbnail_url: str | None,
        size: tuple[int, int] = (240, 135),
    ) -> Image.Image | None:
        """Download and resize a video thumbnail as a PIL Image."""
        if (
            not isinstance(size, tuple)
            or len(size) != 2
            or any(isinstance(d, bool) or not isinstance(d, int) or d <= 0 for d in size)
        ):
            raise ValueError("size must be a 2-tuple of positive integers")
        if not thumbnail_url or not is_valid_url(thumbnail_url):
            return None
        req_mod = _get_requests()
        try:
            with self._session.get(
                thumbnail_url,
                timeout=10,
                stream=True,
            ) as response:
                response.raise_for_status()
                chunks: list[bytes] = []
                total_read = 0
                for chunk in response.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total_read += len(chunk)
                    if total_read > _MAX_THUMBNAIL_BYTES:
                        return None
                    chunks.append(chunk)
                raw_bytes = b"".join(chunks)

            with Image.open(BytesIO(raw_bytes)) as img:
                rgb_img = img.convert("RGB")
                try:
                    return ImageOps.fit(rgb_img, size, method=Image.Resampling.LANCZOS)
                finally:
                    rgb_img.close()
        except (
            req_mod.RequestException,
            UnidentifiedImageError,
            Image.DecompressionBombError,
            OSError,
            ValueError,
        ) as exc:
            _log.debug("Thumbnail download/decode failed for %s: %s", thumbnail_url, exc)
            return None

    def download(
        self,
        *,
        url: str,
        format_type: str,
        quality: str,
        output_dir: str | Path,
        max_height: int | None = None,
        audio_bitrate: str = BITRATE_192,
        cookies_browser: str | None = None,
        cancel_event: threading.Event | None = None,
        on_progress: Callable[[ProgressInfo], None] | None = None,
    ) -> str:
        """Download the requested video or audio and return the saved file path."""
        if not isinstance(url, str):
            raise InvalidURLError("Please enter a valid video URL before downloading.")
        cleaned_url = url.strip()
        if not is_valid_url(cleaned_url):
            raise InvalidURLError("Please enter a valid video URL before downloading.")

        if format_type not in {FORMAT_MP4, FORMAT_MP3}:
            raise ValueError(f"Unsupported format_type: {format_type!r}")
        if max_height is not None:
            if isinstance(max_height, bool) or not isinstance(max_height, int) or max_height <= 0:
                raise ValueError("max_height must be a positive integer or None")

        dest_path = _validate_destination_dir(output_dir)
        ffmpeg_installed = is_ffmpeg_available()

        if format_type == FORMAT_MP3 and not ffmpeg_installed:
            raise FFmpegMissingError(
                "FFmpeg is required to extract and convert audio to MP3.\n\n"
                "Install FFmpeg (e.g., winget install Gyan.FFmpeg) and restart DevioFetch."
            )

        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("Download cancelled by user.")

        final_filepath: dict[str, str] = {"path": ""}
        seen_temp_files: set[str] = set()

        def check_cancelled() -> None:
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("Download cancelled by user.")

        def progress_hook(data: dict[str, Any]) -> None:
            check_cancelled()
            if not isinstance(data, dict):
                return
            for key in ("filename", "tmpfilename"):
                val = data.get(key)
                if val:
                    seen_temp_files.add(str(val))

            status = data.get("status", "")
            if status == "downloading":
                ratio = _parse_progress_ratio(data)
                if on_progress:
                    on_progress(
                        ProgressInfo(
                            status="downloading",
                            percent=ratio,
                            percent_str=f"{ratio * 100:.1f}%",
                            speed_str=format_speed(data.get("speed")),
                            eta_str=format_eta(data.get("eta")),
                            message="Downloading media...",
                        )
                    )
            elif status == "finished":
                filename = data.get("filename")
                if filename:
                    final_filepath["path"] = str(filename)
                if on_progress:
                    post_msg = "Converting to MP3..." if format_type == FORMAT_MP3 else "Finalizing file..."
                    on_progress(
                        ProgressInfo(
                            status="postprocessing",
                            percent=1.0,
                            percent_str="100.0%",
                            speed_str="--",
                            eta_str="00:00",
                            message=post_msg,
                        )
                    )

        def postprocessor_hook(data: dict[str, Any]) -> None:
            check_cancelled()
            pp_status = data.get("status", "")
            info_dict = data.get("info_dict") or {}
            filepath = info_dict.get("filepath")
            if filepath:
                final_filepath["path"] = str(filepath)
            if pp_status == "started" and on_progress:
                msg = (
                    "Converting audio to MP3..."
                    if format_type == FORMAT_MP3
                    else "Merging video and audio streams..."
                )
                on_progress(
                    ProgressInfo(
                        status="postprocessing",
                        percent=1.0,
                        percent_str="100.0%",
                        speed_str="--",
                        eta_str="--",
                        message=msg,
                    )
                )

        ydl_opts = _build_download_ydl_opts(
            dest_path=dest_path,
            format_type=format_type,
            quality=quality,
            max_height=max_height,
            audio_bitrate=audio_bitrate,
            ffmpeg_installed=ffmpeg_installed,
            progress_hook=progress_hook,
            postprocessor_hook=postprocessor_hook,
        )
        self._apply_common_ydl_opts(ydl_opts, cookies_browser=cookies_browser)

        ydl_mod = _get_yt_dlp()
        try:
            with ydl_mod.YoutubeDL(ydl_opts) as ydl:
                check_cancelled()
                info = ydl.extract_info(cleaned_url, download=True)
                final_filepath["path"] = _resolve_downloaded_filepath(
                    ydl,
                    info,
                    final_filepath["path"],
                    format_type=format_type,
                    ffmpeg_installed=ffmpeg_installed,
                )
        except DownloadCancelledError:
            _log.info("Download cancelled by user: %s", cleaned_url)
            _cleanup_partial_files(seen_temp_files)
            raise
        except ydl_mod.utils.DownloadError as exc:
            if cancel_event and cancel_event.is_set():
                _cleanup_partial_files(seen_temp_files)
                raise DownloadCancelledError("Download cancelled by user.") from exc
            _log.error("Download yt-dlp error for %s: %s", cleaned_url, exc, exc_info=True)
            raise _classify_yt_dlp_error(exc) from exc
        except DownloadError:
            raise
        except (ydl_mod.utils.YoutubeDLError, OSError, ValueError, KeyError, RuntimeError) as exc:
            if cancel_event and cancel_event.is_set():
                _cleanup_partial_files(seen_temp_files)
                raise DownloadCancelledError("Download cancelled by user.") from exc
            _log.error("Download error for %s: %s", cleaned_url, exc, exc_info=True)
            raise _classify_yt_dlp_error(exc) from exc

        if on_progress:
            on_progress(
                ProgressInfo(
                    status="finished",
                    percent=1.0,
                    percent_str="100.0%",
                    speed_str="--",
                    eta_str="00:00",
                    message="Download complete.",
                )
            )

        return final_filepath["path"] or str(dest_path)
