"""Video metadata extraction and downloading backend powered by yt-dlp."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any, Callable
from urllib.parse import urlparse

from PIL import Image, ImageOps
import requests
import yt_dlp


FORMAT_MP4 = "MP4 Video"
FORMAT_MP3 = "MP3 Audio"

QUALITY_BEST = "Best / 1080p"
QUALITY_720 = "720p"
QUALITY_480 = "480p"

QUALITY_HEIGHT_MAP: dict[str, int] = {
    QUALITY_BEST: 1080,
    QUALITY_720: 720,
    QUALITY_480: 480,
}

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_HOST_LABEL_RE = re.compile(r"^[a-zA-Z0-9-]{1,63}$")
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


def is_writable_directory(path: Path) -> bool:
    """Return True if path exists, is a directory, and allows creating files."""
    if not path.exists() or not path.is_dir():
        return False
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=".tubefetch_write_test_", dir=str(path))
        os.close(fd)
        os.unlink(tmp_name)
        return True
    except OSError:
        return False


def is_ffmpeg_available() -> bool:
    """Return True if the ffmpeg executable is discoverable on PATH."""
    return shutil.which("ffmpeg") is not None


def format_duration(seconds: int | float | None) -> str:
    """Format duration in seconds into MM:SS or H:MM:SS."""
    if seconds is None:
        return "Unknown"
    total = int(seconds)
    if total < 0:
        return "Unknown"
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_speed(speed_bytes: float | None) -> str:
    """Format bytes/second into a human-readable download speed string."""
    if not speed_bytes or speed_bytes <= 0:
        return "--"
    units = ("B/s", "KB/s", "MB/s", "GB/s")
    value = float(speed_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            return f"{value:.2f} {unit}" if unit in ("MB/s", "GB/s") else f"{value:.0f} {unit}"
        value /= 1024.0
    return "--"


def format_eta(eta_seconds: int | float | None) -> str:
    """Format ETA in seconds as MM:SS or H:MM:SS."""
    if eta_seconds is None or eta_seconds < 0:
        return "--"
    return format_duration(eta_seconds)


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text).strip()


def _classify_yt_dlp_error(exc: Exception) -> DownloadError:
    """Map yt-dlp and OS/network exceptions to clearer domain exceptions."""
    message = _strip_ansi(str(exc))
    if message.startswith("ERROR:"):
        message = message[len("ERROR:"):].strip()
    lowered = message.lower()

    if "ffmpeg" in lowered or "ffprobe" in lowered or "postprocessing" in lowered:
        return FFmpegMissingError(
            "FFmpeg is missing or could not be executed. Install FFmpeg and add it to your system PATH."
        )

    network_markers = (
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
    if any(marker in lowered for marker in network_markers):
        return NetworkError(
            "Network error while contacting the video server. Please check your internet connection and try again."
        )

    permission_markers = (
        "permission denied",
        "errno 13",
        "winerror 5",
        "read-only file system",
        "no space left on device",
    )
    if any(marker in lowered for marker in permission_markers):
        return DownloadError(
            f"Could not write to the destination folder. Please choose another save location.\n({message})"
        )

    invalid_markers = (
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
    if any(marker in lowered for marker in invalid_markers):
        return InvalidURLError(message)

    return DownloadError(message or "An unexpected error occurred while processing the video.")


class VideoDownloader:
    """Encapsulates metadata fetching, thumbnail loading, and downloading."""

    def fetch_info(self, url: str) -> VideoInfo:
        """Fetch video metadata without downloading the media."""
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

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(cleaned_url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise _classify_yt_dlp_error(exc) from exc
        except Exception as exc:
            raise _classify_yt_dlp_error(exc) from exc

        if not info:
            raise InvalidURLError("Could not retrieve metadata for the provided URL.")

        if info.get("_type") == "playlist" and info.get("entries") is not None:
            first_entry = next((e for e in info["entries"] if e), None)
            if not first_entry:
                raise InvalidURLError("The provided playlist does not contain any downloadable videos.")
            info = first_entry

        duration_seconds = info.get("duration")
        duration_str = "LIVE" if info.get("is_live") else format_duration(duration_seconds)

        channel = (
            info.get("channel")
            or info.get("uploader")
            or info.get("creator")
            or "Unknown Channel"
        )

        return VideoInfo(
            url=cleaned_url,
            title=str(info.get("title") or "Untitled Video"),
            channel=str(channel),
            duration_seconds=int(duration_seconds) if isinstance(duration_seconds, (int, float)) else None,
            duration_str=duration_str,
            thumbnail_url=info.get("thumbnail"),
            webpage_url=str(info.get("webpage_url") or cleaned_url),
            video_id=str(info.get("id") or ""),
        )

    def fetch_thumbnail(
        self,
        thumbnail_url: str | None,
        size: tuple[int, int] = (240, 135),
    ) -> Image.Image | None:
        """Download and resize a video thumbnail as a PIL Image."""
        if not thumbnail_url or not is_valid_url(thumbnail_url):
            return None
        try:
            with requests.get(
                thumbnail_url,
                headers=_BROWSER_HEADERS,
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
        except Exception:
            return None

    def download(
        self,
        *,
        url: str,
        format_type: str,
        quality: str,
        output_dir: str,
        on_progress: Callable[[ProgressInfo], None] | None = None,
    ) -> str:
        """Download the requested video or audio and return the saved file path."""
        cleaned_url = url.strip()
        if not is_valid_url(cleaned_url):
            raise InvalidURLError("Please enter a valid video URL before downloading.")

        dest_path = Path(output_dir) if output_dir else Path()
        if not output_dir or not dest_path.exists() or not dest_path.is_dir():
            raise DownloadError("Please select a valid destination folder.")
        if not is_writable_directory(dest_path):
            raise DownloadError(
                "The selected save folder is not writable. Please choose another Save Location."
            )

        ffmpeg_installed = is_ffmpeg_available()

        if format_type == FORMAT_MP3 and not ffmpeg_installed:
            raise FFmpegMissingError(
                "FFmpeg is required to extract and convert audio to MP3.\n\n"
                "Please install FFmpeg (e.g. `winget install Gyan.FFmpeg`) and restart the app."
            )

        final_filepath: dict[str, str] = {"path": ""}

        def progress_hook(data: dict[str, Any]) -> None:
            status = data.get("status", "")
            if status == "downloading":
                downloaded = data.get("downloaded_bytes") or 0
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                if total > 0:
                    ratio = max(0.0, min(1.0, float(downloaded) / float(total)))
                else:
                    raw_pct = _strip_ansi(str(data.get("_percent_str") or "0")).rstrip("%")
                    try:
                        ratio = max(0.0, min(1.0, float(raw_pct) / 100.0))
                    except ValueError:
                        ratio = 0.0

                speed_str = format_speed(data.get("speed"))
                eta_str = format_eta(data.get("eta"))
                percent_str = f"{ratio * 100:.1f}%"

                if on_progress:
                    on_progress(
                        ProgressInfo(
                            status="downloading",
                            percent=ratio,
                            percent_str=percent_str,
                            speed_str=speed_str,
                            eta_str=eta_str,
                            message="Downloading media...",
                        )
                    )
            elif status == "finished":
                filename = data.get("filename")
                if filename:
                    final_filepath["path"] = str(filename)
                if on_progress:
                    post_msg = (
                        "Converting to MP3..."
                        if format_type == FORMAT_MP3
                        else "Finalizing file..."
                    )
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
            ydl_opts["format"] = "bestaudio/best"
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ]
        else:
            max_height = QUALITY_HEIGHT_MAP.get(quality, 1080)
            if ffmpeg_installed:
                ydl_opts["format"] = (
                    f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={max_height}]+bestaudio/"
                    f"best[height<={max_height}][ext=mp4]/"
                    f"best[height<={max_height}]/best"
                )
                ydl_opts["merge_output_format"] = "mp4"
            else:
                # Without FFmpeg, fall back to the best single-stream MP4 available
                ydl_opts["format"] = (
                    f"best[height<={max_height}][ext=mp4]/"
                    f"best[height<={max_height}]/"
                    f"best[ext=mp4]/best"
                )

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(cleaned_url, download=True)
                if not final_filepath["path"] and info:
                    prepared = ydl.prepare_filename(info)
                    if format_type == FORMAT_MP3:
                        prepared = str(Path(prepared).with_suffix(".mp3"))
                    elif ffmpeg_installed:
                        prepared = str(Path(prepared).with_suffix(".mp4"))
                    final_filepath["path"] = prepared
        except yt_dlp.utils.DownloadError as exc:
            raise _classify_yt_dlp_error(exc) from exc
        except DownloadError:
            raise
        except Exception as exc:
            raise _classify_yt_dlp_error(exc) from exc

        if on_progress:
            on_progress(
                ProgressInfo(
                    status="finished",
                    percent=1.0,
                    percent_str="100.0%",
                    speed_str="--",
                    eta_str="00:00",
                    message="Download complete!",
                )
            )

        return final_filepath["path"] or str(dest_path)
