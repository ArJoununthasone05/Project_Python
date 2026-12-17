"""DevioFetch — Main application shell, sidebar navigation, and shared coordinator."""

from __future__ import annotations

from collections.abc import Callable
import ctypes
import os
import sys
import threading
import tkinter as tk
from tkinter import messagebox
from typing import TYPE_CHECKING, Any, Literal
import uuid

# PyInstaller --windowed builds on Windows set sys.stdout/sys.stderr to None;
# redirect to os.devnull before importing GUI/network libraries that may write warnings.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import customtkinter as ctk
from PIL import Image, ImageOps, ImageTk, UnidentifiedImageError

from app_paths import APP_ICON_ICO, APP_ICON_PNG
from downloader import (
    AUDIO_BITRATE_OPTIONS,
    BITRATE_192,
    COOKIE_BROWSER_NONE,
    COOKIE_BROWSER_OPTIONS,
    DEFAULT_VIDEO_QUALITIES,
    FORMAT_MP3,
    FORMAT_MP4,
    QUALITY_BEST,
    VideoDownloader,
    is_ffmpeg_available,
    warmup_backend,
)
from history_manager import HistoryManager
from logger import close_logging, get_logger, setup_logging
from settings_manager import DEFAULT_SETTINGS, SettingsManager, resolve_save_dir
from theme import (
    COLOR_ACCENT,
    COLOR_ACCENT_BRIGHT,
    COLOR_ACCENT_SOFT,
    COLOR_BG,
    COLOR_BORDER,
    COLOR_BTN_SECONDARY_HOVER,
    COLOR_NAV_HOVER,
    COLOR_SIDEBAR,
    COLOR_SUCCESS,
    COLOR_SUCCESS_BG,
    COLOR_SURFACE,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    COLOR_WARNING,
    COLOR_WARNING_BG,
    CONTROL_RADIUS,
    FONT_FAMILY,
    THUMBNAIL_RADIUS,
    THUMBNAIL_SIZE,
    ToolTip,
    open_in_file_manager,
    open_media_file,
    sanitize_geometry,
)
from ui_icons import build_app_icons
from views.downloader_view import DownloaderView
from views.models import QueueItem

if TYPE_CHECKING:
    from views.history_view import HistoryView
    from views.queue_view import QueueView
    from views.settings_view import SettingsView

WINDOWS_APP_ID = "DevioFetch.VideoDownloader.App.1"
_log = get_logger("app")


