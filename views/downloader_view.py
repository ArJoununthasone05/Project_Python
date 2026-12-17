"""Single-video Downloader view (guided 3-step workflow)."""

from __future__ import annotations

from pathlib import Path
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING, Any

import customtkinter as ctk
from PIL import Image

from downloader import (
    AUDIO_BITRATE_OPTIONS,
    BITRATE_192,
    DEFAULT_VIDEO_QUALITIES,
    FORMAT_MP3,
    FORMAT_MP4,
    QUALITY_BEST,
    DownloadCancelledError,
    DownloadError,
    FFmpegMissingError,
    InvalidURLError,
    NetworkError,
    ProgressInfo,
    QualityOption,
    VideoInfo,
    clean_quality_label,
    has_playlist_context,
    is_ffmpeg_available,
    is_pure_playlist_url,
    is_valid_url,
    is_writable_directory,
    parse_height_from_quality,
)
from logger import get_logger
from theme import (
    CARD_RADIUS,
    COLOR_ACCENT,
    COLOR_ACCENT_BRIGHT,
    COLOR_ACCENT_HOVER,
    COLOR_ACCENT_SOFT,
    COLOR_BG,
    COLOR_BORDER,
    COLOR_BTN_SECONDARY,
    COLOR_BTN_SECONDARY_HOVER,
    COLOR_CARD,
    COLOR_CTA,
    COLOR_CTA_HOVER,
    COLOR_DANGER,
    COLOR_DANGER_HOVER,
    COLOR_ERROR,
    COLOR_INFO,
    COLOR_INFO_BG,
    COLOR_SEG_SELECTED,
    COLOR_SEG_SELECTED_HOVER,
    COLOR_SUCCESS,
    COLOR_SURFACE,
    COLOR_SURFACE_ELEVATED,
    COLOR_TEAL_SOFT,
    COLOR_TEAL_TEXT,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    COLOR_WARNING,
    CONTROL_RADIUS,
    THUMBNAIL_RADIUS,
    THUMBNAIL_SIZE,
    ToolTip,
)
from ui_icons import apply_rounded_corners

if TYPE_CHECKING:
    from main import VideoDownloaderApp

_log = get_logger("downloader_view")


