"""Download History view with debounced search, format filtering, and pagination."""

from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import messagebox
from typing import TYPE_CHECKING, Any

import customtkinter as ctk

from downloader import FORMAT_MP4, format_filesize
from theme import (
    CARD_RADIUS,
    COLOR_ACCENT,
    COLOR_ACCENT_BRIGHT,
    COLOR_ACCENT_SOFT,
    COLOR_BG,
    COLOR_BORDER,
    COLOR_BTN_SECONDARY,
    COLOR_BTN_SECONDARY_HOVER,
    COLOR_CARD,
    COLOR_CTA,
    COLOR_CTA_HOVER,
    COLOR_ERROR,
    COLOR_ERROR_BG,
    COLOR_SEG_SELECTED,
    COLOR_SEG_SELECTED_HOVER,
    COLOR_SURFACE,
    COLOR_SURFACE_ELEVATED,
    COLOR_TEAL_SOFT,
    COLOR_TEAL_TEXT,
    COLOR_TEXT_MUTED,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    COLOR_WARNING,
    COLOR_WARNING_BG,
    CONTROL_RADIUS,
    ToolTip,
)

if TYPE_CHECKING:
    from main import VideoDownloaderApp


HISTORY_PAGE_SIZE = 20
SEARCH_DEBOUNCE_MS = 180