def _configure_windows_taskbar_id() -> None:
    """Set explicit AppUserModelID so Windows Taskbar uses our custom app icon."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
        except (AttributeError, OSError) as exc:
            _log.debug("Could not set Windows AppUserModelID: %s", exc)


class VideoDownloaderApp(ctk.CTk):
    """Main CustomTkinter window coordinating modular lazy-loaded views."""

    def __init__(self) -> None:
        setup_logging()
        _configure_windows_taskbar_id()

        self.settings_manager = SettingsManager()
        self.settings = self.settings_manager.load()

        appearance = str(self.settings.get("appearance_mode", "Dark"))
        if appearance not in {"Dark", "Light"}:
            appearance = "Dark"
        ctk.set_appearance_mode(appearance)
        ctk.set_default_color_theme("blue")

        super().__init__()

        self.title("DevioFetch — Video & Audio Downloader")
        max_w = max(960, int(self.winfo_screenwidth() * 0.92))
        max_h = max(700, int(self.winfo_screenheight() * 0.86))
        self.geometry(
            sanitize_geometry(
                self.settings.get("window_geometry"),
                max_width=max_w,
                max_height=max_h,
            )
        )
        self.minsize(960, 700)
        self.configure(fg_color=COLOR_BG)

        self.downloader = VideoDownloader()
        self.history_manager = HistoryManager()

        # Shared state across views
        self.saved_video_quality = str(self.settings.get("quality") or QUALITY_BEST)
        self.saved_audio_bitrate = str(self.settings.get("audio_bitrate") or BITRATE_192)
        if self.saved_audio_bitrate not in AUDIO_BITRATE_OPTIONS:
            self.saved_audio_bitrate = BITRATE_192

        self.ffmpeg_available = is_ffmpeg_available()
        self._closing = threading.Event()
        self._active_view = ""
        self._current_view_widget: ctk.CTkBaseClass | None = None
        self._font_cache: dict[tuple[int, str], ctk.CTkFont] = {}
        self._window_icon_photo: ImageTk.PhotoImage | None = None

        self.queue_items: list[QueueItem] = []
        self._queue_urls: set[str] = set()
        self._queue_by_id: dict[str, QueueItem] = {}

        # Lazy view instances
        self.downloader_view: DownloaderView
        self.queue_view: QueueView | None = None
        self.history_view: HistoryView | None = None
        self.settings_view: SettingsView | None = None

        # Shared Tkinter variables initialized from persisted settings
        self.save_dir_var = tk.StringVar(value=resolve_save_dir(self.settings.get("save_dir")))

        saved_fmt = self.settings.get("format_type", FORMAT_MP4)
        if saved_fmt not in (FORMAT_MP4, FORMAT_MP3):
            saved_fmt = FORMAT_MP4
        self.format_var = tk.StringVar(value=saved_fmt)
        self.quality_var = tk.StringVar(
            value=self.saved_audio_bitrate if saved_fmt == FORMAT_MP3 else self.saved_video_quality
        )

        saved_cookie = str(self.settings.get("cookies_browser") or COOKIE_BROWSER_NONE)
        if saved_cookie not in COOKIE_BROWSER_OPTIONS:
            saved_cookie = COOKIE_BROWSER_NONE
        self.cookies_browser_var = tk.StringVar(value=saved_cookie)

        self.queue_format_var = tk.StringVar(value=saved_fmt)
        self.queue_quality_var = tk.StringVar(
            value=self.saved_audio_bitrate
            if saved_fmt == FORMAT_MP3
            else (
                self.saved_video_quality
                if self.saved_video_quality in DEFAULT_VIDEO_QUALITIES
                else QUALITY_BEST
            )
        )

        self.history_search_var = tk.StringVar(value="")
        self.history_filter_var = tk.StringVar(value="All")

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.icons = build_app_icons(
            APP_ICON_PNG,
            thumbnail_size=THUMBNAIL_SIZE,
            thumbnail_radius=THUMBNAIL_RADIUS,
        )
        self._apply_window_icon()
        self.after(250, self._apply_window_icon)

        self._build_layout()
        self._bind_shortcuts()
        self.show_view("downloader")
        self.after(150, self._schedule_backend_warmup)
        _log.info("DevioFetch started (appearance=%s, ffmpeg=%s)", appearance, self.ffmpeg_available)

    def _schedule_backend_warmup(self) -> None:
        if not self._closing.is_set():
            threading.Thread(target=warmup_backend, daemon=True).start()

    # ------------------------------------------------------------------
    # Shared Utilities (used by all views)
    # ------------------------------------------------------------------

    def font(self, size: int, weight: Literal["normal", "bold"] = "normal") -> ctk.CTkFont:
        safe_size = max(1, size)
        key = (safe_size, weight)
        cached = self._font_cache.get(key)
        if cached is None:
            cached = ctk.CTkFont(family=FONT_FAMILY, size=safe_size, weight=weight)
            self._font_cache[key] = cached
        return cached

    def schedule_ui(self, callback: Callable[..., Any], *args: Any) -> None:
        """Safely marshal a callback from a worker thread onto the Tk main thread."""
        if self._closing.is_set():
            return

        def _invoke() -> None:
            if self._closing.is_set():
                return
            try:
                if not self.winfo_exists():
                    return
            except tk.TclError:
                return
            callback(*args)

        try:
            self.after(0, _invoke)
        except (tk.TclError, RuntimeError):
            pass

    def persist_settings(self, extra: dict[str, Any] | None = None) -> None:
        """Save current user preferences to settings.json."""
        payload: dict[str, Any] = {
            "appearance_mode": self.theme_switch_var.get(),
            "save_dir": self.save_dir_var.get(),
            "format_type": self.format_var.get(),
            "quality": self.saved_video_quality,
            "audio_bitrate": self.saved_audio_bitrate,
            "cookies_browser": self.cookies_browser_var.get(),
        }
        if extra:
            payload.update(extra)
        try:
            self.settings_manager.save(payload)
        except OSError as exc:
            _log.warning("Could not persist settings: %s", exc)

    def reset_preferences_to_defaults(self) -> None:
        """Restore appearance, format, quality, save dir, and cookies to defaults."""
        self.set_appearance_mode(str(DEFAULT_SETTINGS["appearance_mode"]))
        self.save_dir_var.set(resolve_save_dir(""))
        self.format_var.set(str(DEFAULT_SETTINGS["format_type"]))
        self.saved_video_quality = str(DEFAULT_SETTINGS["quality"])
        self.saved_audio_bitrate = str(DEFAULT_SETTINGS["audio_bitrate"])
        self.cookies_browser_var.set(COOKIE_BROWSER_NONE)
        self.downloader_view.sync_option_controls()
        self.notify_save_dir_changed()
        self.persist_settings()
        _log.info("User preferences reset to defaults")

    def _apply_window_icon(self) -> None:
        if self._closing.is_set():
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        if sys.platform == "win32" and APP_ICON_ICO.exists():
            try:
                self.iconbitmap(default=str(APP_ICON_ICO))
                self.iconbitmap(str(APP_ICON_ICO))
                return
            except tk.TclError:
                pass

        if APP_ICON_PNG.exists():
            try:
                if self._window_icon_photo is None:
                    with Image.open(APP_ICON_PNG) as raw_icon:
                        resized = ImageOps.fit(
                            raw_icon.convert("RGBA"),
                            (64, 64),
                            method=Image.Resampling.LANCZOS,
                        )
                    self._window_icon_photo = ImageTk.PhotoImage(resized)
                    resized.close()
                self.wm_iconphoto(True, self._window_icon_photo)
            except (tk.TclError, OSError, UnidentifiedImageError, ValueError) as exc:
                _log.debug("Could not apply PNG window icon: %s", exc)

    # ------------------------------------------------------------------
    # Layout & Sidebar Construction
    # ------------------------------------------------------------------

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()

        self.main_container = ctk.CTkFrame(self, fg_color=COLOR_BG)
        self.main_container.grid(row=0, column=1, sticky="nsew", padx=26, pady=20)
        self.main_container.grid_columnconfigure(0, weight=1)
        self.main_container.grid_rowconfigure(0, weight=1)

        # Build only the landing Downloader view eagerly; other views build lazily
        self.downloader_view = DownloaderView(self.main_container, self)
        self.downloader_view.grid(row=0, column=0, sticky="nsew")

    def _build_sidebar(self) -> None:
        self.sidebar = ctk.CTkFrame(
            self,
            width=242,
            corner_radius=0,
            fg_color=COLOR_SIDEBAR,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(7, weight=1)
        self.sidebar.grid_columnconfigure(0, weight=1)

        ctk.CTkFrame(self.sidebar, width=1, fg_color=COLOR_BORDER).place(
            relx=1.0, rely=0.0, relheight=1.0, anchor="ne"
        )

        # Brand Header
        brand_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand_frame.grid(row=0, column=0, padx=20, pady=(24, 24), sticky="ew")

        if self.icons.has_custom_brand:
            badge_box = ctk.CTkFrame(
                brand_frame,
                width=46,
                height=46,
                corner_radius=12,
                fg_color=COLOR_SURFACE,
                border_width=1,
                border_color=COLOR_BORDER,
            )
            badge_box.pack(side="left")
            badge_box.pack_propagate(False)
            ctk.CTkLabel(badge_box, text="", image=self.icons.brand, fg_color="transparent").place(
                relx=0.5, rely=0.5, anchor="center"
            )
        else:
            ctk.CTkLabel(
                brand_frame,
                text="",
                image=self.icons.brand,
                width=42,
                height=42,
                corner_radius=12,
                fg_color=COLOR_ACCENT,
            ).pack(side="left")

        brand_text = ctk.CTkFrame(brand_frame, fg_color="transparent")
        brand_text.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(
            brand_text,
            text="DevioFetch",
            font=self.font(19, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand_text,
            text="MEDIA DOWNLOADER",
            font=self.font(9, "bold"),
            text_color=COLOR_ACCENT_BRIGHT,
            anchor="w",
        ).pack(anchor="w", pady=(1, 0))

        ctk.CTkLabel(
            self.sidebar,
            text="NAVIGATION",
            font=self.font(10, "bold"),
            text_color=COLOR_TEXT_MUTED,
            anchor="w",
        ).grid(row=1, column=0, padx=22, pady=(0, 8), sticky="w")

        self._nav_items: dict[str, tuple[ctk.CTkFrame, ctk.CTkButton, ctk.CTkImage, ctk.CTkImage]] = {}
        nav_specs = [
            ("downloader", "  Downloader", self.icons.nav_dl_active, self.icons.nav_dl_idle, 2, "Downloader (Ctrl+1)"),
            ("queue", "  Queue", self.icons.nav_queue_active, self.icons.nav_queue_idle, 3, "Queue (Ctrl+2)"),
            ("history", "  History", self.icons.nav_hist_active, self.icons.nav_hist_idle, 4, "History (Ctrl+3)"),
            ("settings", "  Settings", self.icons.nav_settings_active, self.icons.nav_settings_idle, 5, "Settings (Ctrl+4)"),
        ]
        for key, label, active_icon, idle_icon, row_idx, tip in nav_specs:
            row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
            row.grid(row=row_idx, column=0, padx=14, pady=(0, 6), sticky="ew")
            row.grid_columnconfigure(1, weight=1)

            ind = ctk.CTkFrame(row, width=4, height=24, corner_radius=2, fg_color="transparent")
            ind.grid(row=0, column=0, padx=(0, 6))

            btn = ctk.CTkButton(
                row,
                text=label,
                image=idle_icon,
                compound="left",
                anchor="w",
                height=42,
                corner_radius=CONTROL_RADIUS,
                font=self.font(13, "bold"),
                fg_color="transparent",
                hover_color=COLOR_NAV_HOVER,
                text_color=COLOR_TEXT_SECONDARY,
                command=lambda k=key: self.show_view(k),
            )
            btn.grid(row=0, column=1, sticky="ew")
            ToolTip(btn, tip)
            self._nav_items[key] = (ind, btn, active_icon, idle_icon)

        # Bottom Section: FFmpeg Status & Theme Toggle
        bottom_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        bottom_frame.grid(row=8, column=0, padx=18, pady=(0, 22), sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)

        ffmpeg_text = "●  FFmpeg Ready" if self.ffmpeg_available else "▲  FFmpeg Not Found"
        ffmpeg_fg = COLOR_SUCCESS_BG if self.ffmpeg_available else COLOR_WARNING_BG
        ffmpeg_text_color = COLOR_SUCCESS if self.ffmpeg_available else COLOR_WARNING

        self.ffmpeg_badge = ctk.CTkButton(
            bottom_frame,
            text=ffmpeg_text,
            anchor="w",
            height=34,
            corner_radius=CONTROL_RADIUS,
            fg_color=ffmpeg_fg,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            text_color=ffmpeg_text_color,
            font=self.font(12, "bold"),
            command=self._show_ffmpeg_info,
        )
        self.ffmpeg_badge.grid(row=0, column=0, pady=(0, 14), sticky="ew")
        ToolTip(self.ffmpeg_badge, "Verify FFmpeg availability")

        ctk.CTkFrame(bottom_frame, height=1, fg_color=COLOR_BORDER).grid(
            row=1, column=0, pady=(0, 14), sticky="ew"
        )

        ctk.CTkLabel(
            bottom_frame,
            text="APPEARANCE",
            font=self.font(10, "bold"),
            text_color=COLOR_TEXT_MUTED,
            anchor="w",
        ).grid(row=2, column=0, padx=2, pady=(0, 8), sticky="w")

        initial_mode = str(self.settings.get("appearance_mode", "Dark"))
        if initial_mode not in {"Dark", "Light"}:
            initial_mode = "Dark"
        self.theme_switch_var = ctk.StringVar(value=initial_mode)
        self.theme_switch = ctk.CTkSwitch(
            bottom_frame,
            text="Dark Mode" if initial_mode == "Dark" else "Light Mode",
            variable=self.theme_switch_var,
            onvalue="Dark",
            offvalue="Light",
            progress_color=COLOR_ACCENT,
            button_color="#FFFFFF",
            button_hover_color="#E2E8F0",
            fg_color=COLOR_BORDER,
            font=self.font(13, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            command=self._toggle_appearance_mode,
        )
        self.theme_switch.grid(row=3, column=0, padx=2, sticky="w")
        self.theme_switch._bg_canvas.bind("<Button-1>", self.theme_switch.toggle)

    def _bind_shortcuts(self) -> None:
        """Bind global keyboard shortcuts for fast navigation between views."""
        self.bind("<Control-Key-1>", lambda _e: self.show_view("downloader"))
        self.bind("<Control-Key-2>", lambda _e: self.show_view("queue"))
        self.bind("<Control-Key-3>", lambda _e: self.show_view("history"))
        self.bind("<Control-Key-4>", lambda _e: self.show_view("settings"))

    # ------------------------------------------------------------------
    # Lazy View Accessors & Navigation
    # ------------------------------------------------------------------

    def _ensure_queue_view(self) -> QueueView:
        if self.queue_view is None:
            from views.queue_view import QueueView

            self.queue_view = QueueView(self.main_container, self)
            self.queue_view.grid(row=0, column=0, sticky="nsew")
        return self.queue_view

    def _ensure_history_view(self) -> HistoryView:
        if self.history_view is None:
            from views.history_view import HistoryView

            self.history_view = HistoryView(self.main_container, self)
            self.history_view.grid(row=0, column=0, sticky="nsew")
        return self.history_view

    def _ensure_settings_view(self) -> SettingsView:
        if self.settings_view is None:
            from views.settings_view import SettingsView

            self.settings_view = SettingsView(self.main_container, self)
            self.settings_view.grid(row=0, column=0, sticky="nsew")
        return self.settings_view

    @staticmethod
    def _raise_view(widget: ctk.CTkBaseClass) -> None:
        """Raise the actual widget gridded inside main_container (handling CTkScrollableFrame)."""
        outer: tk.Misc = getattr(widget, "_parent_frame", widget)
        outer.tkraise()

    def show_view(self, view_name: str) -> None:
        if view_name == self._active_view and self._current_view_widget is not None:
            return

        self._active_view = view_name

        target_frame: ctk.CTkBaseClass
        if view_name == "queue":
            qv = self._ensure_queue_view()
            if qv.is_dirty:
                qv.render_list()
            target_frame = qv
        elif view_name == "history":
            hv = self._ensure_history_view()
            hv.refresh(reset_limit=False)
            target_frame = hv
        elif view_name == "settings":
            sv = self._ensure_settings_view()
            sv.refresh_status()
            target_frame = sv
        else:
            target_frame = self.downloader_view

        self._raise_view(target_frame)
        self._current_view_widget = target_frame

        for key, (ind, btn, active_icon, idle_icon) in self._nav_items.items():
            if key == view_name:
                ind.configure(fg_color=COLOR_ACCENT_BRIGHT)
                btn.configure(fg_color=COLOR_ACCENT_SOFT, text_color=COLOR_ACCENT_BRIGHT, image=active_icon)
            else:
                ind.configure(fg_color="transparent")
                btn.configure(fg_color="transparent", text_color=COLOR_TEXT_SECONDARY, image=idle_icon)

    def set_appearance_mode(self, mode: str) -> None:
        """Apply Dark or Light mode across all views and persist to settings.json."""
        normalized = "Dark" if str(mode).strip().lower() == "dark" else "Light"
        want_dark = normalized == "Dark"
        if (
            ctk.get_appearance_mode().lower() == normalized.lower()
            and self.theme_switch_var.get() == normalized
            and bool(self.theme_switch._check_state) is want_dark
        ):
            return
        if bool(self.theme_switch._check_state) is not want_dark:
            if want_dark:
                self.theme_switch.select()
            else:
                self.theme_switch.deselect()
        if self.theme_switch_var.get() != normalized:
            self.theme_switch_var.set(normalized)
        ctk.set_appearance_mode(normalized)
        self.theme_switch.configure(text="Dark Mode" if want_dark else "Light Mode")
        self.persist_settings({"appearance_mode": normalized})
        _log.info("Appearance mode changed to %s", normalized)

    def _toggle_appearance_mode(self) -> None:
        self.set_appearance_mode(self.theme_switch_var.get())

    def refresh_ffmpeg_badge(self) -> bool:
        self.ffmpeg_available = is_ffmpeg_available(refresh=True)
        if self.ffmpeg_available:
            self.ffmpeg_badge.configure(
                text="●  FFmpeg Ready",
                fg_color=COLOR_SUCCESS_BG,
                text_color=COLOR_SUCCESS,
            )
        else:
            self.ffmpeg_badge.configure(
                text="▲  FFmpeg Not Found",
                fg_color=COLOR_WARNING_BG,
                text_color=COLOR_WARNING,
            )
        return self.ffmpeg_available

    def _show_ffmpeg_info(self) -> None:
        if self.refresh_ffmpeg_badge():
            messagebox.showinfo(
                "FFmpeg Status",
                "FFmpeg is detected and operational.\n\n"
                "Available capabilities:\n"
                "• High-resolution MP4 stream merging (1080p, 2K, 4K)\n"
                "• MP3 audio extraction (128, 192, and 320 kbps)",
            )
        else:
            messagebox.showwarning(
                "FFmpeg Not Found",
                "FFmpeg was not detected on the system PATH or in the bundled bin directory.\n\n"
                "• Progressive MP4 downloads remain available (typically up to 720p).\n"
                "• MP3 audio extraction and 1080p/2K/4K stream merging require FFmpeg.\n\n"
                "To install on Windows, run:\nwinget install Gyan.FFmpeg\n\n"
                "Select this status indicator again once installation is complete.",
            )

    # ------------------------------------------------------------------
    # Cross-View Coordinator Methods
    # ------------------------------------------------------------------

    def is_single_busy(self) -> bool:
        return self.downloader_view.is_busy

    def is_queue_busy(self) -> bool:
        return self.queue_view.is_busy if self.queue_view is not None else False

    def set_downloader_status(self, text: str, color: str | tuple[str, str]) -> None:
        self.downloader_view.set_status(text, color)

    def update_queue_nav_badge(self) -> None:
        count = len(self.queue_items)
        label = f"  Queue ({count})" if count > 0 else "  Queue"
        _, btn, _, _ = self._nav_items["queue"]
        btn.configure(text=label)

    def get_queue_item(self, item_id: str) -> QueueItem | None:
        """O(1) lookup of a queued item by ID."""
        return self._queue_by_id.get(item_id)

    def remove_queue_item(self, item_id: str) -> bool:
        """Remove a single item from the queue while keeping O(1) indexes synced."""
        target = self._queue_by_id.pop(item_id, None)
        if target is None:
            return False
        self._queue_urls.discard(target.url)
        self.queue_items = [item for item in self.queue_items if item.item_id != item_id]
        if self.queue_view is not None:
            self.queue_view.mark_dirty()
        return True

    def clear_done_queue_items(self) -> int:
        """Remove all completed items from the queue and return how many were removed."""
        kept: list[QueueItem] = []
        removed = 0
        for item in self.queue_items:
            if item.status == "Done":
                self._queue_urls.discard(item.url)
                self._queue_by_id.pop(item.item_id, None)
                removed += 1
            else:
                kept.append(item)
        self.queue_items = kept
        if removed > 0 and self.queue_view is not None:
            self.queue_view.mark_dirty()
        return removed

    def clear_queue_items(self) -> None:
        """Remove all items from the queue and reset O(1) lookup indexes."""
        self.queue_items.clear()
        self._queue_urls.clear()
        self._queue_by_id.clear()
        if self.queue_view is not None:
            self.queue_view.mark_dirty()

    def add_video_to_queue(
        self,
        *,
        url: str,
        title: str,
        channel: str,
        duration_str: str,
        rerender: bool = True,
    ) -> bool:
        if not isinstance(url, str) or not url.strip():
            return False
        if url in self._queue_urls:
            return False
        item = QueueItem(
            item_id=str(uuid.uuid4()),
            url=url,
            title=title,
            channel=channel,
            duration_str=duration_str,
            selected=True,
            status="Pending",
            check_var=None,
        )
        self.queue_items.append(item)
        self._queue_urls.add(url)
        self._queue_by_id[item.item_id] = item
        if rerender:
            if self.queue_view is not None:
                self.queue_view.render_list()
            else:
                self.update_queue_nav_badge()
        elif self.queue_view is not None:
            self.queue_view.mark_dirty()
        return True

    def open_url_in_queue(self, url: str, *, auto_load: bool = True) -> None:
        qv = self._ensure_queue_view()
        self.show_view("queue")
        qv.load_url(url, auto_start_load=auto_load)

    def load_url_into_queue(self, url: str, *, switch_to_queue: bool = False) -> None:
        qv = self._ensure_queue_view()
        if switch_to_queue:
            self.show_view("queue")
        qv.start_playlist_load(url)

    def open_url_in_downloader(self, url: str) -> None:
        if self.downloader_view.is_busy:
            messagebox.showinfo(
                "Operation in Progress",
                "Wait for the active task to finish before loading another URL.",
            )
            return
        self.show_view("downloader")
        self.downloader_view.load_and_fetch(url)

    def notify_history_updated(self) -> None:
        if self._active_view == "history" and self.history_view is not None:
            self.history_view.refresh()

    def notify_save_dir_changed(self) -> None:
        if self.queue_view is not None:
            self.queue_view.update_summary()

    def play_file(self, file_path: str) -> None:
        try:
            if not open_media_file(file_path):
                messagebox.showwarning(
                    "File Unavailable",
                    "The selected file could not be found on disk.",
                )
                if self.history_view is not None and self._active_view == "history":
                    self.history_view.refresh()
        except OSError as exc:
            _log.error("Failed to open media file %s: %s", file_path, exc)
            messagebox.showerror("Unable to Open File", f"Failed to open the media file:\n{exc}")

    def open_location(self, file_path: str, save_dir: str) -> None:
        try:
            if not open_in_file_manager(file_path, save_dir):
                messagebox.showwarning(
                    "Location Unavailable",
                    "The file or destination directory could not be found.",
                )
        except OSError as exc:
            _log.error("Failed to open location (%s, %s): %s", file_path, save_dir, exc)
            messagebox.showerror("Unable to Open Location", f"Failed to open File Explorer:\n{exc}")

    # ------------------------------------------------------------------
    # Clean Shutdown
    # ------------------------------------------------------------------

    def _on_close(self) -> None:
        if self.history_view is not None:
            self.history_view.cancel_pending_timers()

        try:
            if self.state() == "normal":
                scale = max(0.5, float(self._get_window_scaling()))
                w = int(round(self.winfo_width() / scale))
                h = int(round(self.winfo_height() / scale))
                if w >= 900 and h >= 650:
                    self.persist_settings({"window_geometry": f"{w}x{h}"})
                else:
                    self.persist_settings()
            else:
                self.persist_settings()
        except (tk.TclError, OSError, ValueError) as exc:
            _log.debug("Could not persist window geometry on close: %s", exc)

        self.downloader_view.cancel_active()
        if self.queue_view is not None:
            self.queue_view.cancel_active()
        self._closing.set()
        self.downloader.close()
        _log.info("DevioFetch closed cleanly")
        self.destroy()

    def destroy(self) -> None:
        if hasattr(self, "downloader_view"):
            self.downloader_view.cancel_active()
        queue_view = getattr(self, "queue_view", None)
        if queue_view is not None:
            queue_view.cancel_active()
        self._closing.set()
        if hasattr(self, "downloader"):
            self.downloader.close()
        super().destroy()


def main() -> None:
    """Application entry point."""
    try:
        app = VideoDownloaderApp()
        app.mainloop()
    finally:
        close_logging()


if __name__ == "__main__":
    main()
