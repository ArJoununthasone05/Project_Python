"""Settings & Diagnostics view (Browser Cookies, yt-dlp Updater, FFmpeg, Logs)."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk

from app_paths import LOG_FILE, get_data_dir, is_frozen
from downloader import (
    COOKIE_BROWSER_NONE,
    COOKIE_BROWSER_OPTIONS,
    get_ffmpeg_path,
    get_yt_dlp_version,
    update_yt_dlp,
)
from theme import (
    CARD_RADIUS,
    COLOR_ACCENT,
    COLOR_ACCENT_BRIGHT,
    COLOR_ACCENT_HOVER,
    COLOR_BG,
    COLOR_BORDER,
    COLOR_BTN_SECONDARY,
    COLOR_BTN_SECONDARY_HOVER,
    COLOR_CARD,
    COLOR_ERROR,
    COLOR_ERROR_BG,
    COLOR_INFO,
    COLOR_SEG_SELECTED,
    COLOR_SEG_SELECTED_HOVER,
    COLOR_SUCCESS,
    COLOR_SURFACE,
    COLOR_SURFACE_ELEVATED,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    COLOR_WARNING,
    CONTROL_RADIUS,
    ToolTip,
)

if TYPE_CHECKING:
    from main import VideoDownloaderApp


class SettingsView(ctk.CTkScrollableFrame):
    """Settings page for Browser Cookies, yt-dlp updates, FFmpeg check, and log access."""

    def __init__(self, master: ctk.CTkBaseClass | tk.Misc, app: VideoDownloaderApp) -> None:
        super().__init__(
            master,
            fg_color=COLOR_BG,
            corner_radius=0,
            scrollbar_button_color=COLOR_BORDER,
            scrollbar_button_hover_color=COLOR_ACCENT,
        )
        self.app: VideoDownloaderApp = app
        self._is_updating_ytdlp = False

        self.grid_columnconfigure(0, weight=1)
        self._build_ui()
        self.refresh_status()

    def _build_ui(self) -> None:
        self._build_header()
        self._build_appearance_card()
        self._build_cookies_card()
        self._build_engine_card()
        self._build_diagnostics_card()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14), padx=(0, 6))

        ctk.CTkLabel(
            header,
            text="Settings",
            font=self.app.font(23, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="Manage interface appearance, browser authentication, media engine, and diagnostics.",
            font=self.app.font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))

    def _build_appearance_card(self) -> None:
        appearance_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        appearance_card.grid(row=1, column=0, sticky="ew", pady=(0, 12), padx=(0, 6))
        appearance_card.grid_columnconfigure(0, weight=1)

        info_box = ctk.CTkFrame(appearance_card, fg_color="transparent")
        info_box.grid(row=0, column=0, padx=16, pady=14, sticky="w")

        ctk.CTkLabel(
            info_box,
            text="APPEARANCE",
            font=self.app.font(10, "bold"),
            text_color=COLOR_ACCENT_BRIGHT,
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            info_box,
            text="Color Theme",
            font=self.app.font(14, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        ctk.CTkLabel(
            info_box,
            text="Choose between Dark and Light interface themes.",
            font=self.app.font(11),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        self.appearance_seg = ctk.CTkSegmentedButton(
            appearance_card,
            values=["Dark", "Light"],
            variable=self.app.theme_switch_var,
            width=164,
            height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE,
            selected_color=COLOR_SEG_SELECTED,
            selected_hover_color=COLOR_SEG_SELECTED_HOVER,
            unselected_color=COLOR_SURFACE,
            unselected_hover_color=COLOR_SURFACE_ELEVATED,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=self._on_appearance_selected,
        )
        self.appearance_seg.grid(row=0, column=1, padx=16, pady=14, sticky="e")

    def _build_cookies_card(self) -> None:
        cookies_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        cookies_card.grid(row=2, column=0, sticky="ew", pady=(0, 12), padx=(0, 6))
        cookies_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            cookies_card,
            text="AUTHENTICATION",
            font=self.app.font(10, "bold"),
            text_color=COLOR_ACCENT_BRIGHT,
            anchor="w",
        ).grid(row=0, column=0, padx=16, pady=(14, 2), sticky="w")

        ctk.CTkLabel(
            cookies_card,
            text="Browser Cookies",
            font=self.app.font(14, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).grid(row=1, column=0, padx=16, pady=(0, 4), sticky="w")

        ctk.CTkLabel(
            cookies_card,
            text=(
                "Optional. Read session cookies from an installed browser for age-restricted or "
                "account-restricted media. Close Chrome or Edge on Windows before downloading, or use Firefox."
            ),
            font=self.app.font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=640,
        ).grid(row=2, column=0, padx=16, pady=(0, 12), sticky="w")

        cookie_row = ctk.CTkFrame(cookies_card, fg_color="transparent")
        cookie_row.grid(row=3, column=0, padx=16, pady=(0, 16), sticky="ew")

        ctk.CTkLabel(
            cookie_row,
            text="Cookie Source:",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
        ).pack(side="left", padx=(0, 12))

        self.cookies_menu = ctk.CTkOptionMenu(
            cookie_row,
            values=COOKIE_BROWSER_OPTIONS,
            variable=self.app.cookies_browser_var,
            width=190,
            height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE,
            button_color=COLOR_SURFACE_ELEVATED,
            button_hover_color=COLOR_ACCENT,
            dropdown_fg_color=COLOR_CARD,
            dropdown_hover_color=COLOR_ACCENT,
            dropdown_text_color=COLOR_TEXT_PRIMARY,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            dropdown_font=self.app.font(12),
            command=self._on_cookies_changed,
        )
        self.cookies_menu.pack(side="left")

        self.cookies_status_label = ctk.CTkLabel(
            cookie_row,
            text="",
            font=self.app.font(11),
            text_color=COLOR_TEXT_MUTED,
        )
        self.cookies_status_label.pack(side="left", padx=(14, 0))

    def _build_engine_card(self) -> None:
        icons = self.app.icons
        engine_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        engine_card.grid(row=3, column=0, sticky="ew", pady=(0, 12), padx=(0, 6))
        engine_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            engine_card,
            text="ENGINE & DEPENDENCIES",
            font=self.app.font(10, "bold"),
            text_color=COLOR_ACCENT_BRIGHT,
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, padx=16, pady=(14, 8), sticky="w")

        # yt-dlp row
        ytdlp_row = ctk.CTkFrame(engine_card, corner_radius=CONTROL_RADIUS, fg_color=COLOR_SURFACE)
        ytdlp_row.grid(row=1, column=0, padx=16, pady=(0, 10), sticky="ew")
        ytdlp_row.grid_columnconfigure(0, weight=1)

        yt_info = ctk.CTkFrame(ytdlp_row, fg_color="transparent")
        yt_info.grid(row=0, column=0, padx=14, pady=12, sticky="w")

        self.ytdlp_version_label = ctk.CTkLabel(
            yt_info,
            text=f"yt-dlp Engine  •  v{get_yt_dlp_version()}",
            font=self.app.font(13, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        )
        self.ytdlp_version_label.pack(anchor="w")

        self.ytdlp_status_label = ctk.CTkLabel(
            yt_info,
            text="Update yt-dlp if supported sites change their media extractors.",
            font=self.app.font(11),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        )
        self.ytdlp_status_label.pack(anchor="w", pady=(2, 0))

        self.update_ytdlp_btn = ctk.CTkButton(
            ytdlp_row,
            text=" Update yt-dlp",
            image=icons.reload_white,
            compound="left",
            width=146,
            height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(12, "bold"),
            command=self._on_update_ytdlp_clicked,
        )
        self.update_ytdlp_btn.grid(row=0, column=1, padx=14, pady=12)
        ToolTip(
            self.update_ytdlp_btn,
            "Updates are provided through new DevioFetch releases"
            if is_frozen()
            else "Upgrade yt-dlp to the latest release",
        )

        # FFmpeg row
        ffmpeg_row = ctk.CTkFrame(engine_card, corner_radius=CONTROL_RADIUS, fg_color=COLOR_SURFACE)
        ffmpeg_row.grid(row=2, column=0, padx=16, pady=(0, 16), sticky="ew")
        ffmpeg_row.grid_columnconfigure(0, weight=1)

        ff_info = ctk.CTkFrame(ffmpeg_row, fg_color="transparent")
        ff_info.grid(row=0, column=0, padx=14, pady=12, sticky="w")

        self.ffmpeg_title_label = ctk.CTkLabel(
            ff_info,
            text="FFmpeg Status",
            font=self.app.font(13, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        )
        self.ffmpeg_title_label.pack(anchor="w")

        self.ffmpeg_path_label = ctk.CTkLabel(
            ff_info,
            text="Checking...",
            font=self.app.font(11),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
            wraplength=480,
            justify="left",
        )
        self.ffmpeg_path_label.pack(anchor="w", pady=(2, 0))

        self.recheck_ffmpeg_btn = ctk.CTkButton(
            ffmpeg_row,
            text="Verify",
            width=96,
            height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=self._on_recheck_ffmpeg,
        )
        self.recheck_ffmpeg_btn.grid(row=0, column=1, padx=14, pady=12)
        ToolTip(self.recheck_ffmpeg_btn, "Re-verify FFmpeg availability")

    def _build_diagnostics_card(self) -> None:
        icons = self.app.icons
        diag_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        diag_card.grid(row=4, column=0, sticky="ew", pady=(0, 8), padx=(0, 6))
        diag_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            diag_card,
            text="DIAGNOSTICS & DATA",
            font=self.app.font(10, "bold"),
            text_color=COLOR_ACCENT_BRIGHT,
            anchor="w",
        ).grid(row=0, column=0, padx=16, pady=(14, 4), sticky="w")

        ctk.CTkLabel(
            diag_card,
            text=f"Data Directory:  {get_data_dir()}",
            font=self.app.font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=620,
        ).grid(row=1, column=0, padx=16, pady=(0, 12), sticky="w")

        btn_row = ctk.CTkFrame(diag_card, fg_color="transparent")
        btn_row.grid(row=2, column=0, padx=16, pady=(0, 16), sticky="ew")

        ctk.CTkButton(
            btn_row,
            text=" Open Log",
            image=icons.folder,
            compound="left",
            width=120,
            height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=self._on_open_log_file,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_row,
            text=" Open Data Folder",
            image=icons.folder,
            compound="left",
            width=154,
            height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=lambda: self.app.open_location("", str(get_data_dir())),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_row,
            text="Reset Defaults",
            width=136,
            height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_ERROR_BG,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_ERROR,
            font=self.app.font(12, "bold"),
            command=self._on_reset_preferences,
        ).pack(side="right")

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------

    def refresh_status(self) -> None:
        ff_path = get_ffmpeg_path()
        if ff_path:
            self.ffmpeg_title_label.configure(text="FFmpeg Ready", text_color=COLOR_SUCCESS)
            self.ffmpeg_path_label.configure(text=ff_path)
        else:
            self.ffmpeg_title_label.configure(text="FFmpeg Not Found", text_color=COLOR_WARNING)
            self.ffmpeg_path_label.configure(
                text="Not detected on PATH or in the bundled bin directory. Install via: winget install Gyan.FFmpeg"
            )

        selected_cookie = self.app.cookies_browser_var.get()
        if selected_cookie == COOKIE_BROWSER_NONE:
            self.cookies_status_label.configure(text="Inactive — public access only", text_color=COLOR_TEXT_MUTED)
        else:
            self.cookies_status_label.configure(
                text=f"Active — using {selected_cookie} cookies",
                text_color=COLOR_INFO,
            )

        if is_frozen():
            self.update_ytdlp_btn.configure(state="disabled", text=" Bundled (.exe)")

    def _on_appearance_selected(self, value: str) -> None:
        self.app.set_appearance_mode(value)

    def _on_cookies_changed(self, _value: str) -> None:
        self.app.persist_settings()
        self.refresh_status()

    def _on_recheck_ffmpeg(self) -> None:
        self.app.refresh_ffmpeg_badge()
        self.refresh_status()

    def _on_update_ytdlp_clicked(self) -> None:
        if self._is_updating_ytdlp:
            return
        self._is_updating_ytdlp = True
        self.update_ytdlp_btn.configure(state="disabled", text=" Updating...")
        self.ytdlp_status_label.configure(
            text="Checking PyPI for the latest yt-dlp release...",
            text_color=COLOR_INFO,
        )
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _update_worker(self) -> None:
        ok, message = update_yt_dlp()
        self.app.schedule_ui(self._on_update_finished, ok, message)

    def _on_update_finished(self, ok: bool, message: str) -> None:
        self._is_updating_ytdlp = False
        self.update_ytdlp_btn.configure(state="normal", text=" Update yt-dlp")
        first_line = (message.splitlines() or ["Update finished."])[0]
        self.ytdlp_status_label.configure(
            text=first_line,
            text_color=COLOR_SUCCESS if ok else COLOR_ERROR,
        )
        if ok:
            messagebox.showinfo("yt-dlp Update", message)
        else:
            messagebox.showerror("yt-dlp Update Failed", message)

    def _on_open_log_file(self) -> None:
        if LOG_FILE.exists():
            self.app.play_file(str(LOG_FILE))
        else:
            self.app.open_location("", str(get_data_dir()))

    def _on_reset_preferences(self) -> None:
        if messagebox.askyesno(
            "Reset Defaults",
            "Restore appearance, format, quality, destination folder, and browser cookie settings to their defaults?\n\n"
            "Your download history will remain intact.",
        ):
            self.app.reset_preferences_to_defaults()
            self.refresh_status()
