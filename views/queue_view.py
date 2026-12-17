"""Queue & Playlist batch downloader view with pagination."""

from __future__ import annotations

from pathlib import Path
import threading
import time
import tkinter as tk
from tkinter import messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk

from downloader import (
    AUDIO_BITRATE_OPTIONS,
    DEFAULT_VIDEO_QUALITIES,
    FORMAT_MP3,
    FORMAT_MP4,
    QUALITY_BEST,
    DownloadCancelledError,
    DownloadError,
    PlaylistInfo,
    ProgressInfo,
    is_ffmpeg_available,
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
    COLOR_ERROR_BG,
    COLOR_INFO,
    COLOR_INFO_BG,
    COLOR_SUCCESS,
    COLOR_SUCCESS_BG,
    COLOR_SURFACE,
    COLOR_SURFACE_ELEVATED,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    COLOR_WARNING,
    COLOR_WARNING_BG,
    CONTROL_RADIUS,
    ToolTip,
)
from views.models import QueueItem

if TYPE_CHECKING:
    from main import VideoDownloaderApp

_log = get_logger("queue_view")


QUEUE_PAGE_SIZE = 30


class QueueView(ctk.CTkFrame):
    """Paginated batch queue & YouTube playlist downloader view."""

    def __init__(self, master: ctk.CTkBaseClass | tk.Misc, app: VideoDownloaderApp) -> None:
        super().__init__(master, fg_color=COLOR_BG)
        self.app: VideoDownloaderApp = app

        self.is_loading_playlist = False
        self.is_queue_running = False
        self._cancel_event = threading.Event()
        self._visible_limit = QUEUE_PAGE_SIZE
        self._rendered_count = 0
        self._dirty = True
        self._load_more_btn: ctk.CTkButton | None = None

        self._status_widgets: dict[str, ctk.CTkLabel] = {}
        self._check_widgets: dict[str, ctk.CTkCheckBox] = {}
        self._delete_widgets: dict[str, ctk.CTkButton] = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self._build_ui()
        self.sync_quality_options()
        self.update_summary()

    @property
    def is_busy(self) -> bool:
        return self.is_loading_playlist or self.is_queue_running

    @property
    def is_dirty(self) -> bool:
        return self._dirty

    def mark_dirty(self) -> None:
        self._dirty = True

    def cancel_active(self) -> None:
        self._cancel_event.set()

    def load_url(self, url: str, *, auto_start_load: bool = True) -> None:
        self.queue_url_entry.delete(0, "end")
        self.queue_url_entry.insert(0, url)
        if auto_start_load:
            self._on_add_clicked()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self._build_header()
        self._build_add_card()
        self._build_toolbar()

        self.queue_scroll = ctk.CTkScrollableFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
            scrollbar_button_color=COLOR_BORDER,
            scrollbar_button_hover_color=COLOR_ACCENT,
        )
        self.queue_scroll.grid(row=3, column=0, sticky="nsew", pady=(0, 10))
        self.queue_scroll.grid_columnconfigure(0, weight=1)

        self._build_footer()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Queue",
            font=self.app.font(23, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self.queue_summary_label = ctk.CTkLabel(
            header,
            text="0 items queued — add a playlist or multiple URLs for batch processing.",
            font=self.app.font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        )
        self.queue_summary_label.grid(row=1, column=0, sticky="w", pady=(3, 0))

    def _build_add_card(self) -> None:
        icons = self.app.icons
        add_card = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        add_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        add_card.grid_columnconfigure(0, weight=1)

        self.queue_url_entry = ctk.CTkEntry(
            add_card,
            placeholder_text="Enter a playlist or media URL to add to the queue...",
            placeholder_text_color=COLOR_TEXT_MUTED,
            height=40,
            corner_radius=CONTROL_RADIUS,
            border_width=1,
            border_color=COLOR_BORDER,
            fg_color=COLOR_SURFACE,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(13),
        )
        self.queue_url_entry.grid(row=0, column=0, padx=(14, 8), pady=10, sticky="ew")
        self.queue_url_entry.bind("<Return>", lambda _e: self._on_add_clicked())

        self.queue_paste_btn = ctk.CTkButton(
            add_card,
            text=" Paste",
            image=icons.paste,
            compound="left",
            width=86,
            height=40,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=self._on_paste_clicked,
        )
        self.queue_paste_btn.grid(row=0, column=1, padx=(0, 8), pady=10)
        ToolTip(self.queue_paste_btn, "Paste a playlist URL or multiple newline-separated URLs")

        self.queue_load_btn = ctk.CTkButton(
            add_card,
            text=" Add URL",
            image=icons.plus_white,
            compound="left",
            width=108,
            height=40,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(12, "bold"),
            command=self._on_add_clicked,
        )
        self.queue_load_btn.grid(row=0, column=2, padx=(0, 14), pady=10)
        ToolTip(self.queue_load_btn, "Fetch and add URL or playlist entries to the queue")

    def _build_toolbar(self) -> None:
        toolbar = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        toolbar.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        toolbar.grid_columnconfigure(1, weight=1)

        sel_group = ctk.CTkFrame(toolbar, fg_color="transparent")
        sel_group.grid(row=0, column=0, padx=12, pady=8, sticky="w")

        self.queue_select_all_btn = ctk.CTkButton(
            sel_group,
            text="Select All",
            width=84,
            height=30,
            corner_radius=7,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(11, "bold"),
            command=lambda: self.set_all_selected(True),
        )
        self.queue_select_all_btn.pack(side="left", padx=(0, 6))

        self.queue_deselect_all_btn = ctk.CTkButton(
            sel_group,
            text="Deselect All",
            width=94,
            height=30,
            corner_radius=7,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(11, "bold"),
            command=lambda: self.set_all_selected(False),
        )
        self.queue_deselect_all_btn.pack(side="left", padx=(0, 6))

        self.queue_clear_done_btn = ctk.CTkButton(
            sel_group,
            text="Clear Completed",
            width=114,
            height=30,
            corner_radius=7,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(11, "bold"),
            command=self._on_clear_done,
        )
        self.queue_clear_done_btn.pack(side="left", padx=(0, 6))

        self.queue_clear_all_btn = ctk.CTkButton(
            sel_group,
            text="Clear All",
            width=80,
            height=30,
            corner_radius=7,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_ERROR_BG,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_ERROR,
            font=self.app.font(11, "bold"),
            command=self._on_clear_all,
        )
        self.queue_clear_all_btn.pack(side="left")

        batch_opts = ctk.CTkFrame(toolbar, fg_color="transparent")
        batch_opts.grid(row=0, column=1, padx=12, pady=8, sticky="e")

        self.queue_format_menu = ctk.CTkOptionMenu(
            batch_opts,
            values=[FORMAT_MP4, FORMAT_MP3],
            variable=self.app.queue_format_var,
            width=116,
            height=30,
            corner_radius=7,
            fg_color=COLOR_SURFACE,
            button_color=COLOR_SURFACE_ELEVATED,
            button_hover_color=COLOR_ACCENT,
            dropdown_fg_color=COLOR_CARD,
            dropdown_hover_color=COLOR_ACCENT,
            dropdown_text_color=COLOR_TEXT_PRIMARY,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(11, "bold"),
            dropdown_font=self.app.font(12),
            command=lambda _v: self.sync_quality_options(),
        )
        self.queue_format_menu.pack(side="left", padx=(0, 8))

        self.queue_quality_menu = ctk.CTkOptionMenu(
            batch_opts,
            values=DEFAULT_VIDEO_QUALITIES,
            variable=self.app.queue_quality_var,
            width=142,
            height=30,
            corner_radius=7,
            fg_color=COLOR_SURFACE,
            button_color=COLOR_SURFACE_ELEVATED,
            button_hover_color=COLOR_ACCENT,
            dropdown_fg_color=COLOR_CARD,
            dropdown_hover_color=COLOR_ACCENT,
            dropdown_text_color=COLOR_TEXT_PRIMARY,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(11, "bold"),
            dropdown_font=self.app.font(12),
        )
        self.queue_quality_menu.pack(side="left")

    def _build_footer(self) -> None:
        icons = self.app.icons
        q_footer = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        q_footer.grid(row=4, column=0, sticky="ew")
        q_footer.grid_columnconfigure(0, weight=1)

        q_actions = ctk.CTkFrame(q_footer, fg_color="transparent")
        q_actions.grid(row=0, column=0, padx=16, pady=(12, 8), sticky="ew")
        q_actions.grid_columnconfigure(0, weight=1)

        self.queue_start_btn = ctk.CTkButton(
            q_actions,
            text="  Download Selected",
            image=icons.download,
            compound="left",
            height=42,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_CTA,
            hover_color=COLOR_CTA_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(14, "bold"),
            command=self._on_start_clicked,
        )
        self.queue_start_btn.grid(row=0, column=0, sticky="ew")

        self.queue_cancel_btn = ctk.CTkButton(
            q_actions,
            text=" Cancel Queue",
            image=icons.stop,
            compound="left",
            width=142,
            height=42,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_DANGER,
            hover_color=COLOR_DANGER_HOVER,
            text_color="#FFFFFF",
            font=self.app.font(13, "bold"),
            command=self._on_cancel_clicked,
        )

        q_metrics = ctk.CTkFrame(q_footer, fg_color="transparent")
        q_metrics.grid(row=1, column=0, padx=16, pady=(0, 6), sticky="ew")
        q_metrics.grid_columnconfigure(0, weight=1)

        self.queue_status_label = ctk.CTkLabel(
            q_metrics,
            text="Idle — ready to start batch download.",
            font=self.app.font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        )
        self.queue_status_label.grid(row=0, column=0, sticky="w")

        self.queue_overall_label = ctk.CTkLabel(
            q_metrics,
            text="0 / 0",
            font=self.app.font(12, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="e",
        )
        self.queue_overall_label.grid(row=0, column=1, sticky="e")

        self.queue_progress_bar = ctk.CTkProgressBar(
            q_footer,
            height=9,
            corner_radius=5,
            fg_color=COLOR_SURFACE_ELEVATED,
            progress_color=COLOR_ACCENT_BRIGHT,
        )
        self.queue_progress_bar.set(0.0)
        self.queue_progress_bar.grid(row=2, column=0, padx=16, pady=(0, 12), sticky="ew")

    # ------------------------------------------------------------------
    # Queue Operations & Rendering
    # ------------------------------------------------------------------

    def sync_quality_options(self) -> None:
        if self.app.queue_format_var.get() == FORMAT_MP3:
            self.queue_quality_menu.configure(values=AUDIO_BITRATE_OPTIONS)
            if self.app.queue_quality_var.get() not in AUDIO_BITRATE_OPTIONS:
                self.app.queue_quality_var.set(self.app.saved_audio_bitrate)
        else:
            self.queue_quality_menu.configure(values=DEFAULT_VIDEO_QUALITIES)
            if self.app.queue_quality_var.get() not in DEFAULT_VIDEO_QUALITIES:
                self.app.queue_quality_var.set(QUALITY_BEST)

    def _on_paste_clicked(self) -> None:
        try:
            clipboard_text = self.app.clipboard_get().strip()
        except tk.TclError:
            self.queue_status_label.configure(text="Clipboard is empty.", text_color=COLOR_WARNING)
            return

        if not clipboard_text:
            return

        lines = [line.strip() for line in clipboard_text.splitlines() if is_valid_url(line.strip())]
        if len(lines) > 1:
            added = 0
            for link in lines:
                if self.app.add_video_to_queue(
                    url=link, title=link, channel="Pending info", duration_str="--", rerender=False
                ):
                    added += 1
            self.render_list()
            self.queue_status_label.configure(
                text=f"Added {added} URLs from clipboard to queue.",
                text_color=COLOR_SUCCESS,
            )
            return

        pasted = clipboard_text.splitlines()[0].strip()
        self.queue_url_entry.delete(0, "end")
        self.queue_url_entry.insert(0, pasted)
        if is_valid_url(pasted):
            self._on_add_clicked()

    def _on_add_clicked(self) -> None:
        if self.is_busy:
            return
        url = self.queue_url_entry.get().strip()
        if not url:
            messagebox.showwarning("Missing URL", "Enter or paste a playlist or media URL.")
            return
        if not is_valid_url(url):
            messagebox.showerror("Invalid URL", "Enter a valid URL starting with http:// or https://.")
            return
        self.start_playlist_load(url)

    def start_playlist_load(self, url: str) -> None:
        if self.is_loading_playlist:
            return
        self.is_loading_playlist = True
        self.queue_load_btn.configure(state="disabled", text=" Loading...")
        self.queue_status_label.configure(
            text="Retrieving playlist and media entries...",
            text_color=COLOR_INFO,
        )
        cookies = self.app.cookies_browser_var.get()
        worker = threading.Thread(target=self._playlist_worker, args=(url, cookies), daemon=True)
        worker.start()

    def _playlist_worker(self, url: str, cookies_browser: str) -> None:
        try:
            playlist_info = self.app.downloader.fetch_playlist(url, cookies_browser=cookies_browser)
            self.app.schedule_ui(self._on_playlist_loaded, playlist_info)
        except DownloadError as exc:
            self.app.schedule_ui(self._on_playlist_error, str(exc))
        except (OSError, ValueError, RuntimeError) as exc:
            _log.error("Playlist worker error for %s: %s", url, exc, exc_info=True)
            self.app.schedule_ui(self._on_playlist_error, str(exc))

    def _on_playlist_loaded(self, playlist: PlaylistInfo) -> None:
        self.is_loading_playlist = False
        self.queue_load_btn.configure(state="normal", text=" Add URL")
        self.queue_url_entry.delete(0, "end")

        added = 0
        for entry in playlist.entries:
            if self.app.add_video_to_queue(
                url=entry.url,
                title=entry.title,
                channel=entry.channel,
                duration_str=entry.duration_str,
                rerender=False,
            ):
                added += 1

        self.render_list()
        if added == 0:
            msg, color = "All entries from this URL are already in the queue.", COLOR_WARNING
        elif len(playlist.entries) == 1:
            msg, color = f"Added '{playlist.entries[0].title}' to queue.", COLOR_SUCCESS
        else:
            msg, color = f"Loaded {added} entries from '{playlist.title}'.", COLOR_SUCCESS

        self.queue_status_label.configure(text=msg, text_color=color)
        self.app.set_downloader_status(msg, color)

    def _on_playlist_error(self, message: str) -> None:
        self.is_loading_playlist = False
        self.queue_load_btn.configure(state="normal", text=" Add URL")
        self.queue_status_label.configure(text=message, text_color=COLOR_ERROR)
        messagebox.showerror("Load Failed", message)

    def set_all_selected(self, selected: bool) -> None:
        if self.is_queue_running:
            return
        for item in self.app.queue_items:
            item.selected = selected
            if item.check_var is not None:
                item.check_var.set(selected)
        self.update_summary()

    def _on_clear_done(self) -> None:
        if self.is_queue_running:
            return
        self.app.clear_done_queue_items()
        self._visible_limit = QUEUE_PAGE_SIZE
        self.render_list()

    def _on_clear_all(self) -> None:
        if self.is_queue_running or not self.app.queue_items:
            return
        if messagebox.askyesno("Clear Queue", "Remove all items from the download queue?"):
            self.app.clear_queue_items()
            self._visible_limit = QUEUE_PAGE_SIZE
            self.render_list()
            self.queue_progress_bar.set(0.0)
            self.queue_overall_label.configure(text="0 / 0")
            self.queue_status_label.configure(text="Queue cleared.", text_color=COLOR_TEXT_SECONDARY)

    def _delete_item(self, item_id: str) -> None:
        if self.is_queue_running:
            return
        if self.app.remove_queue_item(item_id):
            self.render_list()

    def _on_item_checked(self, item_id: str) -> None:
        item = self.app.get_queue_item(item_id)
        if item is not None and item.check_var is not None:
            item.selected = bool(item.check_var.get())
        self.update_summary()

    def load_more(self) -> None:
        """Incrementally append the next page of queue cards without destroying existing rows."""
        items = self.app.queue_items
        if self._rendered_count == 0 or self._rendered_count >= len(items):
            self._visible_limit += QUEUE_PAGE_SIZE
            self.render_list()
            return

        if self._load_more_btn is not None:
            try:
                self._load_more_btn.destroy()
            except tk.TclError:
                pass
            self._load_more_btn = None

        start_idx = self._rendered_count
        self._visible_limit += QUEUE_PAGE_SIZE
        end_idx = min(len(items), self._visible_limit)
        row_state = "disabled" if self.is_queue_running else "normal"

        for idx in range(start_idx, end_idx):
            self._render_queue_card(idx, items[idx], row_state)

        self._rendered_count = end_idx
        self._update_load_more_button(len(items))

    def _update_load_more_button(self, total_items: int) -> None:
        remaining = total_items - self._rendered_count
        if remaining > 0:
            self._load_more_btn = ctk.CTkButton(
                self.queue_scroll,
                text=f"Show {min(QUEUE_PAGE_SIZE, remaining)} More  ({remaining} remaining)",
                height=36,
                corner_radius=CONTROL_RADIUS,
                fg_color=COLOR_BTN_SECONDARY,
                hover_color=COLOR_BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=COLOR_BORDER,
                text_color=COLOR_TEXT_PRIMARY,
                font=self.app.font(12, "bold"),
                command=self.load_more,
            )
            self._load_more_btn.grid(row=self._rendered_count, column=0, padx=8, pady=(2, 8), sticky="ew")

    def _render_queue_card(self, idx: int, item: QueueItem, row_state: str) -> None:
        if item.check_var is None:
            item.check_var = tk.BooleanVar(value=item.selected)
        else:
            item.check_var.set(item.selected)

        card = ctk.CTkFrame(
            self.queue_scroll,
            corner_radius=10,
            fg_color=COLOR_SURFACE,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        card.grid(row=idx, column=0, padx=8, pady=(0, 8), sticky="ew")
        card.grid_columnconfigure(1, weight=1)

        chk = ctk.CTkCheckBox(
            card,
            text="",
            variable=item.check_var,
            width=22,
            checkbox_width=18,
            checkbox_height=18,
            corner_radius=5,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            border_color=COLOR_BORDER,
            state=row_state,
            command=lambda iid=item.item_id: self._on_item_checked(iid),
        )
        chk.grid(row=0, column=0, rowspan=2, padx=(12, 6), pady=12)
        self._check_widgets[item.item_id] = chk

        ctk.CTkLabel(
            card,
            text=f"{idx + 1}.  {item.title}",
            font=self.app.font(13, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=460,
        ).grid(row=0, column=1, padx=(2, 10), pady=(10, 1), sticky="ew")

        ctk.CTkLabel(
            card,
            text=f"{item.channel}  •  {item.duration_str}",
            font=self.app.font(11),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).grid(row=1, column=1, padx=(2, 10), pady=(1, 10), sticky="w")

        bg_col, txt_col = self._status_badge_style(item.status)
        status_lbl = ctk.CTkLabel(
            card,
            text=item.status_detail or item.status,
            corner_radius=6,
            fg_color=bg_col,
            text_color=txt_col,
            font=self.app.font(11, "bold"),
            padx=10,
            pady=3,
        )
        status_lbl.grid(row=0, column=2, rowspan=2, padx=(0, 8), pady=10, sticky="e")
        self._status_widgets[item.item_id] = status_lbl

        del_btn = ctk.CTkButton(
            card,
            text="",
            image=self.app.icons.trash,
            width=32,
            height=32,
            corner_radius=7,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_ERROR_BG,
            border_width=1,
            border_color=COLOR_BORDER,
            state=row_state,
            command=lambda iid=item.item_id: self._delete_item(iid),
        )
        del_btn.grid(row=0, column=3, rowspan=2, padx=(0, 12), pady=10, sticky="e")
        ToolTip(del_btn, "Remove from queue")
        self._delete_widgets[item.item_id] = del_btn

    def update_summary(self) -> None:
        items = self.app.queue_items
        total = len(items)
        selected = sum(1 for i in items if i.selected)
        pending_selected = sum(1 for i in items if i.selected and i.status != "Done")
        done = sum(1 for i in items if i.status == "Done")
        self.app.update_queue_nav_badge()

        save_name = Path(self.app.save_dir_var.get() or "").name or self.app.save_dir_var.get()
        if total == 0:
            self.queue_summary_label.configure(text=f"0 items queued  •  Destination: {save_name}")
            self.queue_start_btn.configure(text="  Download Selected")
        else:
            self.queue_summary_label.configure(
                text=f"{selected} of {total} {'item' if total == 1 else 'items'} selected  •  {done} completed  •  Destination: {save_name}"
            )
            if not self.is_queue_running:
                self.queue_start_btn.configure(text=f"  Download Selected ({pending_selected})")

    def _status_badge_style(self, status: str) -> tuple[tuple[str, str], tuple[str, str]]:
        if status == "Done":
            return COLOR_SUCCESS_BG, COLOR_SUCCESS
        if status == "Downloading":
            return COLOR_INFO_BG, COLOR_INFO
        if status == "Failed":
            return COLOR_ERROR_BG, COLOR_ERROR
        if status == "Cancelled":
            return COLOR_WARNING_BG, COLOR_WARNING
        return COLOR_SURFACE_ELEVATED, COLOR_TEXT_SECONDARY

    def render_list(self) -> None:
        self._dirty = False
        for child in self.queue_scroll.winfo_children():
            child.destroy()
        self._status_widgets.clear()
        self._check_widgets.clear()
        self._delete_widgets.clear()
        self._load_more_btn = None
        self._rendered_count = 0

        self.update_summary()
        items = self.app.queue_items

        if not items:
            empty = ctk.CTkFrame(self.queue_scroll, fg_color="transparent")
            empty.grid(row=0, column=0, pady=68, sticky="nsew")
            ctk.CTkLabel(
                empty,
                text="Queue is empty",
                font=self.app.font(17, "bold"),
                text_color=COLOR_TEXT_PRIMARY,
            ).pack()
            ctk.CTkLabel(
                empty,
                text="Add a playlist URL above or click Queue from the Downloader view.",
                font=self.app.font(12),
                text_color=COLOR_TEXT_SECONDARY,
            ).pack(pady=(6, 0))
            return

        row_state = "disabled" if self.is_queue_running else "normal"
        visible = items[: self._visible_limit]
        for idx, item in enumerate(visible):
            self._render_queue_card(idx, item, row_state)

        self._rendered_count = len(visible)
        self._update_load_more_button(len(items))

    def _update_item_badge(self, item_id: str, status: str, detail: str = "") -> None:
        item = self.app.get_queue_item(item_id)
        if item is not None:
            item.status = status
            item.status_detail = detail
        lbl = self._status_widgets.get(item_id)
        if lbl is not None:
            try:
                if lbl.winfo_exists():
                    bg_col, txt_col = self._status_badge_style(status)
                    lbl.configure(text=detail or status, fg_color=bg_col, text_color=txt_col)
            except tk.TclError:
                pass

    def _set_controls_running(self, running: bool) -> None:
        state = "disabled" if running else "normal"
        self.queue_url_entry.configure(state=state)
        self.queue_paste_btn.configure(state=state)
        self.queue_load_btn.configure(state=state)
        self.queue_select_all_btn.configure(state=state)
        self.queue_deselect_all_btn.configure(state=state)
        self.queue_clear_done_btn.configure(state=state)
        self.queue_clear_all_btn.configure(state=state)
        self.queue_format_menu.configure(state=state)
        self.queue_quality_menu.configure(state=state)
        self.queue_start_btn.configure(
            state=state,
            text="  Processing Queue..." if running else "  Download Selected",
        )
        for chk in self._check_widgets.values():
            try:
                chk.configure(state=state)
            except tk.TclError:
                pass
        for btn in self._delete_widgets.values():
            try:
                btn.configure(state=state)
            except tk.TclError:
                pass
        if running:
            self.queue_cancel_btn.configure(state="normal", text=" Cancel Queue")
            self.queue_cancel_btn.grid(row=0, column=1, padx=(10, 0))
        else:
            self.queue_cancel_btn.grid_forget()
            self.update_summary()

    def _on_start_clicked(self) -> None:
        if self.is_busy:
            return
        if self.app.is_single_busy():
            messagebox.showinfo(
                "Operation in Progress",
                "Wait for the active single download to finish before starting the queue.",
            )
            return

        selected_items = [
            (item.item_id, item.url, item.title, item.channel, item.duration_str)
            for item in self.app.queue_items
            if item.selected and item.status != "Done"
        ]
        if not selected_items:
            messagebox.showwarning(
                "No Items Selected",
                "Select at least one pending item in the queue to download.",
            )
            return

        output_dir = self.app.save_dir_var.get().strip()
        dest_path = Path(output_dir) if output_dir else Path()
        if not output_dir or not dest_path.is_dir() or not is_writable_directory(dest_path):
            messagebox.showerror(
                "Invalid Destination Folder",
                "Select a valid, writable destination folder in the Downloader view first.",
            )
            return

        fmt = self.app.queue_format_var.get()
        qual = self.app.queue_quality_var.get()
        if fmt == FORMAT_MP3 and not is_ffmpeg_available():
            messagebox.showerror(
                "FFmpeg Required",
                "FFmpeg is required for MP3 audio extraction.\n"
                "Install via: winget install Gyan.FFmpeg",
            )
            return

        cookies = self.app.cookies_browser_var.get()
        self._cancel_event.clear()
        self.is_queue_running = True
        self._set_controls_running(True)
        self.queue_progress_bar.configure(progress_color=COLOR_ACCENT_BRIGHT)
        self.queue_progress_bar.set(0.0)
        self.queue_overall_label.configure(text=f"0 / {len(selected_items)}")
        self.queue_status_label.configure(
            text=f"Starting batch download of {len(selected_items)} items...",
            text_color=COLOR_INFO,
        )

        worker = threading.Thread(
            target=self._queue_worker,
            args=(selected_items, fmt, qual, cookies, output_dir),
            daemon=True,
        )
        worker.start()

    def _on_cancel_clicked(self) -> None:
        if not self.is_queue_running:
            return
        self._cancel_event.set()
        self.queue_cancel_btn.configure(state="disabled", text=" Stopping...")
        self.queue_status_label.configure(
            text="Stopping queue and cleaning up...",
            text_color=COLOR_WARNING,
        )

    def _queue_worker(
        self,
        items: list[tuple[str, str, str, str, str]],
        format_type: str,
        quality_choice: str,
        cookies_browser: str,
        output_dir: str,
    ) -> None:
        total = len(items)
        completed = 0
        failed = 0
        cancelled = False

        audio_bitrate = quality_choice if format_type == FORMAT_MP3 else self.app.saved_audio_bitrate
        max_height = None if format_type == FORMAT_MP3 else parse_height_from_quality(quality_choice)

        for idx, (item_id, url, title, channel, duration_str) in enumerate(items, start=1):
            if self._cancel_event.is_set():
                cancelled = True
                self.app.schedule_ui(self._update_item_badge, item_id, "Cancelled", "Cancelled")
                continue

            self.app.schedule_ui(self._update_item_badge, item_id, "Downloading", "Starting...")
            self.app.schedule_ui(
                self._update_progress,
                idx - 1,
                total,
                0.0,
                f"[{idx}/{total}] Downloading: {title}",
            )

            last_emit = 0.0

            def on_item_progress(
                progress: ProgressInfo,
                _iid: str = item_id,
                _idx: int = idx,
                _title: str = title,
            ) -> None:
                nonlocal last_emit
                now = time.monotonic()
                if progress.status == "downloading" and (now - last_emit) < 0.12:
                    return
                last_emit = now
                badge = progress.percent_str if progress.status == "downloading" else "Processing..."
                self.app.schedule_ui(self._update_item_badge, _iid, "Downloading", badge)
                self.app.schedule_ui(
                    self._update_progress,
                    _idx - 1,
                    total,
                    progress.percent,
                    f"[{_idx}/{total}] {_title}  ({progress.percent_str} • {progress.speed_str})",
                )

            try:
                resolved_title = title
                resolved_channel = channel
                resolved_dur = duration_str
                if title == url or channel == "Pending info":
                    try:
                        meta = self.app.downloader.fetch_info(url, cookies_browser=cookies_browser)
                        resolved_title = meta.title
                        resolved_channel = meta.channel
                        resolved_dur = meta.duration_str
                    except (DownloadError, OSError, ValueError) as exc:
                        _log.debug("Optional metadata fetch skipped for %s: %s", url, exc)

                saved_path = self.app.downloader.download(
                    url=url,
                    format_type=format_type,
                    quality=quality_choice,
                    max_height=max_height,
                    audio_bitrate=audio_bitrate,
                    cookies_browser=cookies_browser,
                    output_dir=output_dir,
                    cancel_event=self._cancel_event,
                    on_progress=on_item_progress,
                )

                self.app.history_manager.add_entry(
                    title=resolved_title,
                    channel=resolved_channel,
                    url=url,
                    duration=resolved_dur,
                    format_type=format_type,
                    quality=audio_bitrate if format_type == FORMAT_MP3 else quality_choice,
                    file_path=saved_path,
                    save_dir=output_dir,
                )
                completed += 1
                self.app.schedule_ui(self._update_item_badge, item_id, "Done", "Completed")
                self.app.schedule_ui(
                    self._update_progress,
                    idx,
                    total,
                    0.0,
                    f"Completed {completed} / {total}",
                )
            except DownloadCancelledError:
                cancelled = True
                self.app.schedule_ui(self._update_item_badge, item_id, "Cancelled", "Cancelled")
            except (DownloadError, OSError, ValueError, RuntimeError) as exc:
                failed += 1
                _log.warning("Queue item failed (%s): %s", url, exc)
                err_short = (str(exc).splitlines() or ["Download error"])[0][:28]
                self.app.schedule_ui(self._update_item_badge, item_id, "Failed", f"Failed: {err_short}")

        self.app.schedule_ui(self._on_finished, total, completed, failed, cancelled)

    def _update_progress(
        self,
        done_count: int,
        total: int,
        item_ratio: float,
        status_text: str,
    ) -> None:
        overall_ratio = min(1.0, max(0.0, (done_count + item_ratio) / max(1, total)))
        self.queue_progress_bar.set(overall_ratio)
        self.queue_overall_label.configure(text=f"{done_count} / {total}")
        self.queue_status_label.configure(text=status_text, text_color=COLOR_TEXT_SECONDARY)

    def _on_finished(self, total: int, completed: int, failed: int, cancelled: bool) -> None:
        self.is_queue_running = False
        self._set_controls_running(False)
        if cancelled:
            self.queue_status_label.configure(
                text=f"Queue cancelled — {completed} completed, {failed} failed.",
                text_color=COLOR_WARNING,
            )
        elif failed > 0:
            self.queue_progress_bar.set(1.0)
            self.queue_overall_label.configure(text=f"{completed} / {total}")
            self.queue_status_label.configure(
                text=f"Batch finished — {completed} completed, {failed} failed.",
                text_color=COLOR_WARNING,
            )
            messagebox.showwarning(
                "Batch Download Complete",
                f"Batch processing completed with errors:\n• Completed: {completed}\n• Failed: {failed}",
            )
        else:
            self.queue_progress_bar.configure(progress_color=COLOR_SUCCESS)
            self.queue_progress_bar.set(1.0)
            self.queue_overall_label.configure(text=f"{completed} / {total}")
            self.queue_status_label.configure(
                text=f"Batch download complete — {completed} {'item' if completed == 1 else 'items'} saved.",
                text_color=COLOR_SUCCESS,
            )
        self.app.notify_history_updated()
