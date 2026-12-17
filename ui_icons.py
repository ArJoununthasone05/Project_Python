"""Antialiased vector-style icons, cached rendering, and rounded thumbnail helpers using Pillow."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw, UnidentifiedImageError

from logger import get_logger

_log = get_logger("icons")


def _validate_positive_size(size: tuple[int, int]) -> tuple[int, int]:
    if not isinstance(size, tuple) or len(size) != 2:
        raise TypeError("size must be a 2-tuple of positive integers")
    width, height = size
    if (
        isinstance(width, bool)
        or isinstance(height, bool)
        or not isinstance(width, int)
        or not isinstance(height, int)
        or width <= 0
        or height <= 0
    ):
        raise ValueError("size dimensions must be positive integers")
    return width, height


@lru_cache(maxsize=32)
def _rounded_corner_mask_cached(width: int, height: int, clamped_radius: int) -> Image.Image:
    """Build and cache a 4x supersampled antialiased rounded-corner alpha mask."""
    scale = 4
    mask_large = Image.new("L", (width * scale, height * scale), 0)
    draw = ImageDraw.Draw(mask_large)
    draw.rounded_rectangle(
        (0, 0, width * scale - 1, height * scale - 1),
        radius=clamped_radius * scale,
        fill=255,
    )
    try:
        return mask_large.resize((width, height), Image.Resampling.LANCZOS)
    finally:
        mask_large.close()


def apply_rounded_corners(image: Image.Image, radius: int = 12) -> Image.Image:
    """Return an RGBA copy of image with smooth antialiased rounded corners."""
    if not isinstance(image, Image.Image):
        raise TypeError("image must be a PIL.Image.Image")
    if isinstance(radius, bool) or not isinstance(radius, int) or radius < 0:
        raise ValueError("radius must be a non-negative integer")

    rgba = image.convert("RGBA")
    width, height = rgba.size
    if width <= 0 or height <= 0:
        rgba.close()
        raise ValueError("image dimensions must be positive")

    clamped_radius = min(radius, min(width, height) // 2)
    mask = _rounded_corner_mask_cached(width, height, clamped_radius)
    rgba.putalpha(mask)
    return rgba


@lru_cache(maxsize=8)
def _create_placeholder_cached(
    width: int,
    height: int,
    dark: bool,
    radius: int,
) -> Image.Image:
    scale = 2
    sw, sh = width * scale, height * scale

    bg_top = (19, 32, 54) if dark else (229, 240, 250)
    bg_bottom = (11, 20, 36) if dark else (210, 227, 244)
    circle_fill = (25, 42, 70) if dark else (255, 255, 255)
    circle_border = (46, 78, 120) if dark else (176, 204, 232)
    play_fill = (14, 165, 233) if dark else (2, 132, 199)

    denom = max(1, sh - 1)
    r0, g0, b0 = bg_top
    dr, dg, db = bg_bottom[0] - r0, bg_bottom[1] - g0, bg_bottom[2] - b0
    raw_grad = bytearray(sh * 3)
    for y in range(sh):
        t = y / denom
        off = y * 3
        raw_grad[off] = int(r0 + dr * t)
        raw_grad[off + 1] = int(g0 + dg * t)
        raw_grad[off + 2] = int(b0 + db * t)

    grad_col = Image.frombytes("RGB", (1, sh), bytes(raw_grad))
    img = grad_col.resize((sw, sh), Image.Resampling.NEAREST)
    grad_col.close()

    draw = ImageDraw.Draw(img)
    cx, cy = sw // 2, sh // 2
    rad = 26 * scale
    draw.ellipse(
        (cx - rad, cy - rad, cx + rad, cy + rad),
        fill=circle_fill,
        outline=circle_border,
        width=2 * scale,
    )

    tri = [
        (cx - 7 * scale, cy - 10 * scale),
        (cx - 7 * scale, cy + 10 * scale),
        (cx + 12 * scale, cy),
    ]
    draw.polygon(tri, fill=play_fill)

    resized = img.resize((width, height), Image.Resampling.LANCZOS)
    img.close()
    try:
        return apply_rounded_corners(resized, radius=radius)
    finally:
        resized.close()


def create_placeholder_thumbnail(
    size: tuple[int, int] = (240, 135),
    dark: bool = True,
    radius: int = 10,
) -> Image.Image:
    """Create a sleek Ocean-themed media-card placeholder thumbnail with rounded corners."""
    width, height = _validate_positive_size(size)
    if isinstance(radius, bool) or not isinstance(radius, int) or radius < 0:
        raise ValueError("radius must be a non-negative integer")
    return _create_placeholder_cached(width, height, dark, radius).copy()


@lru_cache(maxsize=128)
def _render_vector_icon_cached(
    draw_fn: Callable[[ImageDraw.ImageDraw, int, str], None],
    color: str,
    size: int = 18,
) -> Image.Image:
    """Render and cache a 4x supersampled vector icon for crisp edges on all DPIs."""
    scale = 4
    canvas_size = size * scale
    img = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw_fn(draw, canvas_size, color)
    try:
        return img.resize((size, size), Image.Resampling.LANCZOS)
    finally:
        img.close()


def clear_icon_cache() -> None:
    """Clear all rendered icon, mask, and placeholder LRU caches."""
    _render_vector_icon_cached.cache_clear()
    _rounded_corner_mask_cached.cache_clear()
    _create_placeholder_cached.cache_clear()


def make_dual_icon(
    draw_fn: Callable[[ImageDraw.ImageDraw, int, str], None],
    light_color: str,
    dark_color: str,
    size: int = 18,
) -> ctk.CTkImage:
    """Create a theme-aware CTkImage vector icon, deduplicating identical color renders."""
    if not callable(draw_fn):
        raise TypeError("draw_fn must be callable")
    if not isinstance(light_color, str) or not light_color.strip():
        raise ValueError("light_color must be a non-empty color string")
    if not isinstance(dark_color, str) or not dark_color.strip():
        raise ValueError("dark_color must be a non-empty color string")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ValueError("size must be a positive integer")
    light_img = _render_vector_icon_cached(draw_fn, light_color, size)
    dark_img = light_img if dark_color == light_color else _render_vector_icon_cached(draw_fn, dark_color, size)
    return ctk.CTkImage(light_image=light_img, dark_image=dark_img, size=(size, size))


# ------------------------------------------------------------------
# Vector Icon Drawing Routines (normalized to s x s canvas)
# ------------------------------------------------------------------


def draw_download_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.10))
    cx = s // 2
    draw.line([(cx, int(s * 0.16)), (cx, int(s * 0.64))], fill=color, width=w)
    draw.line([(int(s * 0.30), int(s * 0.46)), (cx, int(s * 0.66))], fill=color, width=w)
    draw.line([(int(s * 0.70), int(s * 0.46)), (cx, int(s * 0.66))], fill=color, width=w)
    draw.line([(int(s * 0.18), int(s * 0.68)), (int(s * 0.18), int(s * 0.84))], fill=color, width=w)
    draw.line([(int(s * 0.82), int(s * 0.68)), (int(s * 0.82), int(s * 0.84))], fill=color, width=w)
    draw.line([(int(s * 0.18), int(s * 0.84)), (int(s * 0.82), int(s * 0.84))], fill=color, width=w)


def draw_history_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.10))
    pad = int(s * 0.16)
    draw.ellipse((pad, pad, s - pad, s - pad), outline=color, width=w)
    cx, cy = s // 2, s // 2
    draw.line([(cx, int(s * 0.32)), (cx, cy)], fill=color, width=w)
    draw.line([(cx, cy), (int(s * 0.66), int(s * 0.60))], fill=color, width=w)


def draw_search_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.11))
    draw.ellipse(
        (int(s * 0.16), int(s * 0.16), int(s * 0.68), int(s * 0.68)),
        outline=color,
        width=w,
    )
    draw.line(
        [(int(s * 0.61), int(s * 0.61)), (int(s * 0.85), int(s * 0.85))],
        fill=color,
        width=w,
    )


def draw_paste_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.09))
    draw.rounded_rectangle(
        (int(s * 0.20), int(s * 0.22), int(s * 0.80), int(s * 0.88)),
        radius=int(s * 0.10),
        outline=color,
        width=w,
    )
    draw.rounded_rectangle(
        (int(s * 0.36), int(s * 0.12), int(s * 0.64), int(s * 0.30)),
        radius=int(s * 0.06),
        fill=color,
    )
    draw.line([(int(s * 0.34), int(s * 0.48)), (int(s * 0.66), int(s * 0.48))], fill=color, width=w)
    draw.line([(int(s * 0.34), int(s * 0.66)), (int(s * 0.58), int(s * 0.66))], fill=color, width=w)


def draw_folder_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.09))
    pts = [
        (int(s * 0.14), int(s * 0.24)),
        (int(s * 0.42), int(s * 0.24)),
        (int(s * 0.50), int(s * 0.34)),
        (int(s * 0.86), int(s * 0.34)),
        (int(s * 0.86), int(s * 0.80)),
        (int(s * 0.14), int(s * 0.80)),
    ]
    draw.polygon(pts, outline=color, width=w)


def draw_channel_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.10))
    draw.ellipse(
        (int(s * 0.34), int(s * 0.16), int(s * 0.66), int(s * 0.48)),
        outline=color,
        width=w,
    )
    draw.arc(
        (int(s * 0.18), int(s * 0.54), int(s * 0.82), int(s * 1.05)),
        start=180,
        end=360,
        fill=color,
        width=w,
    )


def draw_clock_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.10))
    pad = int(s * 0.14)
    draw.ellipse((pad, pad, s - pad, s - pad), outline=color, width=w)
    cx, cy = s // 2, s // 2
    draw.line([(cx, int(s * 0.30)), (cx, cy)], fill=color, width=w)
    draw.line([(cx, cy), (int(s * 0.68), cy)], fill=color, width=w)


def draw_play_badge_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    cx, cy = s // 2, s // 2
    r = s * 0.28
    tri = [
        (cx - r * 0.65, cy - r * math.sin(math.pi / 3)),
        (cx - r * 0.65, cy + r * math.sin(math.pi / 3)),
        (cx + r * 1.15, cy),
    ]
    draw.polygon(tri, fill=color)


def draw_trash_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.09))
    draw.line([(int(s * 0.20), int(s * 0.26)), (int(s * 0.80), int(s * 0.26))], fill=color, width=w)
    draw.line([(int(s * 0.38), int(s * 0.16)), (int(s * 0.62), int(s * 0.16))], fill=color, width=w)
    draw.rounded_rectangle(
        (int(s * 0.26), int(s * 0.26), int(s * 0.74), int(s * 0.84)),
        radius=int(s * 0.08),
        outline=color,
        width=w,
    )
    draw.line([(int(s * 0.42), int(s * 0.42)), (int(s * 0.42), int(s * 0.70))], fill=color, width=w)
    draw.line([(int(s * 0.58), int(s * 0.42)), (int(s * 0.58), int(s * 0.70))], fill=color, width=w)


def draw_queue_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    """Stacked playlist / queue lines with mini play triangle."""
    w = max(2, int(s * 0.095))
    draw.line([(int(s * 0.16), int(s * 0.24)), (int(s * 0.84), int(s * 0.24))], fill=color, width=w)
    draw.line([(int(s * 0.16), int(s * 0.48)), (int(s * 0.84), int(s * 0.48))], fill=color, width=w)
    draw.line([(int(s * 0.16), int(s * 0.72)), (int(s * 0.54), int(s * 0.72))], fill=color, width=w)
    tri = [
        (int(s * 0.64), int(s * 0.60)),
        (int(s * 0.64), int(s * 0.86)),
        (int(s * 0.86), int(s * 0.73)),
    ]
    draw.polygon(tri, fill=color)


def draw_stop_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    """Rounded stop square for Cancel buttons."""
    pad = int(s * 0.24)
    draw.rounded_rectangle(
        (pad, pad, s - pad, s - pad),
        radius=int(s * 0.10),
        fill=color,
    )


def draw_plus_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    """Crisp plus icon for Add to Queue."""
    w = max(2, int(s * 0.10))
    cx, cy = s // 2, s // 2
    draw.line([(cx, int(s * 0.20)), (cx, int(s * 0.80))], fill=color, width=w)
    draw.line([(int(s * 0.20), cy), (int(s * 0.80), cy)], fill=color, width=w)


def draw_reload_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    """Circular refresh / re-download icon."""
    w = max(2, int(s * 0.10))
    pad = int(s * 0.18)
    draw.arc((pad, pad, s - pad, s - pad), start=40, end=330, fill=color, width=w)
    ax, ay = int(s * 0.76), int(s * 0.24)
    draw.line([(ax, ay), (int(s * 0.58), int(s * 0.24))], fill=color, width=w)
    draw.line([(ax, ay), (ax, int(s * 0.42))], fill=color, width=w)


def draw_copy_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    """Overlapping rounded sheets for Copy URL."""
    w = max(2, int(s * 0.09))
    draw.rounded_rectangle(
        (int(s * 0.34), int(s * 0.34), int(s * 0.84), int(s * 0.86)),
        radius=int(s * 0.08),
        outline=color,
        width=w,
    )
    draw.line([(int(s * 0.20), int(s * 0.66)), (int(s * 0.20), int(s * 0.20))], fill=color, width=w)
    draw.line([(int(s * 0.20), int(s * 0.20)), (int(s * 0.66), int(s * 0.20))], fill=color, width=w)


def draw_clear_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    """Crisp X icon for clearing input fields."""
    w = max(2, int(s * 0.11))
    p1, p2 = int(s * 0.26), int(s * 0.74)
    draw.line([(p1, p1), (p2, p2)], fill=color, width=w)
    draw.line([(p2, p1), (p1, p2)], fill=color, width=w)


def draw_settings_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    """Crisp gear icon for Settings navigation."""
    w = max(2, int(s * 0.095))
    cx, cy = s / 2.0, s / 2.0
    outer_r = s * 0.30
    inner_r = s * 0.13
    tooth_len = s * 0.11

    draw.ellipse((cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r), outline=color, width=w)
    draw.ellipse((cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r), outline=color, width=w)

    for i in range(8):
        angle = i * (math.pi / 4.0)
        x1 = cx + (outer_r - w * 0.2) * math.cos(angle)
        y1 = cy + (outer_r - w * 0.2) * math.sin(angle)
        x2 = cx + (outer_r + tooth_len) * math.cos(angle)
        y2 = cy + (outer_r + tooth_len) * math.sin(angle)
        draw.line([(x1, y1), (x2, y2)], fill=color, width=w)


# ------------------------------------------------------------------
# Structured Icon Bundle Builder
# ------------------------------------------------------------------


@dataclass
class AppIcons:
    """Holds strong references to all CTkImage assets used across the GUI."""

    placeholder_thumb: ctk.CTkImage
    brand: ctk.CTkImage
    has_custom_brand: bool
    nav_dl_idle: ctk.CTkImage
    nav_dl_active: ctk.CTkImage
    nav_queue_idle: ctk.CTkImage
    nav_queue_active: ctk.CTkImage
    nav_hist_idle: ctk.CTkImage
    nav_hist_active: ctk.CTkImage
    nav_settings_idle: ctk.CTkImage
    nav_settings_active: ctk.CTkImage
    paste: ctk.CTkImage
    clear: ctk.CTkImage
    fetch: ctk.CTkImage
    plus: ctk.CTkImage
    plus_white: ctk.CTkImage
    folder: ctk.CTkImage
    download: ctk.CTkImage
    stop: ctk.CTkImage
    channel: ctk.CTkImage
    clock: ctk.CTkImage
    trash: ctk.CTkImage
    play: ctk.CTkImage
    reload: ctk.CTkImage
    reload_white: ctk.CTkImage
    copy: ctk.CTkImage


def build_app_icons(
    app_icon_png: Path | str,
    thumbnail_size: tuple[int, int] = (240, 135),
    thumbnail_radius: int = 10,
) -> AppIcons:
    """Build and return the complete theme-aware icon bundle for DevioFetch."""
    icon_path = Path(app_icon_png) if isinstance(app_icon_png, (Path, str)) else None
    placeholder = ctk.CTkImage(
        light_image=create_placeholder_thumbnail(thumbnail_size, dark=False, radius=thumbnail_radius),
        dark_image=create_placeholder_thumbnail(thumbnail_size, dark=True, radius=thumbnail_radius),
        size=thumbnail_size,
    )

    has_custom_brand = False
    if icon_path is not None and icon_path.is_file():
        try:
            with Image.open(icon_path) as raw_brand:
                brand_img = raw_brand.convert("RGBA").resize((36, 36), Image.Resampling.LANCZOS)
            brand_icon = ctk.CTkImage(light_image=brand_img, dark_image=brand_img, size=(36, 36))
            has_custom_brand = True
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError, ValueError) as exc:
            _log.warning("Failed to load custom brand icon %s: %s", icon_path, exc)
            brand_icon = make_dual_icon(draw_download_icon, "#FFFFFF", "#FFFFFF", size=20)
    else:
        brand_icon = make_dual_icon(draw_download_icon, "#FFFFFF", "#FFFFFF", size=20)

    return AppIcons(
        placeholder_thumb=placeholder,
        brand=brand_icon,
        has_custom_brand=has_custom_brand,
        nav_dl_idle=make_dual_icon(draw_download_icon, "#475569", "#94A3B8", size=17),
        nav_dl_active=make_dual_icon(draw_download_icon, "#0284C7", "#38BDF8", size=17),
        nav_queue_idle=make_dual_icon(draw_queue_icon, "#475569", "#94A3B8", size=17),
        nav_queue_active=make_dual_icon(draw_queue_icon, "#0284C7", "#38BDF8", size=17),
        nav_hist_idle=make_dual_icon(draw_history_icon, "#475569", "#94A3B8", size=17),
        nav_hist_active=make_dual_icon(draw_history_icon, "#0284C7", "#38BDF8", size=17),
        nav_settings_idle=make_dual_icon(draw_settings_icon, "#475569", "#94A3B8", size=17),
        nav_settings_active=make_dual_icon(draw_settings_icon, "#0284C7", "#38BDF8", size=17),
        paste=make_dual_icon(draw_paste_icon, "#0F172A", "#E2E8F0", size=15),
        clear=make_dual_icon(draw_clear_icon, "#64748B", "#94A3B8", size=13),
        fetch=make_dual_icon(draw_search_icon, "#FFFFFF", "#FFFFFF", size=15),
        plus=make_dual_icon(draw_plus_icon, "#0F172A", "#E2E8F0", size=15),
        plus_white=make_dual_icon(draw_plus_icon, "#FFFFFF", "#FFFFFF", size=15),
        folder=make_dual_icon(draw_folder_icon, "#0F172A", "#E2E8F0", size=15),
        download=make_dual_icon(draw_download_icon, "#FFFFFF", "#FFFFFF", size=18),
        stop=make_dual_icon(draw_stop_icon, "#FFFFFF", "#FFFFFF", size=14),
        channel=make_dual_icon(draw_channel_icon, "#475569", "#94A3B8", size=14),
        clock=make_dual_icon(draw_clock_icon, "#0F766E", "#2DD4BF", size=14),
        trash=make_dual_icon(draw_trash_icon, "#64748B", "#94A3B8", size=14),
        play=make_dual_icon(draw_play_badge_icon, "#FFFFFF", "#FFFFFF", size=14),
        reload=make_dual_icon(draw_reload_icon, "#0F172A", "#E2E8F0", size=14),
        reload_white=make_dual_icon(draw_reload_icon, "#FFFFFF", "#FFFFFF", size=14),
        copy=make_dual_icon(draw_copy_icon, "#0F172A", "#E2E8F0", size=14),
    )