class HistoryView(ctk.CTkFrame):
    """Searchable, filterable, and paginated download history page."""

    def __init__(self, master: ctk.CTkBaseClass | tk.Misc, app: VideoDownloaderApp) -> None:
        super().__init__(master, fg_color=COLOR_BG)
        self.app: VideoDownloaderApp = app

        self._visible_limit = HISTORY_PAGE_SIZE
        self._rendered_count = 0
        self._filtered_entries: list[dict[str, Any]] = []
        self._load_more_btn: ctk.CTkButton | None = None
        self._search_after_id: str | None = None
        self._copy_after_id: str | None = None
        self._saved_count_text: str = "0 entries"
        self._last_render_key: tuple[Any, ...] | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self._build_ui()

    def cancel_pending_timers(self) -> None:
        for attr in ("_search_after_id", "_copy_after_id"):
            after_id = getattr(self, attr, None)
            if after_id is not None:
                try:
                    self.after_cancel(after_id)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _build_ui(self) -> None:
        icons = self.app.icons

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.grid_columnconfigure(0, weight=1)

        left_hdr = ctk.CTkFrame(header, fg_color="transparent")
        left_hdr.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            left_hdr,
            text="History",
            font=self.app.font(23, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")

        self.history_count_label = ctk.CTkLabel(
            left_hdr,
            text="0 entries",
            font=self.app.font(12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        )
        self.history_count_label.pack(anchor="w", pady=(3, 0))

        self.clear_history_btn = ctk.CTkButton(
            header,
            text=" Clear History",
            image=icons.trash,
            compound="left",
            width=136,
            height=38,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_ERROR_BG,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_ERROR,
            font=self.app.font(12, "bold"),
            command=self._on_clear_history,
        )
        self.clear_history_btn.grid(row=0, column=1, sticky="e")

        filter_bar = ctk.CTkFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        filter_bar.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        filter_bar.grid_columnconfigure(0, weight=1)

        self.history_search_entry = ctk.CTkEntry(
            filter_bar,
            textvariable=self.app.history_search_var,
            placeholder_text="Search by title or channel...",
            placeholder_text_color=COLOR_TEXT_MUTED,
            height=36,
            corner_radius=CONTROL_RADIUS,
            border_width=1,
            border_color=COLOR_BORDER,
            fg_color=COLOR_SURFACE,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12),
        )
        self.history_search_entry.grid(row=0, column=0, padx=(12, 10), pady=10, sticky="ew")
        self.history_search_entry.bind("<KeyRelease>", self._on_search_key)

        self.history_filter_seg = ctk.CTkSegmentedButton(
            filter_bar,
            values=["All", "MP4", "MP3"],
            variable=self.app.history_filter_var,
            height=36,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_SURFACE,
            selected_color=COLOR_SEG_SELECTED,
            selected_hover_color=COLOR_SEG_SELECTED_HOVER,
            unselected_color=COLOR_SURFACE,
            unselected_hover_color=COLOR_SURFACE_ELEVATED,
            text_color=COLOR_TEXT_PRIMARY,
            font=self.app.font(12, "bold"),
            command=lambda _val: self.apply_filter(),
        )
        self.history_filter_seg.grid(row=0, column=1, padx=(0, 12), pady=10)

        self.history_scroll = ctk.CTkScrollableFrame(
            self,
            corner_radius=CARD_RADIUS,
            fg_color=COLOR_CARD,
            border_width=1,
            border_color=COLOR_BORDER,
            scrollbar_button_color=COLOR_BORDER,
            scrollbar_button_hover_color=COLOR_ACCENT,
        )
        self.history_scroll.grid(row=2, column=0, sticky="nsew")
        self.history_scroll.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------------
    # Filtering, Pagination & Actions
    # ------------------------------------------------------------------

    def _on_search_key(self, _event: tk.Event[Any]) -> None:
        self.cancel_pending_timers()
        self._search_after_id = self.after(SEARCH_DEBOUNCE_MS, self.apply_filter)

    def apply_filter(self) -> None:
        self._search_after_id = None
        self._visible_limit = HISTORY_PAGE_SIZE
        self.refresh()

    @staticmethod
    def filter_entries(
        entries: list[dict[str, Any]],
        *,
        query: str = "",
        fmt_filter: str = "All",
    ) -> list[dict[str, Any]]:
        """Filter history entries by search keyword and MP4/MP3 format."""
        cleaned_query = query.strip().lower() if isinstance(query, str) else ""
        filtered: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            fmt = str(entry.get("format_type") or FORMAT_MP4)
            if fmt_filter == "MP4" and "MP4" not in fmt.upper():
                continue
            if fmt_filter == "MP3" and "MP3" not in fmt.upper():
                continue
            if cleaned_query:
                haystack = f"{entry.get('title', '')} {entry.get('channel', '')}".lower()
                if cleaned_query not in haystack:
                    continue
            filtered.append(entry)
        return filtered

    def load_more(self) -> None:
        """Incrementally append the next page of history cards without rebuilding existing ones."""
        if self._rendered_count == 0 or self._rendered_count >= len(self._filtered_entries):
            self._visible_limit += HISTORY_PAGE_SIZE
            self.refresh()
            return

        if self._load_more_btn is not None:
            try:
                self._load_more_btn.destroy()
            except tk.TclError:
                pass
            self._load_more_btn = None

        start_idx = self._rendered_count
        self._visible_limit += HISTORY_PAGE_SIZE
        end_idx = min(len(self._filtered_entries), self._visible_limit)
        for idx in range(start_idx, end_idx):
            self._render_item(idx, self._filtered_entries[idx])

        self._rendered_count = end_idx
        self._last_render_key = (
            self.app.history_manager.get_version_token(),
            self.app.history_search_var.get().strip().lower(),
            self.app.history_filter_var.get(),
            self._visible_limit,
        )
        self._update_load_more_button(len(self._filtered_entries))

    def _update_load_more_button(self, matched_count: int) -> None:
        remaining = matched_count - self._rendered_count
        if remaining > 0:
            self._load_more_btn = ctk.CTkButton(
                self.history_scroll,
                text=f"Load {min(HISTORY_PAGE_SIZE, remaining)} More  ({remaining} remaining)",
                height=38,
                corner_radius=CONTROL_RADIUS,
                fg_color=COLOR_BTN_SECONDARY,
                hover_color=COLOR_BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=COLOR_BORDER,
                text_color=COLOR_TEXT_PRIMARY,
                font=self.app.font(12, "bold"),
                command=self.load_more,
            )
            self._load_more_btn.grid(row=self._rendered_count, column=0, padx=10, pady=(2, 10), sticky="ew")

    def refresh(self, *, reset_limit: bool = False, force: bool = False) -> None:
        if reset_limit:
            self._visible_limit = HISTORY_PAGE_SIZE

        query = self.app.history_search_var.get()
        fmt_filter = self.app.history_filter_var.get()
        version_token = self.app.history_manager.get_version_token()
        render_key = (version_token, query.strip().lower(), fmt_filter, self._visible_limit)
        if not force and self._last_render_key == render_key:
            return
        self._last_render_key = render_key

        for child in self.history_scroll.winfo_children():
            child.destroy()
        self._load_more_btn = None
        self._rendered_count = 0

        all_entries = self.app.history_manager.load_history()
        total_count = len(all_entries)

        filtered = self.filter_entries(
            all_entries,
            query=query,
            fmt_filter=fmt_filter,
        )
        self._filtered_entries = filtered
        matched_count = len(filtered)
        visible = filtered[: self._visible_limit]

        if total_count == matched_count:
            self._saved_count_text = f"{total_count} {'entry' if total_count == 1 else 'entries'}"
        else:
            self._saved_count_text = f"Showing {matched_count} of {total_count} entries"
        self.history_count_label.configure(text=self._saved_count_text)

        if not visible:
            empty_frame = ctk.CTkFrame(self.history_scroll, fg_color="transparent")
            empty_frame.grid(row=0, column=0, pady=88, sticky="nsew")
            ctk.CTkLabel(
                empty_frame,
                text="No matching entries" if total_count > 0 else "No download history",
                font=self.app.font(18, "bold"),
                text_color=COLOR_TEXT_PRIMARY,
            ).pack()
            ctk.CTkLabel(
                empty_frame,
                text=(
                    "Clear the search query or adjust the format filter."
                    if total_count > 0
                    else "Completed downloads will appear here automatically."
                ),
                font=self.app.font(13),
                text_color=COLOR_TEXT_SECONDARY,
            ).pack(pady=(6, 0))
            return

        for idx, entry in enumerate(visible):
            self._render_item(idx, entry)

        self._rendered_count = len(visible)
        self._update_load_more_button(matched_count)

    def _render_item(self, row: int, entry: dict[str, Any]) -> None:
        icons = self.app.icons

        card = ctk.CTkFrame(
            self.history_scroll,
            corner_radius=12,
            fg_color=COLOR_SURFACE,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        card.grid(row=row, column=0, padx=10, pady=(0, 10), sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        title = str(entry.get("title") or "Untitled")
        channel = str(entry.get("channel") or "Unknown Channel")
        url = str(entry.get("url") or "")
        format_type = str(entry.get("format_type") or FORMAT_MP4)
        quality = str(entry.get("quality") or "")
        duration = str(entry.get("duration") or "--")
        downloaded_at = str(entry.get("downloaded_at") or "")
        file_path = str(entry.get("file_path") or "")
        save_dir = str(entry.get("save_dir") or "")
        entry_id = str(entry.get("id") or "")
        raw_size = entry.get("file_size")

        file_exists = False
        if file_path:
            try:
                file_exists = Path(file_path).is_file()
            except (OSError, ValueError):
                file_exists = False
        if file_exists and (
            isinstance(raw_size, bool) or not isinstance(raw_size, int) or raw_size <= 0
        ):
            try:
                raw_size = Path(file_path).stat().st_size
            except (OSError, ValueError):
                raw_size = None

        ctk.CTkLabel(
            card,
            text=title,
            font=self.app.font(14, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=420,
        ).grid(row=0, column=0, padx=(16, 12), pady=(13, 4), sticky="ew")

        meta_row = ctk.CTkFrame(card, fg_color="transparent")
        meta_row.grid(row=1, column=0, padx=(16, 12), pady=(0, 13), sticky="w")

        is_mp3 = "MP3" in format_type.upper()
        ctk.CTkLabel(
            meta_row,
            text=f"{format_type} • {quality}",
            corner_radius=6,
            fg_color=COLOR_TEAL_SOFT if is_mp3 else COLOR_ACCENT_SOFT,
            text_color=COLOR_TEAL_TEXT if is_mp3 else COLOR_ACCENT_BRIGHT,
            font=self.app.font(11, "bold"),
            padx=8,
            pady=2,
        ).pack(side="left", padx=(0, 8))

        if file_exists and not isinstance(raw_size, bool) and isinstance(raw_size, int) and raw_size > 0:
            ctk.CTkLabel(
                meta_row,
                text=format_filesize(raw_size),
                corner_radius=6,
                fg_color=COLOR_SURFACE_ELEVATED,
                text_color=COLOR_TEXT_SECONDARY,
                font=self.app.font(11, "bold"),
                padx=8,
                pady=2,
            ).pack(side="left", padx=(0, 8))
        elif not file_exists:
            ctk.CTkLabel(
                meta_row,
                text="Unavailable",
                corner_radius=6,
                fg_color=COLOR_WARNING_BG,
                text_color=COLOR_WARNING,
                font=self.app.font(11, "bold"),
                padx=8,
                pady=2,
            ).pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            meta_row,
            text=f"{channel}  •  {duration}  •  {downloaded_at}",
            font=self.app.font(11),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
        ).pack(side="left")

        col = 1
        play_btn = ctk.CTkButton(
            card,
            text=" Open",
            image=icons.play,
            compound="left",
            width=76,
            height=34,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_CTA if file_exists else COLOR_BTN_SECONDARY,
            hover_color=COLOR_CTA_HOVER if file_exists else COLOR_BTN_SECONDARY_HOVER,
            text_color="#FFFFFF" if file_exists else COLOR_TEXT_MUTED,
            font=self.app.font(12, "bold"),
            state="normal" if file_exists else "disabled",
            command=lambda fp=file_path: self.app.play_file(fp),
        )
        play_btn.grid(row=0, column=col, rowspan=2, padx=(0, 6), pady=13)
        if file_exists:
            ToolTip(play_btn, "Open downloaded file")
        col += 1

        folder_btn = ctk.CTkButton(
            card,
            text="",
            image=icons.folder,
            width=34,
            height=34,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_BTN_SECONDARY_HOVER,
            border_width=1,
            border_color=COLOR_BORDER,
            command=lambda fp=file_path, sd=save_dir: self.app.open_location(fp, sd),
        )
        folder_btn.grid(row=0, column=col, rowspan=2, padx=(0, 6), pady=13)
        ToolTip(folder_btn, "Reveal in File Explorer")
        col += 1

        if url:
            reload_btn = ctk.CTkButton(
                card,
                text="",
                image=icons.reload,
                width=34,
                height=34,
                corner_radius=CONTROL_RADIUS,
                fg_color=COLOR_BTN_SECONDARY,
                hover_color=COLOR_BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=COLOR_BORDER,
                command=lambda u=url: self.app.open_url_in_downloader(u),
            )
            reload_btn.grid(row=0, column=col, rowspan=2, padx=(0, 6), pady=13)
            ToolTip(reload_btn, "Load in Downloader")
            col += 1

            copy_btn = ctk.CTkButton(
                card,
                text="",
                image=icons.copy,
                width=34,
                height=34,
                corner_radius=CONTROL_RADIUS,
                fg_color=COLOR_BTN_SECONDARY,
                hover_color=COLOR_BTN_SECONDARY_HOVER,
                border_width=1,
                border_color=COLOR_BORDER,
                command=lambda u=url: self._copy_url(u),
            )
            copy_btn.grid(row=0, column=col, rowspan=2, padx=(0, 6), pady=13)
            ToolTip(copy_btn, "Copy source URL")
            col += 1

        del_btn = ctk.CTkButton(
            card,
            text="",
            image=icons.trash,
            width=34,
            height=34,
            corner_radius=CONTROL_RADIUS,
            fg_color=COLOR_BTN_SECONDARY,
            hover_color=COLOR_ERROR_BG,
            border_width=1,
            border_color=COLOR_BORDER,
            command=lambda eid=entry_id: self._delete_item(eid),
        )
        del_btn.grid(row=0, column=col, rowspan=2, padx=(0, 14), pady=13)
        ToolTip(del_btn, "Remove entry")

    def _restore_count_label(self) -> None:
        self._copy_after_id = None
        try:
            if self.history_count_label.winfo_exists():
                self.history_count_label.configure(text=self._saved_count_text)
        except tk.TclError:
            pass

    def _copy_url(self, url: str) -> None:
        try:
            self.app.clipboard_clear()
            self.app.clipboard_append(url)
            self.app.update_idletasks()
            self.history_count_label.configure(text="URL copied to clipboard.")
            if self._copy_after_id is not None:
                try:
                    self.after_cancel(self._copy_after_id)
                except tk.TclError:
                    pass
            self._copy_after_id = self.after(1600, self._restore_count_label)
        except tk.TclError:
            pass

    def _delete_item(self, entry_id: str) -> None:
        if entry_id:
            self.app.history_manager.delete_entry(entry_id)
            self.refresh(force=True)

    def _on_clear_history(self) -> None:
        entries = self.app.history_manager.load_history()
        if not entries:
            return
        if messagebox.askyesno(
            "Clear History",
            "Remove all entries from download history?\n\nDownloaded files on disk will not be deleted.",
        ):
            self.app.history_manager.clear_history()
            self.refresh(reset_limit=True, force=True)
