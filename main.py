"""Ultra-modern Dark Mode YouTube / Video Downloader GUI built with CustomTkinter."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any, Callable

import customtkinter as ctk
from PIL import Image, ImageOps, ImageTk

from downloader import (
    DownloadError,
    FFmpegMissingError,
    FORMAT_MP3,
    FORMAT_MP4,
    InvalidURLError,
    NetworkError,
    ProgressInfo,
    QUALITY_480,
    QUALITY_720,
    QUALITY_BEST,
    VideoDownloader,
    VideoInfo,
    is_ffmpeg_available,
    is_valid_url,
    is_writable_directory,
)
from history_manager import HistoryManager
from ui_icons import (
    apply_rounded_corners,
    create_placeholder_thumbnail,
    draw_channel_icon,
    draw_clock_icon,
    draw_download_icon,
    draw_folder_icon,
    draw_history_icon,
    draw_paste_icon,
    draw_play_badge_icon,
    draw_search_icon,
    draw_trash_icon,
    make_dual_icon,
)


# ------------------------------------------------------------------
# Premium Color System — (Light Mode, Dark Mode)
# ------------------------------------------------------------------

FONT_FAMILY = "Segoe UI"

COLOR_BG = ("#F4F5F8", "#0F0F13")
COLOR_SIDEBAR = ("#FFFFFF", "#14141B")
COLOR_CARD = ("#FFFFFF", "#1A1A24")
COLOR_SURFACE = ("#F1F2F7", "#13131B")
COLOR_SURFACE_ELEVATED = ("#EAEBF2", "#222230")
COLOR_BORDER = ("#E2E4EC", "#2A2A38")
COLOR_BORDER_SUBTLE = ("#ECEEF4", "#232332")

COLOR_TEXT_PRIMARY = ("#111118", "#FFFFFF")
COLOR_TEXT_SECONDARY = ("#5A5A72", "#9A9AB2")
COLOR_TEXT_MUTED = ("#84849C", "#6C6C84")

COLOR_ACCENT = "#FF0033"
COLOR_ACCENT_HOVER = "#CC0029"
COLOR_ACCENT_SOFT = ("#FFE5EA", "#2B121B")

COLOR_NAV_HOVER = ("#F2F3F8", "#1F1F2C")
COLOR_BTN_SECONDARY = ("#EEF0F6", "#232332")
COLOR_BTN_SECONDARY_HOVER = ("#E2E5F0", "#2D2D40")

COLOR_SUCCESS = ("#15803D", "#34D399")
COLOR_SUCCESS_BG = ("#DCFCE7", "#122922")
COLOR_WARNING = ("#B45309", "#FBBF24")
COLOR_WARNING_BG = ("#FEF3C7", "#2B2212")
COLOR_ERROR = ("#DC2626", "#FF4D6D")

CARD_RADIUS = 12
CONTROL_RADIUS = 8
THUMBNAIL_SIZE = (256, 144)
THUMBNAIL_RADIUS = 10

APP_DIR = Path(__file__).resolve().parent
APP_ICON_ICO = APP_DIR / "app_icon.ico"
APP_ICON_PNG = APP_DIR / "app_icon.png"
WINDOWS_APP_ID = "TubeFetch.VideoDownloader.App.1"


def _configure_windows_taskbar_id() -> None:
    """Set explicit AppUserModelID so Windows Taskbar uses our custom app icon."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
        except Exception:
            pass