class DownloaderView(ctk.CTkScrollableFrame):
    """Guided 3-step single video/audio downloader page."""

    def __init__(self, master: ctk.CTkBaseClass | tk.Misc, app: VideoDownloaderApp) -> None:
        super().__init__(
            master,
            fg_color=COLOR_BG,
            corner_radius=0,
            scrollbar_button_color=COLOR_BORDER,
            scrollbar_button_hover_color=COLOR_ACCENT,
        )
        self.app: VideoDownloaderApp = app

        self.current_video_info: VideoInfo | None = None
        self._last_saved_path: str = ""
        self._quality_option_map: dict[str, QualityOption] = {}
        self._current_thumb_image: ctk.CTkImage | None = None
        self._last_preview_wrap = 420

        self.is_fetching = False
        self.is_downloading = False
        self._cancel_event = threading.Event()

        self.grid_columnconfigure(0, weight=1)
        self._build_ui()
        self.sync_option_controls()

    @property
    def is_busy(self) -> bool:
        return self.is_fetching or self.is_downloading

    def cancel_active(self) -> None:
        """Signal cancellation if a download is currently active."""
        self._cancel_event.set()

    def load_and_fetch(self, url: str) -> None:
        """Populate URL field and trigger metadata fetch."""
        if self.is_busy:
            messagebox.showinfo(
                "Operation in Progress",
                "Wait for the active task to finish before loading another URL.",
            )
            return
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, url)
        self._on_fetch_clicked()

    def set_status(self, text: str, color: str | tuple[str, str]) -> None:
        self.status_label.configure(text=text, text_color=color)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _make_step_header(
        self,
        parent: ctk.CTkFrame,
        step_num: str,
        title: str,
        subtitle: str = "",
    ) -> ctk.CTkFrame:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        ctk.CTkLabel(
            row,
            text=step_num,
            width=22,
            height=22,
            corner_radius=11,
            fg_color=COLOR_ACCENT_SOFT,
            text_color=COLOR_ACCENT_BRIGHT,
            font=self.app.font(11, "bold"),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            row,
            text=title,
            font=self.app.font(13, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
        ).pack(side="left")

        if subtitle:
            ctk.CTkLabel(
                row,
                text=f"  •  {subtitle}",
                font=self.app.font(11),
                text_color=COLOR_TEXT_MUTED,
            ).pack(side="left")
        return row

    def _build_ui(self) -> None:
        self._build_header()
        self._build_url_card()
        self._build_preview_card()
        self._build_settings_card()
        self._build_download_card()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12), padx=(0, 6))

        ctk.CTkLabel(
            header,
            text="Downloader",
            font=self.app.font(23, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="Retrieve media metadata, select output format and resolution, and download locally.",
            font=self.app.font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))

    def _build_url_card(self) -> None:
        icons = self.app.icons
        url_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        url_card.grid(row=1, column=0, sticky="ew", pady=(0, 12), padx=(0, 6))
        url_card.grid_columnconfigure(0, weight=1)

        self._make_step_header(
            url_card, "1", "Media Source", "Paste a URL to retrieve formats automatically"
        ).grid(row=0, column=0, columnspan=5, padx=16, pady=(12, 8), sticky="w")

        self.url_entry = ctk.CTkEntry(
            url_card,
            placeholder_text="Enter a video or playlist URL (https://...)",
            placeholder_text_color=COLOR_TEXT_MUTED,
            height=42,
            corner_radius=CONTROL_RADIUS,
            border_width=1,
            border_color=COLOR_BORDER,
            fg_color=COLOR_SURFACE,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(13),
        )
        self.url_entry.grid(row=1, column=0, padx=(16, 6), pady=(0, 14), sticky="ew")
        self.url_entry.bind("<Return>", lambda _event: self._on_fetch_clicked())

        self.clear_url_btn = ctk.CTkButton(
            url_card,
            text="",
            image=icons.clear,
            width=36,
            height=42,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            command=self._on_clear_url_clicked,
        )
        self.clear_url_btn.grid(row=1, column=1, padx=(0, 8), pady=(0, 14))
        ToolTip(self.clear_url_btn, "Clear URL")

        self.paste_btn = ctk.CTkButton(
            url_card,
            text=" Paste",
            image=icons.paste,
            compound="left",
            width=92,
            height=42,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=self._on_paste_clicked,
        )
        self.paste_btn.grid(row=1, column=2, padx=(0, 8), pady=(0, 14))
        ToolTip(self.paste_btn, "Paste URL from clipboard and fetch metadata")

        self.fetch_btn = ctk.CTkButton(
            url_card,
            text=" Fetch",
            image=icons.fetch,
            compound="left",
            width=100,
            height=42,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(12, "bold"),
            command=self._on_fetch_clicked,
        )
        self.fetch_btn.grid(row=1, column=3, padx=(0, 8), pady=(0, 14))
        ToolTip(self.fetch_btn, "Fetch media metadata and available formats")

        self.add_to_queue_btn = ctk.CTkButton(
            url_card,
            text=" Queue",
            image=icons.plus,
            compound="left",
            width=92,
            height=42,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=self._on_add_current_to_queue,
        )
        self.add_to_queue_btn.grid(row=1, column=4, padx=(0, 16), pady=(0, 14))
        ToolTip(self.add_to_queue_btn, "Add URL to batch queue")

        self.playlist_banner = ctk.CTkFrame(
            url_card,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_ACCENT_SOFT,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        self.playlist_banner.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            self.playlist_banner,
            text="Playlist detected. Load all entries into the Queue?",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, padx=12, pady=8, sticky="w")
        ctk.CTkButton(
            self.playlist_banner,
            text="Open in Queue",
            width=120,
            height=30,
            corner_radius=7,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(12, "bold"),
            command=self._on_open_playlist_in_queue,
        ).grid(row=0, column=1, padx=(8, 10), pady=6)

    def _build_preview_card(self) -> None:
        icons = self.app.icons
        self.preview_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        self.preview_card.grid(row=2, column=0, sticky="ew", pady=(0, 12), padx=(0, 6))
        self.preview_card.grid_columnconfigure(1, weight=1)

        thumb_frame = ctk.CTkFrame(
            self.preview_card,
            width=THUMBNAIL_SIZE[0],
            height=THUMBNAIL_SIZE[1],
            corner_radius=THUMBNAIL_RADIUS,
            fg_color="transparent",
        )
        thumb_frame.grid(row=0, column=0, padx=(16, 18), pady=14, sticky="nw")
        thumb_frame.grid_propagate(False)

        self.thumbnail_label = ctk.CTkLabel(
            thumb_frame,
            text="",
            image=icons.placeholder_thumb,
            fg_color="transparent",
        )
        self.thumbnail_label.place(relx=0.5, rely=0.5, anchor="center")

        info_col = ctk.CTkFrame(self.preview_card, fg_color="transparent")
        info_col.grid(row=0, column=1, padx=(0, 18), pady=14, sticky="nsew")
        info_col.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            info_col,
            text="MEDIA PREVIEW",
            font=self.app.font(10, "bold"),
            text_color=COLOR_ACCENT_BRIGHT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))

        self.preview_title_label = ctk.CTkLabel(
            info_col,
            text="No media loaded",
            font=self.app.font(16, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=self._last_preview_wrap,
        )
        self.preview_title_label.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        tags_row = ctk.CTkFrame(info_col, fg_color="transparent")
        tags_row.grid(row=2, column=0, sticky="w", pady=(0, 8))

        channel_pill = ctk.CTkFrame(
            tags_row,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE_ELEVATED,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        channel_pill.pack(side="left", padx=(0, 8))
        self.preview_channel_label = ctk.CTkLabel(
            channel_pill,
            text="  Channel: --",
            image=icons.channel,
            compound="left",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            padx=10,
            pady=4,
        )
        self.preview_channel_label.pack()

        duration_pill = ctk.CTkFrame(
            tags_row,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_TEAL_SOFT,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        duration_pill.pack(side="left", padx=(0, 8))
        self.preview_duration_badge = ctk.CTkLabel(
            duration_pill,
            text="  --:--",
            image=icons.clock,
            compound="left",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEAL_TEXT,
            padx=10,
            pady=4,
        )
        self.preview_duration_badge.pack()

        self.preview_extra_pill = ctk.CTkFrame(
            tags_row,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_INFO_BG,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        self.preview_extra_label = ctk.CTkLabel(
            self.preview_extra_pill,
            text="",
            font=self.app.font(11, "bold"),
            text_color=COLOR_INFO,
            padx=10,
            pady=4,
        )
        self.preview_extra_label.pack()

        self.preview_hint_label = ctk.CTkLabel(
            info_col,
            text="Paste or enter a URL above to inspect metadata and available resolutions.",
            font=self.app.font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        )
        self.preview_hint_label.grid(row=3, column=0, sticky="w")

        self.preview_card.bind("<Configure>", self._on_preview_card_resize)

    def _build_settings_card(self) -> None:
        icons = self.app.icons
        settings_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        settings_card.grid(row=3, column=0, sticky="ew", pady=(0, 12), padx=(0, 6))
        settings_card.grid_columnconfigure(0, weight=1)
        settings_card.grid_columnconfigure(1, weight=1)

        self._make_step_header(
            settings_card, "2", "Output Settings"
        ).grid(row=0, column=0, columnspan=2, padx=16, pady=(12, 8), sticky="w")

        format_col = ctk.CTkFrame(settings_card, fg_color="transparent")
        format_col.grid(row=1, column=0, padx=(16, 10), pady=(0, 10), sticky="ew")
        format_col.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            format_col,
            text="Format",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 5))

        self.format_menu = ctk.CTkSegmentedButton(
            format_col,
            values=[FORMAT_MP4, FORMAT_MP3],
            variable=self.app.format_var,
            height=38,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE,
            selected_color=COLOR_SEG_SELECTED,
            selected_hover_color=COLOR_SEG_SELECTED_HOVER,
            unselected_color=COLOR_SURFACE,
            unselected_hover_color=COLOR_SURFACE_ELEVATED,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(13, "bold"),
            command=self._on_format_changed,
        )
        self.format_menu.grid(row=1, column=0, sticky="ew")

        quality_col = ctk.CTkFrame(settings_card, fg_color="transparent")
        quality_col.grid(row=1, column=1, padx=(10, 16), pady=(0, 10), sticky="ew")
        quality_col.grid_columnconfigure(0, weight=1)

        self.quality_title_label = ctk.CTkLabel(
            quality_col,
            text="Quality",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        )
        self.quality_title_label.grid(row=0, column=0, sticky="w", pady=(0, 5))

        self.quality_menu = ctk.CTkOptionMenu(
            quality_col,
            values=DEFAULT_VIDEO_QUALITIES,
            variable=self.app.quality_var,
            height=38,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE,
            button_color=COLOR_SURFACE_ELEVATED,
            button_hover_color=COLOR_ACCENT,
            dropdown_fg_color=COLOR_CARD,
            dropdown_hover_color=COLOR_ACCENT,
            dropdown_text_color=COLOR_TEXT_PRIMARY,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(13, "bold"),
            dropdown_font=self.app.font(13),
            command=self._on_quality_changed,
        )
        self.quality_menu.grid(row=1, column=0, sticky="ew")

        save_row = ctk.CTkFrame(settings_card, fg_color="transparent")
        save_row.grid(row=2, column=0, columnspan=2, padx=16, pady=(2, 14), sticky="ew")
        save_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            save_row,
            text="Destination Folder",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 5))

        self.save_path_entry = ctk.CTkEntry(
            save_row,
            textvariable=self.app.save_dir_var,
            state="readonly",
            height=38,
            corner_radius=CONTROL_RADIUS,
            border_width=1,
            border_color=COLOR_BORDER,
            fg_color=COLOR_SURFACE,
            text_color=COLOR_TEXT_SECONDARY,
            font=self.app.font(12),
        )
        self.save_path_entry.grid(row=1, column=0, padx=(0, 8), sticky="ew")

        self.browse_btn = ctk.CTkButton(
            save_row,
            text=" Browse",
            image=icons.folder,
            compound="left",
            width=106,
            height=38,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=self._on_browse_clicked,
        )
        self.browse_btn.grid(row=1, column=1, padx=(0, 8))
        ToolTip(self.browse_btn, "Select destination folder")

        self.open_save_dir_btn = ctk.CTkButton(
            save_row,
            text="Open",
            width=66,
            height=38,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=lambda: self.app.open_location("", self.app.save_dir_var.get()),
        )
        self.open_save_dir_btn.grid(row=1, column=2)
        ToolTip(self.open_save_dir_btn, "Open destination folder in File Explorer")

    def _build_download_card(self) -> None:
        icons = self.app.icons
        download_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        download_card.grid(row=4, column=0, sticky="ew", padx=(0, 6), pady=(0, 6))
        download_card.grid_columnconfigure(0, weight=1)

        action_row = ctk.CTkFrame(download_card, fg_color="transparent")
        action_row.grid(row=0, column=0, padx=16, pady=(14, 12), sticky="ew")
        action_row.grid_columnconfigure(0, weight=1)

        self.download_btn = ctk.CTkButton(
            action_row,
            text="  Download",
            image=icons.download,
            compound="left",
            height=46,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_CTA,
            hover_color=COLOR_CTA_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(15, "bold"),
            command=self._on_download_clicked,
        )
        self.download_btn.grid(row=0, column=0, sticky="ew")

        self.cancel_download_btn = ctk.CTkButton(
            action_row,
            text=" Cancel",
            image=icons.stop,
            compound="left",
            width=126,
            height=46,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_DANGER,
            hover_color=COLOR_DANGER_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(13, "bold"),
            command=self._on_cancel_download_clicked,
        )

        metrics_row = ctk.CTkFrame(download_card, fg_color="transparent")
        metrics_row.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        metrics_row.grid_columnconfigure(0, weight=1)

        self.percent_label = ctk.CTkLabel(
            metrics_row,
            text="0.0%",
            font=self.app.font(14, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        )
        self.percent_label.grid(row=0, column=0, sticky="w")

        right_metrics = ctk.CTkFrame(metrics_row, fg_color="transparent")
        right_metrics.grid(row=0, column=1, sticky="e")

        self.speed_label = ctk.CTkLabel(
            right_metrics,
            text="Speed: --",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self.speed_label.pack(side="left", padx=(0, 14))

        self.eta_label = ctk.CTkLabel(
            right_metrics,
            text="ETA: --",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self.eta_label.pack(side="left")

        self.progress_bar = ctk.CTkProgressBar(
            download_card,
            height=10,
            corner_radius=5,
            fg_color=COLOR_SURFACE_ELEVATED,
            progress_color=COLOR_ACCENT_BRIGHT,
        )
        self.progress_bar.set(0.0)
        self.progress_bar.grid(row=2, column=0, padx=16, pady=(0, 10), sticky="ew")

        status_row = ctk.CTkFrame(download_card, fg_color="transparent")
        status_row.grid(row=3, column=0, padx=16, pady=(0, 14), sticky="ew")
        status_row.grid_columnconfigure(0, weight=1)

        self.status_label = ctk.CTkLabel(
            status_row,
            text="Ready",
            font=self.app.font(12),
            text_color=COLOR_TEXT_MUTED,
            anchor="w",
        )
        self.status_label.grid(row=0, column=0, sticky="w")

        self.done_actions_frame = ctk.CTkFrame(status_row, fg_color="transparent")

        ctk.CTkButton(
            self.done_actions_frame,
            text=" Open File",
            image=icons.play,
            compound="left",
            width=98,
            height=30,
            corner_radius=7,
            fg_color=COLOR_CTA,
            hover_color=COLOR_CTA_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(11, "bold"),
            command=lambda: self.app.play_file(self._last_saved_path),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            self.done_actions_frame,
            text=" Reveal in Folder",
            image=icons.folder,
            compound="left",
            width=136,
            height=30,
            corner_radius=7,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(11, "bold"),
            command=lambda: self.app.open_location(self._last_saved_path, self.app.save_dir_var.get()),
        ).pack(side="left")

    def _on_preview_card_resize(self, event: tk.Event[Any]) -> None:
        available = max(220, event.width - THUMBNAIL_SIZE[0] - 80)
        if abs(available - self._last_preview_wrap) >= 12:
            self._last_preview_wrap = available
            self.preview_title_label.configure(wraplength=available)

    # ------------------------------------------------------------------
    # Options & Interactions
    # ------------------------------------------------------------------

    def sync_option_controls(self) -> None:
        is_mp3 = self.app.format_var.get() == FORMAT_MP3

        if is_mp3:
            self.quality_title_label.configure(text="Audio Bitrate")
            self.quality_menu.configure(values=AUDIO_BITRATE_OPTIONS)
            if self.app.saved_audio_bitrate not in AUDIO_BITRATE_OPTIONS:
                self.app.saved_audio_bitrate = BITRATE_192
            self.app.quality_var.set(self.app.saved_audio_bitrate)
        else:
            self.quality_title_label.configure(text="Quality")
            if self.current_video_info and self.current_video_info.available_qualities:
                self._populate_dynamic_video_qualities(self.current_video_info.available_qualities)
            else:
                self._quality_option_map.clear()
                self.quality_menu.configure(values=DEFAULT_VIDEO_QUALITIES)
                target = (
                    self.app.saved_video_quality
                    if self.app.saved_video_quality in DEFAULT_VIDEO_QUALITIES
                    else QUALITY_BEST
                )
                self.app.quality_var.set(target)

    def _populate_dynamic_video_qualities(self, options: list[QualityOption]) -> None:
        if not options:
            self._quality_option_map.clear()
            self.quality_menu.configure(values=DEFAULT_VIDEO_QUALITIES)
            self.app.quality_var.set(QUALITY_BEST)
            return
        self._quality_option_map = {opt.display_label: opt for opt in options}
        labels = [opt.display_label for opt in options]
        self.quality_menu.configure(values=labels)

        preferred_height = parse_height_from_quality(self.app.saved_video_quality)
        selected_label = labels[0]
        if preferred_height is not None:
            exact = next((o.display_label for o in options if o.height == preferred_height), None)
            if exact:
                selected_label = exact
            else:
                le_opt = next(
                    (o.display_label for o in options if o.height and o.height <= preferred_height),
                    None,
                )
                if le_opt:
                    selected_label = le_opt
        self.app.quality_var.set(selected_label)

    def _on_format_changed(self, selected_format: str) -> None:
        self.sync_option_controls()
        self.app.persist_settings()
        if selected_format == FORMAT_MP3 and not is_ffmpeg_available():
            self.set_status("MP3 audio extraction requires FFmpeg on the system PATH.", COLOR_WARNING)
        elif not self.is_busy:
            self.set_status("Ready", COLOR_TEXT_MUTED)

    def _on_quality_changed(self, selected_value: str) -> None:
        if self.app.format_var.get() == FORMAT_MP3:
            self.app.saved_audio_bitrate = selected_value
        else:
            self.app.saved_video_quality = clean_quality_label(selected_value)
        self.app.persist_settings()

    def _on_browse_clicked(self) -> None:
        selected = filedialog.askdirectory(
            title="Select Destination Folder",
            initialdir=self.app.save_dir_var.get() or str(Path.home()),
        )
        if selected:
            self.app.save_dir_var.set(selected)
            self.app.persist_settings()
            self.app.notify_save_dir_changed()

    def _on_clear_url_clicked(self) -> None:
        if self.is_busy:
            return
        self.url_entry.delete(0, "end")
        self.playlist_banner.grid_forget()
        self.done_actions_frame.grid_forget()
        self.current_video_info = None
        self._current_thumb_image = None
        self._quality_option_map.clear()
        self.thumbnail_label.configure(image=self.app.icons.placeholder_thumb)
        self.preview_title_label.configure(text="No media loaded")
        self.preview_channel_label.configure(text="  Channel: --")
        self.preview_duration_badge.configure(text="  --:--")
        self.preview_extra_pill.pack_forget()
        self.preview_hint_label.configure(
            text="Paste or enter a URL above to inspect metadata and available resolutions."
        )
        self.sync_option_controls()
        self._reset_progress_ui("Ready", COLOR_TEXT_MUTED)

    def _reset_progress_ui(self, status_text: str, status_color: str | tuple[str, str]) -> None:
        """Reset progress bar and download metrics to idle defaults."""
        self.progress_bar.configure(progress_color=COLOR_ACCENT_BRIGHT)
        self.progress_bar.set(0.0)
        self.percent_label.configure(text="0.0%")
        self.speed_label.configure(text="Speed: --")
        self.eta_label.configure(text="ETA: --")
        self.set_status(status_text, status_color)

    def _load_rounded_thumbnail(self, thumbnail_url: str | None) -> Image.Image | None:
        """Download thumbnail and apply cached rounded-corner alpha mask."""
        pil_thumb = self.app.downloader.fetch_thumbnail(thumbnail_url, size=THUMBNAIL_SIZE)
        if pil_thumb is None:
            return None
        try:
            return apply_rounded_corners(pil_thumb, radius=THUMBNAIL_RADIUS)
        finally:
            pil_thumb.close()

    def _on_paste_clicked(self) -> None:
        if self.is_busy:
            return
        try:
            clipboard_text = self.app.clipboard_get().strip()
        except tk.TclError:
            self.set_status("Clipboard is empty.", COLOR_WARNING)
            return

        if not clipboard_text:
            self.set_status("Clipboard does not contain any text.", COLOR_WARNING)
            return

        first_line = clipboard_text.splitlines()[0].strip()
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, first_line)

        if has_playlist_context(first_line):
            self.playlist_banner.grid(row=2, column=0, columnspan=5, padx=16, pady=(0, 12), sticky="ew")
        else:
            self.playlist_banner.grid_forget()

        if is_valid_url(first_line) and not is_pure_playlist_url(first_line):
            self._on_fetch_clicked()
        elif is_pure_playlist_url(first_line):
            self.set_status(
                "Playlist URL detected. Select Open in Queue above to load all entries.",
                COLOR_INFO,
            )
        else:
            self.set_status("Text pasted from clipboard.", COLOR_TEXT_SECONDARY)

    def _on_open_playlist_in_queue(self) -> None:
        url = self.url_entry.get().strip()
        if url:
            self.app.open_url_in_queue(url, auto_load=True)

    def _on_add_current_to_queue(self) -> None:
        url = self.url_entry.get().strip()
        if not url:
            self.set_status("Enter a media or playlist URL first.", COLOR_ERROR)
            messagebox.showwarning("Missing URL", "Enter or paste a media or playlist URL first.")
            return
        if not is_valid_url(url):
            msg = "Enter a valid URL starting with http:// or https://."
            self.set_status(msg, COLOR_ERROR)
            messagebox.showerror("Invalid URL", msg)
            return

        if is_pure_playlist_url(url):
            self.app.open_url_in_queue(url, auto_load=True)
            return

        if self.current_video_info and self.current_video_info.url == url:
            added = self.app.add_video_to_queue(
                url=self.current_video_info.webpage_url,
                title=self.current_video_info.title,
                channel=self.current_video_info.channel,
                duration_str=self.current_video_info.duration_str,
            )
            if added:
                self.set_status("Added to queue.", COLOR_SUCCESS)
            else:
                self.set_status("This item is already in the queue.", COLOR_WARNING)
            return

        self.set_status("Adding URL to queue...", COLOR_INFO)
        self.app.load_url_into_queue(url, switch_to_queue=False)

    def _on_fetch_clicked(self) -> None:
        if self.is_busy:
            return

        url = self.url_entry.get().strip()
        if not url:
            self.set_status("Enter a media URL first.", COLOR_ERROR)
            messagebox.showwarning("Missing URL", "Enter or paste a media URL first.")
            return

        if not is_valid_url(url):
            msg = "Enter a valid URL starting with http:// or https://."
            self.set_status(msg, COLOR_ERROR)
            messagebox.showerror("Invalid URL", msg)
            return

        if is_pure_playlist_url(url):
            self.playlist_banner.grid(row=2, column=0, columnspan=5, padx=16, pady=(0, 12), sticky="ew")
            if messagebox.askyesno(
                "Playlist Detected",
                "This URL points to a playlist.\n\n"
                "Open it in the Queue view to select and download items in batch?",
            ):
                self.app.open_url_in_queue(url, auto_load=True)
                return

        self.is_fetching = True
        self.done_actions_frame.grid_forget()
        self.current_video_info = None
        self._current_thumb_image = None
        self._quality_option_map.clear()
        self.thumbnail_label.configure(image=self.app.icons.placeholder_thumb)
        self.preview_extra_pill.pack_forget()
        self._set_controls_busy(fetching=True)
        self.set_status("Retrieving media metadata and available formats...", COLOR_INFO)
        self.preview_title_label.configure(text="Loading metadata...")
        self.preview_channel_label.configure(text="  Fetching...")
        self.preview_duration_badge.configure(text="  --:--")
        self.preview_hint_label.configure(text="Requesting media details via yt-dlp...")

        cookies = self.app.cookies_browser_var.get()
        worker = threading.Thread(target=self._fetch_worker, args=(url, cookies), daemon=True)
        worker.start()

    def _fetch_worker(self, url: str, cookies_browser: str) -> None:
        try:
            info = self.app.downloader.fetch_info(url, cookies_browser=cookies_browser)
            pil_thumb = self._load_rounded_thumbnail(info.thumbnail_url)
            self.app.schedule_ui(self._on_fetch_success, info, pil_thumb)
        except InvalidURLError as exc:
            self.app.schedule_ui(self._on_fetch_error, "Invalid URL", str(exc))
        except NetworkError as exc:
            self.app.schedule_ui(self._on_fetch_error, "Network Error", str(exc))
        except DownloadError as exc:
            self.app.schedule_ui(self._on_fetch_error, "Fetch Error", str(exc))
        except (OSError, ValueError, RuntimeError) as exc:
            _log.error("Unexpected fetch worker error for %s: %s", url, exc, exc_info=True)
            self.app.schedule_ui(self._on_fetch_error, "Unexpected Error", str(exc))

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
            self.thumbnail_label.configure(image=self.app.icons.placeholder_thumb)

        self.preview_title_label.configure(text=info.title)
        self.preview_channel_label.configure(text=f"  {info.channel}")
        self.preview_duration_badge.configure(text=f"  {info.duration_str}")

        if info.available_qualities and info.available_qualities[0].height:
            self.preview_extra_label.configure(text=f"Max {info.available_qualities[0].short_label}")
            self.preview_extra_pill.pack(side="left")
        else:
            self.preview_extra_pill.pack_forget()

        if info.has_playlist_param:
            self.playlist_banner.grid(row=2, column=0, columnspan=5, padx=16, pady=(0, 12), sticky="ew")
        else:
            self.playlist_banner.grid_forget()

        self.sync_option_controls()

        res_count = len(info.available_qualities)
        self.preview_hint_label.configure(
            text=f"{res_count} quality {'option' if res_count == 1 else 'options'} available. Select Download to begin."
        )
        self.set_status("Ready to download.", COLOR_SUCCESS)

    def _on_fetch_error(self, title: str, message: str) -> None:
        self.is_fetching = False
        self.current_video_info = None
        self._current_thumb_image = None
        self._quality_option_map.clear()
        self._set_controls_busy(fetching=False)
        self.sync_option_controls()
        self.preview_title_label.configure(text="Unable to load media")
        self.preview_channel_label.configure(text="  Channel: --")
        self.preview_duration_badge.configure(text="  --:--")
        self.preview_extra_pill.pack_forget()
        self.preview_hint_label.configure(text="Verify the URL and try again.")
        self.thumbnail_label.configure(image=self.app.icons.placeholder_thumb)
        self.set_status(message, COLOR_ERROR)
        messagebox.showerror(title, message)

    def _on_download_clicked(self) -> None:
        if self.is_busy:
            return
        if self.app.is_queue_busy():
            messagebox.showinfo(
                "Queue in Progress",
                "Wait for the active batch download to finish before starting a single download.",
            )
            return

        url = self.url_entry.get().strip()
        if not url:
            self.set_status("Enter a media URL before downloading.", COLOR_ERROR)
            messagebox.showwarning("Missing URL", "Enter or paste a media URL first.")
            return

        if not is_valid_url(url):
            msg = "Enter a valid URL starting with http:// or https://."
            self.set_status(msg, COLOR_ERROR)
            messagebox.showerror("Invalid URL", msg)
            return

        output_dir = self.app.save_dir_var.get().strip()
        dest_path = Path(output_dir) if output_dir else Path()
        if not output_dir or not dest_path.is_dir():
            self.set_status("Select a valid destination folder.", COLOR_ERROR)
            messagebox.showwarning("Invalid Directory", "Select a valid destination folder.")
            return

        if not is_writable_directory(dest_path):
            msg = "The selected destination folder is not writable. Choose another directory."
            self.set_status(msg, COLOR_ERROR)
            messagebox.showerror("Directory Not Writable", msg)
            return

        format_type = self.app.format_var.get()
        selected_quality_str = self.app.quality_var.get()
        audio_bitrate = selected_quality_str if format_type == FORMAT_MP3 else self.app.saved_audio_bitrate

        quality_opt = self._quality_option_map.get(selected_quality_str)
        max_height = (
            (quality_opt.stream_height or quality_opt.height)
            if quality_opt
            else parse_height_from_quality(selected_quality_str)
        )
        quality_history_label = (
            audio_bitrate
            if format_type == FORMAT_MP3
            else (quality_opt.short_label if quality_opt else clean_quality_label(selected_quality_str))
        )

        if format_type == FORMAT_MP3 and not is_ffmpeg_available():
            msg = (
                "FFmpeg is required to extract and convert audio to MP3.\n\n"
                "Install FFmpeg (e.g., winget install Gyan.FFmpeg) and restart DevioFetch."
            )
            self.set_status("FFmpeg is required for MP3 audio conversion.", COLOR_ERROR)
            messagebox.showerror("FFmpeg Required", msg)
            return

        cookies = self.app.cookies_browser_var.get()
        self.app.persist_settings()
        self._cancel_event.clear()
        self.done_actions_frame.grid_forget()
        self.is_downloading = True
        self._set_controls_busy(downloading=True)
        self.cancel_download_btn.configure(state="normal", text=" Cancel")
        self.cancel_download_btn.grid(row=0, column=1, padx=(10, 0))
        self._reset_progress_ui("Starting download...", COLOR_INFO)

        worker = threading.Thread(
            target=self._download_worker,
            args=(
                url,
                format_type,
                selected_quality_str,
                quality_history_label,
                max_height,
                audio_bitrate,
                cookies,
                output_dir,
            ),
            daemon=True,
        )
        worker.start()

    def _on_cancel_download_clicked(self) -> None:
        if not self.is_downloading:
            return
        self._cancel_event.set()
        self.cancel_download_btn.configure(state="disabled", text=" Stopping...")
        self.set_status("Cancelling download and cleaning up partial files...", COLOR_WARNING)

    def _download_worker(
        self,
        url: str,
        format_type: str,
        quality_label: str,
        quality_history_label: str,
        max_height: int | None,
        audio_bitrate: str,
        cookies_browser: str,
        output_dir: str,
    ) -> None:
        last_emit = 0.0

        def handle_progress(progress: ProgressInfo) -> None:
            nonlocal last_emit
            now = time.monotonic()
            if progress.status == "downloading" and (now - last_emit) < 0.08:
                return
            last_emit = now
            self.app.schedule_ui(self._update_progress_ui, progress)

        try:
            video_info = self.current_video_info
            if video_info is None or video_info.url != url:
                if self._cancel_event.is_set():
                    raise DownloadCancelledError("Download cancelled by user.")
                self.app.schedule_ui(
                    self.set_status,
                    "Fetching video info before downloading...",
                    COLOR_INFO,
                )
                video_info = self.app.downloader.fetch_info(url, cookies_browser=cookies_browser)
                pil_thumb = self._load_rounded_thumbnail(video_info.thumbnail_url)
                self.app.schedule_ui(self._apply_video_preview_only, video_info, pil_thumb)

            saved_path = self.app.downloader.download(
                url=url,
                format_type=format_type,
                quality=quality_label,
                max_height=max_height,
                audio_bitrate=audio_bitrate,
                cookies_browser=cookies_browser,
                output_dir=output_dir,
                cancel_event=self._cancel_event,
                on_progress=handle_progress,
            )

            self.app.history_manager.add_entry(
                title=video_info.title,
                channel=video_info.channel,
                url=video_info.webpage_url,
                duration=video_info.duration_str,
                format_type=format_type,
                quality=quality_history_label,
                file_path=saved_path,
                save_dir=output_dir,
            )
            self.app.schedule_ui(self._on_download_success, video_info.title, saved_path)

        except DownloadCancelledError:
            self.app.schedule_ui(self._on_download_cancelled)
        except FFmpegMissingError as exc:
            self.app.schedule_ui(self._on_download_error, "FFmpeg Required", str(exc))
        except InvalidURLError as exc:
            self.app.schedule_ui(self._on_download_error, "Invalid URL", str(exc))
        except NetworkError as exc:
            self.app.schedule_ui(self._on_download_error, "Network Error", str(exc))
        except DownloadError as exc:
            self.app.schedule_ui(self._on_download_error, "Download Failed", str(exc))
        except (OSError, ValueError, RuntimeError) as exc:
            _log.error("Unexpected download worker error for %s: %s", url, exc, exc_info=True)
            self.app.schedule_ui(self._on_download_error, "Unexpected Error", str(exc))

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
        self.set_status(progress.message, COLOR_INFO)

    def _on_download_success(self, title: str, saved_path: str) -> None:
        self.is_downloading = False
        self._last_saved_path = saved_path
        self.cancel_download_btn.grid_forget()
        self._set_controls_busy(downloading=False)
        self.progress_bar.configure(progress_color=COLOR_SUCCESS)
        self.progress_bar.set(1.0)
        self.percent_label.configure(text="100.0%")
        self.speed_label.configure(text="Speed: --")
        self.eta_label.configure(text="ETA: 00:00")
        short_name = Path(saved_path).name
        if len(short_name) > 52:
            short_name = short_name[:49] + "..."
        self.set_status(f"Saved: {short_name}", COLOR_SUCCESS)
        self.preview_hint_label.configure(
            text="Download complete. Open the file below or view it in History."
        )
        self.done_actions_frame.grid(row=0, column=1, padx=(10, 0), sticky="e")
        self.app.notify_history_updated()

    def _on_download_cancelled(self) -> None:
        self.is_downloading = False
        self.cancel_download_btn.grid_forget()
        self._set_controls_busy(downloading=False)
        self._reset_progress_ui("Download cancelled.", COLOR_WARNING)
        self.preview_hint_label.configure(text="Download cancelled. Ready to retry.")

    def _on_download_error(self, title: str, message: str) -> None:
        self.is_downloading = False
        self.cancel_download_btn.grid_forget()
        self._set_controls_busy(downloading=False)
        self._reset_progress_ui(message, COLOR_ERROR)
        messagebox.showerror(title, message)

    def _set_controls_busy(self, *, fetching: bool = False, downloading: bool = False) -> None:
        busy = fetching or downloading
        state = "disabled" if busy else "normal"
        self.url_entry.configure(state=state)
        self.clear_url_btn.configure(state=state)
        self.paste_btn.configure(state=state)
        self.fetch_btn.configure(state=state, text=" Fetching..." if fetching else " Fetch")
        self.add_to_queue_btn.configure(state=state)
        self.format_menu.configure(state=state)
        self.quality_menu.configure(state=state)
        self.browse_btn.configure(state=state)
        self.download_btn.configure(
            state=state,
            text="  Downloading..." if downloading else "  Download",
        )