class VideoDownloaderApp(ctk.CTk):
    """Main CustomTkinter application window."""

    def __init__(self) -> None:
        _configure_windows_taskbar_id()
        super().__init__()

        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")

        self.title("TubeFetch — Video Downloader")
        self.geometry("1040x740")
        self.minsize(920, 680)
        self.configure(fg_color=COLOR_BG)

        self.downloader = VideoDownloader()
        self.history_manager = HistoryManager()

        self.current_video_info: VideoInfo | None = None
        self.is_fetching = False
        self.is_downloading = False
        self.ffmpeg_available = is_ffmpeg_available()
        self._closing = threading.Event()
        self._active_view = "downloader"
        self._font_cache: dict[tuple[int, str], ctk.CTkFont] = {}
        self._window_icon_photo: ImageTk.PhotoImage | None = None

        default_downloads = Path.home() / "Downloads"
        if not default_downloads.exists():
            default_downloads = Path.home()
        self.save_dir_var = tk.StringVar(value=str(default_downloads))
        self.format_var = tk.StringVar(value=FORMAT_MP4)
        self.quality_var = tk.StringVar(value=QUALITY_BEST)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._init_icons()
        self._apply_window_icon()
        # Re-apply after 250ms so CustomTkinter's internal after(200) default icon does not overwrite it
        self.after(250, self._apply_window_icon)
        self._build_layout()
        self._show_view("downloader")

    def _apply_window_icon(self) -> None:
        """Apply custom icon to the app window titlebar, child dialogs, and Windows Taskbar."""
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
                    rounded = apply_rounded_corners(resized, radius=12)
                    resized.close()
                    self._window_icon_photo = ImageTk.PhotoImage(rounded)
                    rounded.close()
                self.wm_iconphoto(True, self._window_icon_photo)
            except Exception:
                pass

    def _font(self, size: int, weight: str = "normal") -> ctk.CTkFont:
        key = (size, weight)
        cached = self._font_cache.get(key)
        if cached is None:
            cached = ctk.CTkFont(family=FONT_FAMILY, size=size, weight=weight)
            self._font_cache[key] = cached
        return cached

    def _schedule_ui(self, callback: Callable[..., Any], *args: Any) -> None:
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

    def _on_close(self) -> None:
        self._closing.set()
        self.destroy()

    def destroy(self) -> None:
        self._closing.set()
        super().destroy()

    def _init_icons(self) -> None:
        self._placeholder_ctk_image = ctk.CTkImage(
            light_image=create_placeholder_thumbnail(THUMBNAIL_SIZE, dark=False, radius=THUMBNAIL_RADIUS),
            dark_image=create_placeholder_thumbnail(THUMBNAIL_SIZE, dark=True, radius=THUMBNAIL_RADIUS),
            size=THUMBNAIL_SIZE,
        )
        self._current_thumb_image: ctk.CTkImage | None = None

        self._has_custom_brand_icon = False
        if APP_ICON_PNG.exists():
            try:
                with Image.open(APP_ICON_PNG) as raw_brand:
                    brand_sq = ImageOps.fit(
                        raw_brand.convert("RGBA"),
                        (40, 40),
                        method=Image.Resampling.LANCZOS,
                    )
                brand_rounded = apply_rounded_corners(brand_sq, radius=9)
                brand_sq.close()
                self.icon_brand = ctk.CTkImage(
                    light_image=brand_rounded,
                    dark_image=brand_rounded,
                    size=(40, 40),
                )
                self._has_custom_brand_icon = True
            except Exception:
                self.icon_brand = make_dual_icon(draw_play_badge_icon, "#FFFFFF", "#FFFFFF", size=20)
        else:
            self.icon_brand = make_dual_icon(draw_play_badge_icon, "#FFFFFF", "#FFFFFF", size=20)

        self.icon_nav_dl_idle = make_dual_icon(draw_download_icon, "#5A5A72", "#9A9AB2", size=17)
        self.icon_nav_dl_active = make_dual_icon(draw_download_icon, COLOR_ACCENT, COLOR_ACCENT, size=17)

        self.icon_nav_hist_idle = make_dual_icon(draw_history_icon, "#5A5A72", "#9A9AB2", size=17)
        self.icon_nav_hist_active = make_dual_icon(draw_history_icon, COLOR_ACCENT, COLOR_ACCENT, size=17)

        self.icon_paste = make_dual_icon(draw_paste_icon, "#111118", "#E5E5F0", size=15)
        self.icon_fetch = make_dual_icon(draw_search_icon, "#FFFFFF", "#FFFFFF", size=15)
        self.icon_folder = make_dual_icon(draw_folder_icon, "#111118", "#E5E5F0", size=15)
        self.icon_download = make_dual_icon(draw_download_icon, "#FFFFFF", "#FFFFFF", size=18)
        self.icon_channel = make_dual_icon(draw_channel_icon, "#5A5A72", "#A5A5BE", size=14)
        self.icon_clock = make_dual_icon(draw_clock_icon, COLOR_ACCENT, "#FF4D6D", size=14)
        self.icon_trash = make_dual_icon(draw_trash_icon, "#5A5A72", "#9A9AB2", size=14)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main_container()

    def _build_sidebar(self) -> None:
        self.sidebar = ctk.CTkFrame(
            self,
            width=236,
            corner_radius=0,
            fg_color=COLOR_SIDEBAR,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(5, weight=1)
        self.sidebar.grid_columnconfigure(0, weight=1)

        # Subtle right border line separating sidebar & main canvas
        sidebar_border = ctk.CTkFrame(self.sidebar, width=1, fg_color=COLOR_BORDER)
        sidebar_border.place(relx=1.0, rely=0.0, relheight=1.0, anchor="ne")

        # Brand Header
        brand_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand_frame.grid(row=0, column=0, padx=22, pady=(28, 28), sticky="ew")

        if self._has_custom_brand_icon:
            brand_badge_frame = ctk.CTkFrame(
                brand_frame,
                width=42,
                height=42,
                corner_radius=10,
                fg_color="transparent",
                border_width=1,
                border_color=COLOR_BORDER,
            )
            brand_badge_frame.pack(side="left")
            brand_badge_frame.pack_propagate(False)
            brand_badge = ctk.CTkLabel(
                brand_badge_frame,
                text="",
                image=self.icon_brand,
                fg_color="transparent",
            )
            brand_badge.place(relx=0.5, rely=0.5, anchor="center")
        else:
            brand_badge = ctk.CTkLabel(
                brand_frame,
                text="",
                image=self.icon_brand,
                width=38,
                height=38,
                corner_radius=10,
                fg_color=COLOR_ACCENT,
            )
            brand_badge.pack(side="left")

        brand_text = ctk.CTkFrame(brand_frame, fg_color="transparent")
        brand_text.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(
            brand_text,
            text="TubeFetch",
            font=self._font(18, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand_text,
            text="MEDIA STUDIO",
            font=self._font(10, "bold"),
            text_color=COLOR_TEXT_MUTED,
            anchor="w",
        ).pack(anchor="w")

        # Section Label: MENU
        ctk.CTkLabel(
            self.sidebar,
            text="MENU",
            font=self._font(10, "bold"),
            text_color=COLOR_TEXT_MUTED,
            anchor="w",
        ).grid(row=1, column=0, padx=22, pady=(0, 8), sticky="w")

        # Downloader Nav Row (with left accent indicator)
        nav_dl_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav_dl_row.grid(row=2, column=0, padx=14, pady=(0, 6), sticky="ew")
        nav_dl_row.grid_columnconfigure(1, weight=1)

        self.nav_dl_indicator = ctk.CTkFrame(
            nav_dl_row,
            width=4,
            height=24,
            corner_radius=2,
            fg_color=COLOR_ACCENT,
        )
        self.nav_dl_indicator.grid(row=0, column=0, padx=(0, 6))

        self.nav_downloader_btn = ctk.CTkButton(
            nav_dl_row,
            text="  Downloader",
            image=self.icon_nav_dl_active,
            compound="left",
            anchor="w",
            height=42,
            corner_radius=CONTROL_RADIUS,
            font=self._font(13, "bold"),
            fg_color="transparent",
            hover_color=COLOR_NAV_HOVER,
            text_color=COLOR_TEXT_PRIMARY,
            command=lambda: self._show_view("downloader"),
        )
        self.nav_downloader_btn.grid(row=0, column=1, sticky="ew")

        # History Nav Row (with left accent indicator)
        nav_hist_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav_hist_row.grid(row=3, column=0, padx=14, pady=(0, 6), sticky="ew")
        nav_hist_row.grid_columnconfigure(1, weight=1)

        self.nav_hist_indicator = ctk.CTkFrame(
            nav_hist_row,
            width=4,
            height=24,
            corner_radius=2,
            fg_color="transparent",
        )
        self.nav_hist_indicator.grid(row=0, column=0, padx=(0, 6))

        self.nav_history_btn = ctk.CTkButton(
            nav_hist_row,
            text="  History",
            image=self.icon_nav_hist_idle,
            compound="left",
            anchor="w",
            height=42,
            corner_radius=CONTROL_RADIUS,
            font=self._font(13, "bold"),
            fg_color="transparent",
            hover_color=COLOR_NAV_HOVER,
            text_color=COLOR_TEXT_SECONDARY,
            command=lambda: self._show_view("history"),
        )
        self.nav_history_btn.grid(row=0, column=1, sticky="ew")

        # Bottom Section: System Status & Theme Switch
        bottom_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        bottom_frame.grid(row=6, column=0, padx=18, pady=(0, 22), sticky="ew")
        bottom_frame.grid_columnconfigure(0, weight=1)

        ffmpeg_text = "●  FFmpeg Ready" if self.ffmpeg_available else "▲  FFmpeg Missing"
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
            font=self._font(12, "bold"),
            command=self._show_ffmpeg_info,
        )
        self.ffmpeg_badge.grid(row=0, column=0, pady=(0, 16), sticky="ew")

        divider = ctk.CTkFrame(bottom_frame, height=1, fg_color=COLOR_BORDER)
        divider.grid(row=1, column=0, pady=(0, 16), sticky="ew")

        ctk.CTkLabel(
            bottom_frame,
            text="APPEARANCE",
            font=self._font(10, "bold"),
            text_color=COLOR_TEXT_MUTED,
            anchor="w",
        ).grid(row=2, column=0, padx=2, pady=(0, 10), sticky="w")

        self.theme_switch_var = ctk.StringVar(value="Dark")
        self.theme_switch = ctk.CTkSwitch(
            bottom_frame,
            text="Dark Mode",
            variable=self.theme_switch_var,
            onvalue="Dark",
            offvalue="Light",
            progress_color=COLOR_ACCENT,
            button_color="#FFFFFF",
            button_hover_color="#E5E5F0",
            fg_color=COLOR_BORDER,
            font=self._font(13, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            command=self._toggle_appearance_mode,
        )
        self.theme_switch.grid(row=3, column=0, padx=2, sticky="w")

    def _build_main_container(self) -> None:
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.grid(row=0, column=1, sticky="nsew", padx=32, pady=26)
        self.main_container.grid_columnconfigure(0, weight=1)
        self.main_container.grid_rowconfigure(0, weight=1)

        self.downloader_view = ctk.CTkFrame(self.main_container, fg_color="transparent")
        self.history_view = ctk.CTkFrame(self.main_container, fg_color="transparent")

        self._build_downloader_view()
        self._build_history_view()

    def _build_downloader_view(self) -> None:
        view = self.downloader_view
        view.grid_columnconfigure(0, weight=1)

        # Page Header
        header = ctk.CTkFrame(view, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 18))

        ctk.CTkLabel(
            header,
            text="Video Downloader",
            font=self._font(24, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="Paste a video link to preview metadata and save high-quality MP4 video or MP3 audio.",
            font=self._font(13),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w", pady=(4, 0))

        # ------------------------------------------------------------------
        # 1. URL Input Card
        # ------------------------------------------------------------------
        url_card = ctk.CTkFrame(
            view,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        url_card.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        url_card.grid_columnconfigure(0, weight=1)

        self.url_entry = ctk.CTkEntry(
            url_card,
            placeholder_text="Paste YouTube, TikTok, or video URL (https://...)",
            placeholder_text_color=COLOR_TEXT_MUTED,
            height=44,
            corner_radius=CONTROL_RADIUS,
            border_width=1,
            border_color=COLOR_BORDER,
            fg_color=COLOR_SURFACE,
            text_color=COLOR_TEXT_PRIMARY,
            font=self._font(13),
        )
        self.url_entry.grid(row=0, column=0, padx=(16, 10), pady=16, sticky="ew")
        self.url_entry.bind("<Return>", lambda _event: self._on_fetch_clicked())

        self.paste_btn = ctk.CTkButton(
            url_card,
            text=" Paste",
            image=self.icon_paste,
            compound="left",
            width=96,
            height=44,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self._font(13, "bold"),
            command=self._on_paste_clicked,
        )
        self.paste_btn.grid(row=0, column=1, padx=(0, 10), pady=16)

        self.fetch_btn = ctk.CTkButton(
            url_card,
            text=" Fetch",
            image=self.icon_fetch,
            compound="left",
            width=112,
            height=44,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=self._font(13, "bold"),
            command=self._on_fetch_clicked,
        )
        self.fetch_btn.grid(row=0, column=2, padx=(0, 16), pady=16)

        # ------------------------------------------------------------------
        # 2. Sleek Media Preview Card
        # ------------------------------------------------------------------
        self.preview_card = ctk.CTkFrame(
            view,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        self.preview_card.grid(row=2, column=0, sticky="ew", pady=(0, 16))
        self.preview_card.grid_columnconfigure(1, weight=1)

        # Rounded thumbnail container
        thumb_frame = ctk.CTkFrame(
            self.preview_card,
            width=THUMBNAIL_SIZE[0],
            height=THUMBNAIL_SIZE[1],
            corner_radius=THUMBNAIL_RADIUS,
            fg_color="transparent",
        )
        thumb_frame.grid(row=0, column=0, padx=(18, 20), pady=18, sticky="nw")
        thumb_frame.grid_propagate(False)

        self.thumbnail_label = ctk.CTkLabel(
            thumb_frame,
            text="",
            image=self._placeholder_ctk_image,
            fg_color="transparent",
        )
        self.thumbnail_label.place(relx=0.5, rely=0.5, anchor="center")

        # Video metadata column
        info_col = ctk.CTkFrame(self.preview_card, fg_color="transparent")
        info_col.grid(row=0, column=1, padx=(0, 20), pady=18, sticky="nsew")
        info_col.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            info_col,
            text="MEDIA PREVIEW",
            font=self._font(10, "bold"),
            text_color=COLOR_TEXT_MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))

        self.preview_title_label = ctk.CTkLabel(
            info_col,
            text="No video loaded yet",
            font=self._font(17, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=420,
        )
        self.preview_title_label.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        # Badge-style tags row (Channel + Duration)
        tags_row = ctk.CTkFrame(info_col, fg_color="transparent")
        tags_row.grid(row=2, column=0, sticky="w", pady=(0, 12))

        # Channel badge pill
        channel_pill = ctk.CTkFrame(
            tags_row,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE_ELEVATED,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        channel_pill.pack(side="left", padx=(0, 10))

        self.preview_channel_label = ctk.CTkLabel(
            channel_pill,
            text="  Channel: --",
            image=self.icon_channel,
            compound="left",
            font=self._font(12, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            padx=10,
            pady=5,
        )
        self.preview_channel_label.pack()

        # Duration badge pill
        duration_pill = ctk.CTkFrame(
            tags_row,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_ACCENT_SOFT,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        duration_pill.pack(side="left")

        self.preview_duration_badge = ctk.CTkLabel(
            duration_pill,
            text="  --:--",
            image=self.icon_clock,
            compound="left",
            font=self._font(12, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            padx=10,
            pady=5,
        )
        self.preview_duration_badge.pack()

        self.preview_hint_label = ctk.CTkLabel(
            info_col,
            text="Paste a URL above and click Fetch to load thumbnail and stream info.",
            font=self._font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        )
        self.preview_hint_label.grid(row=3, column=0, sticky="w")

        # Dynamically update title wraplength when window resizes
        self.preview_card.bind("<Configure>", self._on_preview_card_resize)

        # ------------------------------------------------------------------
        # 3. Download Settings & Save Location Card
        # ------------------------------------------------------------------
        settings_card = ctk.CTkFrame(
            view,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        settings_card.grid(row=3, column=0, sticky="ew", pady=(0, 16))
        settings_card.grid_columnconfigure(0, weight=1)
        settings_card.grid_columnconfigure(1, weight=1)

        # Format Dropdown
        format_col = ctk.CTkFrame(settings_card, fg_color="transparent")
        format_col.grid(row=0, column=0, padx=(18, 12), pady=(16, 12), sticky="ew")
        format_col.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            format_col,
            text="Format",
            font=self._font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 6))

        self.format_menu = ctk.CTkOptionMenu(
            format_col,
            values=[FORMAT_MP4, FORMAT_MP3],
            variable=self.format_var,
            height=40,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE,
            button_color=COLOR_SURFACE_ELEVATED,
            button_hover_color=COLOR_ACCENT,
            dropdown_fg_color=COLOR_CARD,
            dropdown_hover_color=COLOR_ACCENT,
            dropdown_text_color=COLOR_TEXT_PRIMARY,
            text_color=COLOR_TEXT_PRIMARY,
            font=self._font(13, "bold"),
            dropdown_font=self._font(13),
            command=self._on_format_changed,
        )
        self.format_menu.grid(row=1, column=0, sticky="ew")

        # Quality Dropdown
        quality_col = ctk.CTkFrame(settings_card, fg_color="transparent")
        quality_col.grid(row=0, column=1, padx=(12, 18), pady=(16, 12), sticky="ew")
        quality_col.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            quality_col,
            text="Quality",
            font=self._font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 6))

        self.quality_menu = ctk.CTkOptionMenu(
            quality_col,
            values=[QUALITY_BEST, QUALITY_720, QUALITY_480],
            variable=self.quality_var,
            height=40,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE,
            button_color=COLOR_SURFACE_ELEVATED,
            button_hover_color=COLOR_ACCENT,
            dropdown_fg_color=COLOR_CARD,
            dropdown_hover_color=COLOR_ACCENT,
            dropdown_text_color=COLOR_TEXT_PRIMARY,
            text_color=COLOR_TEXT_PRIMARY,
            font=self._font(13, "bold"),
            dropdown_font=self._font(13),
        )
        self.quality_menu.grid(row=1, column=0, sticky="ew")

        # Save Location Row
        save_row = ctk.CTkFrame(settings_card, fg_color="transparent")
        save_row.grid(row=1, column=0, columnspan=2, padx=18, pady=(4, 18), sticky="ew")
        save_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            save_row,
            text="Save Location",
            font=self._font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

        self.save_path_entry = ctk.CTkEntry(
            save_row,
            textvariable=self.save_dir_var,
            state="readonly",
            height=40,
            corner_radius=CONTROL_RADIUS,
            border_width=1,
            border_color=COLOR_BORDER,
            fg_color=COLOR_SURFACE,
            text_color=COLOR_TEXT_SECONDARY,
            font=self._font(12),
        )
        self.save_path_entry.grid(row=1, column=0, padx=(0, 10), sticky="ew")

        self.browse_btn = ctk.CTkButton(
            save_row,
            text=" Browse",
            image=self.icon_folder,
            compound="left",
            width=110,
            height=40,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self._font(13, "bold"),
            command=self._on_browse_clicked,
        )
        self.browse_btn.grid(row=1, column=1)

        # ------------------------------------------------------------------
        # 4. Download Action & Progress Card
        # ------------------------------------------------------------------
        download_card = ctk.CTkFrame(
            view,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        download_card.grid(row=4, column=0, sticky="ew")
        download_card.grid_columnconfigure(0, weight=1)

        self.download_btn = ctk.CTkButton(
            download_card,
            text="  Download Now",
            image=self.icon_download,
            compound="left",
            height=48,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=self._font(15, "bold"),
            command=self._on_download_clicked,
        )
        self.download_btn.grid(row=0, column=0, padx=18, pady=(18, 16), sticky="ew")

        # Metrics row above progress bar (left: percentage, right: speed + ETA)
        metrics_row = ctk.CTkFrame(download_card, fg_color="transparent")
        metrics_row.grid(row=1, column=0, padx=18, pady=(0, 8), sticky="ew")
        metrics_row.grid_columnconfigure(0, weight=1)

        self.percent_label = ctk.CTkLabel(
            metrics_row,
            text="0.0%",
            font=self._font(14, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        )
        self.percent_label.grid(row=0, column=0, sticky="w")

        right_metrics = ctk.CTkFrame(metrics_row, fg_color="transparent")
        right_metrics.grid(row=0, column=1, sticky="e")

        self.speed_label = ctk.CTkLabel(
            right_metrics,
            text="Speed: --",
            font=self._font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self.speed_label.pack(side="left", padx=(0, 14))

        self.eta_label = ctk.CTkLabel(
            right_metrics,
            text="ETA: --",
            font=self._font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self.eta_label.pack(side="left")

        # Vibrant sleek progress bar
        self.progress_bar = ctk.CTkProgressBar(
            download_card,
            height=10,
            corner_radius=5,
            fg_color=COLOR_SURFACE_ELEVATED,
            progress_color=COLOR_ACCENT,
        )
        self.progress_bar.set(0.0)
        self.progress_bar.grid(row=2, column=0, padx=18, pady=(0, 10), sticky="ew")

        self.status_label = ctk.CTkLabel(
            download_card,
            text="Ready to download",
            font=self._font(12),
            text_color=COLOR_TEXT_MUTED,
            anchor="w",
        )
        self.status_label.grid(row=3, column=0, padx=18, pady=(0, 16), sticky="w")

    def _build_history_view(self) -> None:
        view = self.history_view
        view.grid_columnconfigure(0, weight=1)
        view.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(view, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        header.grid_columnconfigure(0, weight=1)

        left_hdr = ctk.CTkFrame(header, fg_color="transparent")
        left_hdr.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            left_hdr,
            text="Download History",
            font=self._font(24, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")

        self.history_count_label = ctk.CTkLabel(
            left_hdr,
            text="0 saved items",
            font=self._font(13),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        )
        self.history_count_label.pack(anchor="w", pady=(4, 0))

        self.clear_history_btn = ctk.CTkButton(
            header,
            text=" Clear History",
            image=self.icon_trash,
            compound="left",
            width=132,
            height=38,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_ACCENT,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self._font(12, "bold"),
            command=self._on_clear_history,
        )
        self.clear_history_btn.grid(row=0, column=1, sticky="e")

        self.history_scroll = ctk.CTkScrollableFrame(
            view,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
            scrollbar_button_color=COLOR_BORDER,
            scrollbar_button_hover_color=COLOR_ACCENT,
        )
        self.history_scroll.grid(row=1, column=0, sticky="nsew")
        self.history_scroll.grid_columnconfigure(0, weight=1)

    def _on_preview_card_resize(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        available = max(240, event.width - THUMBNAIL_SIZE[0] - 80)
        self.preview_title_label.configure(wraplength=available)

    # ------------------------------------------------------------------
    # Navigation & Appearance
    # ------------------------------------------------------------------

    def _show_view(self, view_name: str) -> None:
        self._active_view = view_name
        if view_name == "downloader":
            self.history_view.grid_forget()
            self.downloader_view.grid(row=0, column=0, sticky="nsew")
            self.nav_dl_indicator.configure(fg_color=COLOR_ACCENT)
            self.nav_hist_indicator.configure(fg_color="transparent")
            self.nav_downloader_btn.configure(
                fg_color=COLOR_ACCENT_SOFT,
                text_color=COLOR_ACCENT,
                image=self.icon_nav_dl_active,
            )
            self.nav_history_btn.configure(
                fg_color="transparent",
                text_color=COLOR_TEXT_SECONDARY,
                image=self.icon_nav_hist_idle,
            )
        else:
            self.downloader_view.grid_forget()
            self.history_view.grid(row=0, column=0, sticky="nsew")
            self.nav_dl_indicator.configure(fg_color="transparent")
            self.nav_hist_indicator.configure(fg_color=COLOR_ACCENT)
            self.nav_history_btn.configure(
                fg_color=COLOR_ACCENT_SOFT,
                text_color=COLOR_ACCENT,
                image=self.icon_nav_hist_active,
            )
            self.nav_downloader_btn.configure(
                fg_color="transparent",
                text_color=COLOR_TEXT_SECONDARY,
                image=self.icon_nav_dl_idle,
            )
            self._refresh_history_list()

    def _toggle_appearance_mode(self) -> None:
        mode = self.theme_switch_var.get()
        ctk.set_appearance_mode(mode)
        self.theme_switch.configure(text="Dark Mode" if mode == "Dark" else "Light Mode")

    def _show_ffmpeg_info(self) -> None:
        self.ffmpeg_available = is_ffmpeg_available()
        if self.ffmpeg_available:
            self.ffmpeg_badge.configure(
                text="●  FFmpeg Ready",
                fg_color=COLOR_SUCCESS_BG,
                text_color=COLOR_SUCCESS,
            )
            messagebox.showinfo(
                "FFmpeg Ready",
                "FFmpeg is installed and available on PATH.\n\n"
                "Full 1080p MP4 stream merging and MP3 audio extraction are enabled.",
            )
        else:
            self.ffmpeg_badge.configure(
                text="▲  FFmpeg Missing",
                fg_color=COLOR_WARNING_BG,
                text_color=COLOR_WARNING,
            )
            messagebox.showwarning(
                "FFmpeg Not Found",
                "FFmpeg was not detected on your system PATH.\n\n"
                "• MP4 Video downloads will still work using progressive streams (usually up to 720p).\n"
                "• MP3 Audio conversion and 1080p stream merging require FFmpeg.\n\n"
                "To install on Windows, run:\nwinget install Gyan.FFmpeg\nthen restart the app.",
            )

    # ------------------------------------------------------------------
    # Downloader Interactions
    # ------------------------------------------------------------------

    def _on_paste_clicked(self) -> None:
        try:
            clipboard_text = self.clipboard_get().strip()
        except tk.TclError:
            self._set_status("Clipboard is empty.", COLOR_WARNING)
            return

        if not clipboard_text:
            self._set_status("Clipboard does not contain any text.", COLOR_WARNING)
            return

        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, clipboard_text)
        self._set_status("URL pasted from clipboard.", COLOR_TEXT_SECONDARY)

    def _on_format_changed(self, selected_format: str) -> None:
        if selected_format == FORMAT_MP3:
            self.quality_menu.configure(state="disabled")
            if not is_ffmpeg_available():
                self._set_status(
                    "Note: MP3 Audio requires FFmpeg installed on PATH.",
                    COLOR_WARNING,
                )
        else:
            self.quality_menu.configure(state="normal")
            self._set_status("Ready to download", COLOR_TEXT_MUTED)

    def _on_browse_clicked(self) -> None:
        selected = filedialog.askdirectory(
            title="Select Download Folder",
            initialdir=self.save_dir_var.get() or str(Path.home()),
        )
        if selected:
            self.save_dir_var.set(selected)

    def _on_fetch_clicked(self) -> None:
        if self.is_fetching or self.is_downloading:
            return

        url = self.url_entry.get().strip()
        if not url:
            self._set_status("Please enter a video URL first.", COLOR_ERROR)
            messagebox.showwarning("Missing URL", "Please enter or paste a video URL first.")
            return

        if not is_valid_url(url):
            msg = "Please enter a valid video URL starting with http:// or https://."
            self._set_status(msg, COLOR_ERROR)
            messagebox.showerror("Invalid URL", msg)
            return

        self.is_fetching = True
        self.current_video_info = None
        self._current_thumb_image = None
        self.thumbnail_label.configure(image=self._placeholder_ctk_image)
        self._set_controls_busy(fetching=True)
        self._set_status("Fetching video metadata...", COLOR_TEXT_SECONDARY)
        self.preview_title_label.configure(text="Loading video details...")
        self.preview_channel_label.configure(text="  Fetching...")
        self.preview_duration_badge.configure(text="  --:--")
        self.preview_hint_label.configure(text="Contacting server via yt-dlp...")

        worker = threading.Thread(target=self._fetch_worker, args=(url,), daemon=True)
        worker.start()

    def _fetch_worker(self, url: str) -> None:
        try:
            info = self.downloader.fetch_info(url)
            pil_thumb = self.downloader.fetch_thumbnail(info.thumbnail_url, size=THUMBNAIL_SIZE)
            if pil_thumb is not None:
                rounded = apply_rounded_corners(pil_thumb, radius=THUMBNAIL_RADIUS)
                pil_thumb.close()
                pil_thumb = rounded
            self._schedule_ui(self._on_fetch_success, info, pil_thumb)
        except InvalidURLError as exc:
            self._schedule_ui(self._on_fetch_error, "Invalid URL", str(exc))
        except NetworkError as exc:
            self._schedule_ui(self._on_fetch_error, "Network Error", str(exc))
        except DownloadError as exc:
            self._schedule_ui(self._on_fetch_error, "Fetch Error", str(exc))
        except Exception as exc:
            self._schedule_ui(self._on_fetch_error, "Unexpected Error", str(exc))

    def _on_fetch_success(self, info: VideoInfo, pil_thumb: Image.Image | None) -> None:
        self.is_fetching = False
        self.current_video_info = info
        self._set_controls_busy(fetching=False)

        if pil_thumb is not None:
            self._current_thumb_image = ctk.CTkImage(
                light_image=pil_thumb,
                dark_image=pil_thumb,
                size=THUMBNAIL_SIZE,
            )
            self.thumbnail_label.configure(image=self._current_thumb_image)
        else:
            self._current_thumb_image = None
            self.thumbnail_label.configure(image=self._placeholder_ctk_image)

        self.preview_title_label.configure(text=info.title)
        self.preview_channel_label.configure(text=f"  {info.channel}")
        self.preview_duration_badge.configure(text=f"  {info.duration_str}")
        self.preview_hint_label.configure(text="Ready to download — choose format & quality below.")
        self._set_status("Metadata loaded successfully.", COLOR_SUCCESS)

    def _on_fetch_error(self, title: str, message: str) -> None:
        self.is_fetching = False
        self.current_video_info = None
        self._current_thumb_image = None
        self._set_controls_busy(fetching=False)
        self.preview_title_label.configure(text="Could not load video")
        self.preview_channel_label.configure(text="  Channel: --")
        self.preview_duration_badge.configure(text="  --:--")
        self.preview_hint_label.configure(text="Verify the URL and try fetching again.")
        self.thumbnail_label.configure(image=self._placeholder_ctk_image)
        self._set_status(message, COLOR_ERROR)
        messagebox.showerror(title, message)

    def _on_download_clicked(self) -> None:
        if self.is_downloading or self.is_fetching:
            return

        url = self.url_entry.get().strip()
        if not url:
            self._set_status("Please enter a video URL before downloading.", COLOR_ERROR)
            messagebox.showwarning("Missing URL", "Please enter or paste a video URL first.")
            return

        if not is_valid_url(url):
            msg = "Please enter a valid video URL starting with http:// or https://."
            self._set_status(msg, COLOR_ERROR)
            messagebox.showerror("Invalid URL", msg)
            return

        output_dir = self.save_dir_var.get().strip()
        dest_path = Path(output_dir) if output_dir else Path()
        if not output_dir or not dest_path.is_dir():
            self._set_status("Please choose a valid save folder.", COLOR_ERROR)
            messagebox.showwarning("Invalid Folder", "Please select a valid Save Location folder.")
            return

        if not is_writable_directory(dest_path):
            msg = "The selected save folder is not writable. Please choose another Save Location."
            self._set_status(msg, COLOR_ERROR)
            messagebox.showerror("Folder Not Writable", msg)
            return

        format_type = self.format_var.get()
        quality = self.quality_var.get()

        if format_type == FORMAT_MP3 and not is_ffmpeg_available():
            msg = (
                "FFmpeg is required to extract and convert audio to MP3.\n\n"
                "Please install FFmpeg (e.g. `winget install Gyan.FFmpeg`) and restart the app."
            )
            self._set_status("FFmpeg is required for MP3 Audio conversion.", COLOR_ERROR)
            messagebox.showerror("FFmpeg Required", msg)
            return

        self.is_downloading = True
        self._set_controls_busy(downloading=True)
        self.progress_bar.set(0.0)
        self.percent_label.configure(text="0.0%")
        self.speed_label.configure(text="Speed: --")
        self.eta_label.configure(text="ETA: --")
        self._set_status("Starting download...", COLOR_TEXT_SECONDARY)

        worker = threading.Thread(
            target=self._download_worker,
            args=(url, format_type, quality, output_dir),
            daemon=True,
        )
        worker.start()

    def _download_worker(
        self,
        url: str,
        format_type: str,
        quality: str,
        output_dir: str,
    ) -> None:
        last_emit = 0.0

        def handle_progress(progress: ProgressInfo) -> None:
            nonlocal last_emit
            now = time.monotonic()
            if progress.status == "downloading" and (now - last_emit) < 0.08:
                return
            last_emit = now
            self._schedule_ui(self._update_progress_ui, progress)

        try:
            video_info = self.current_video_info
            if video_info is None or video_info.url != url:
                self._schedule_ui(
                    self._set_status,
                    "Fetching video info before downloading...",
                    COLOR_TEXT_SECONDARY,
                )
                video_info = self.downloader.fetch_info(url)
                pil_thumb = self.downloader.fetch_thumbnail(video_info.thumbnail_url, size=THUMBNAIL_SIZE)
                if pil_thumb is not None:
                    rounded = apply_rounded_corners(pil_thumb, radius=THUMBNAIL_RADIUS)
                    pil_thumb.close()
                    pil_thumb = rounded
                self._schedule_ui(self._apply_video_preview_only, video_info, pil_thumb)

            saved_path = self.downloader.download(
                url=url,
                format_type=format_type,
                quality=quality,
                output_dir=output_dir,
                on_progress=handle_progress,
            )

            self.history_manager.add_entry(
                title=video_info.title,
                channel=video_info.channel,
                url=video_info.webpage_url,
                duration=video_info.duration_str,
                format_type=format_type,
                quality="192 kbps" if format_type == FORMAT_MP3 else quality,
                file_path=saved_path,
                save_dir=output_dir,
            )
            self._schedule_ui(self._on_download_success, video_info.title, saved_path)

        except FFmpegMissingError as exc:
            self._schedule_ui(self._on_download_error, "FFmpeg Required", str(exc))
        except InvalidURLError as exc:
            self._schedule_ui(self._on_download_error, "Invalid URL", str(exc))
        except NetworkError as exc:
            self._schedule_ui(self._on_download_error, "Network Error", str(exc))
        except DownloadError as exc:
            self._schedule_ui(self._on_download_error, "Download Failed", str(exc))
        except Exception as exc:
            self._schedule_ui(self._on_download_error, "Unexpected Error", str(exc))

    def _apply_video_preview_only(
        self,
        info: VideoInfo,
        pil_thumb: Image.Image | None,
    ) -> None:
        self.current_video_info = info
        if pil_thumb is not None:
            self._current_thumb_image = ctk.CTkImage(
                light_image=pil_thumb,
                dark_image=pil_thumb,
                size=THUMBNAIL_SIZE,
            )
            self.thumbnail_label.configure(image=self._current_thumb_image)
        self.preview_title_label.configure(text=info.title)
        self.preview_channel_label.configure(text=f"  {info.channel}")
        self.preview_duration_badge.configure(text=f"  {info.duration_str}")
        self.preview_hint_label.configure(text="Downloading selected media...")

    def _update_progress_ui(self, progress: ProgressInfo) -> None:
        if not self.is_downloading:
            return
        self.progress_bar.set(progress.percent)
        self.percent_label.configure(text=progress.percent_str)
        self.speed_label.configure(text=f"Speed: {progress.speed_str}")
        self.eta_label.configure(text=f"ETA: {progress.eta_str}")
        self._set_status(progress.message, COLOR_TEXT_SECONDARY)

    def _on_download_success(self, title: str, saved_path: str) -> None:
        self.is_downloading = False
        self._set_controls_busy(downloading=False)
        self.progress_bar.set(1.0)
        self.percent_label.configure(text="100.0%")
        self.speed_label.configure(text="Speed: --")
        self.eta_label.configure(text="ETA: 00:00")
        self._set_status(f"Saved: {Path(saved_path).name}", COLOR_SUCCESS)
        self.preview_hint_label.configure(text="Download complete! Entry saved to History.")
        if self._active_view == "history":
            self._refresh_history_list()
        messagebox.showinfo(
            "Download Complete",
            f"Successfully downloaded:\n{title}\n\nLocation:\n{saved_path}",
        )

    def _on_download_error(self, title: str, message: str) -> None:
        self.is_downloading = False
        self._set_controls_busy(downloading=False)
        self.progress_bar.set(0.0)
        self.percent_label.configure(text="0.0%")
        self.speed_label.configure(text="Speed: --")
        self.eta_label.configure(text="ETA: --")
        self._set_status(message, COLOR_ERROR)
        messagebox.showerror(title, message)

    def _set_controls_busy(self, *, fetching: bool = False, downloading: bool = False) -> None:
        busy = fetching or downloading
        state = "disabled" if busy else "normal"
        self.url_entry.configure(state=state)
        self.paste_btn.configure(state=state)
        self.fetch_btn.configure(state=state, text=" Fetching..." if fetching else " Fetch")
        self.format_menu.configure(state=state)
        if busy or self.format_var.get() == FORMAT_MP3:
            self.quality_menu.configure(state="disabled")
        else:
            self.quality_menu.configure(state="normal")
        self.browse_btn.configure(state=state)
        self.download_btn.configure(
            state=state,
            text="  Downloading..." if downloading else "  Download Now",
        )

    def _set_status(self, text: str, color: Any) -> None:
        self.status_label.configure(text=text, text_color=color)

    # ------------------------------------------------------------------
    # History View Logic
    # ------------------------------------------------------------------

    def _refresh_history_list(self) -> None:
        for child in self.history_scroll.winfo_children():
            child.destroy()

        entries = self.history_manager.load_history()
        count = len(entries)
        self.history_count_label.configure(
            text=f"{count} saved {'item' if count == 1 else 'items'}"
        )

        if not entries:
            empty_frame = ctk.CTkFrame(self.history_scroll, fg_color="transparent")
            empty_frame.grid(row=0, column=0, pady=96, sticky="nsew")
            ctk.CTkLabel(
                empty_frame,
                text="No downloads yet",
                font=self._font(18, "bold"),
                text_color=COLOR_TEXT_PRIMARY,
            ).pack()
            ctk.CTkLabel(
                empty_frame,
                text="Completed downloads will automatically be logged here.",
                font=self._font(13),
                text_color=COLOR_TEXT_SECONDARY,
            ).pack(pady=(6, 0))
            return

        for idx, entry in enumerate(entries):
            self._render_history_item(idx, entry)

    def _render_history_item(self, row: int, entry: dict[str, Any]) -> None:
        card = ctk.CTkFrame(
            self.history_scroll,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_SURFACE,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        card.grid(row=row, column=0, padx=10, pady=(0, 10), sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        title = str(entry.get("title") or "Untitled")
        channel = str(entry.get("channel") or "Unknown Channel")
        format_type = str(entry.get("format_type") or FORMAT_MP4)
        quality = str(entry.get("quality") or "")
        duration = str(entry.get("duration") or "--")
        downloaded_at = str(entry.get("downloaded_at") or "")
        file_path = str(entry.get("file_path") or "")
        save_dir = str(entry.get("save_dir") or "")
        entry_id = str(entry.get("id") or "")

        info_box = ctk.CTkFrame(card, fg_color="transparent")
        info_box.grid(row=0, column=0, padx=16, pady=14, sticky="ew")

        ctk.CTkLabel(
            info_box,
            text=title,
            font=self._font(14, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=460,
        ).pack(anchor="w")

        meta_row = ctk.CTkFrame(info_box, fg_color="transparent")
        meta_row.pack(anchor="w", pady=(6, 0))

        ctk.CTkLabel(
            meta_row,
            text=f"{format_type} • {quality}",
            corner_radius=6,
            fg_color=COLOR_ACCENT_SOFT,
            text_color=COLOR_ACCENT,
            font=self._font(11, "bold"),
            padx=8,
            pady=2,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkLabel(
            meta_row,
            text=f"{channel}  •  {duration}  •  {downloaded_at}",
            font=self._font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).pack(side="left")

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=0, column=1, padx=(0, 14), pady=14, sticky="e")

        ctk.CTkButton(
            actions,
            text=" Open Folder",
            image=self.icon_folder,
            compound="left",
            width=112,
            height=34,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self._font(12, "bold"),
            command=lambda fp=file_path, sd=save_dir: self._open_location(fp, sd),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="",
            image=self.icon_trash,
            width=34,
            height=34,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_ACCENT,
            border_width=1,
            border_color=COLOR_BORDER,
            command=lambda eid=entry_id: self._delete_history_item(eid),
        ).pack(side="left")

    def _open_location(self, file_path: str, save_dir: str) -> None:
        target_file = Path(file_path) if file_path else None
        target_dir = Path(save_dir) if save_dir else None

        try:
            if sys.platform == "win32":
                if target_file and target_file.exists():
                    subprocess.Popen(["explorer", "/select,", str(target_file)])
                elif target_dir and target_dir.exists():
                    os.startfile(str(target_dir))  # type: ignore[attr-defined]
                else:
                    messagebox.showwarning(
                        "Not Found",
                        "The downloaded file or folder no longer exists.",
                    )
            elif sys.platform == "darwin":
                path_to_open = str(target_dir if target_dir and target_dir.exists() else Path.home())
                subprocess.Popen(["open", path_to_open])
            else:
                path_to_open = str(target_dir if target_dir and target_dir.exists() else Path.home())
                subprocess.Popen(["xdg-open", path_to_open])
        except OSError as exc:
            messagebox.showerror("Open Folder Error", f"Could not open folder:\n{exc}")

    def _delete_history_item(self, entry_id: str) -> None:
        if entry_id:
            self.history_manager.delete_entry(entry_id)
            self._refresh_history_list()

    def _on_clear_history(self) -> None:
        entries = self.history_manager.load_history()
        if not entries:
            return
        if messagebox.askyesno("Clear History", "Remove all items from your download history?"):
            self.history_manager.clear_history()
            self._refresh_history_list()


def main() -> None:
    """Application entry point."""
    app = VideoDownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
