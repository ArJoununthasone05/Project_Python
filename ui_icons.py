"""Antialiased vector-style icons and rounded thumbnail helpers using Pillow."""

from __future__ import annotations

import math
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageDraw


def apply_rounded_corners(image: Image.Image, radius: int = 12) -> Image.Image:
    """Return an RGBA copy of image with smooth antialiased rounded corners."""
    rgba = image.convert("RGBA")
    width, height = rgba.size

    scale = 4
    mask_large = Image.new("L", (width * scale, height * scale), 0)
    draw = ImageDraw.Draw(mask_large)
    draw.rounded_rectangle(
        (0, 0, width * scale - 1, height * scale - 1),
        radius=radius * scale,
        fill=255,
    )
    mask = mask_large.resize((width, height), Image.Resampling.LANCZOS)
    mask_large.close()
    rgba.putalpha(mask)
    mask.close()
    return rgba


def create_placeholder_thumbnail(
    size: tuple[int, int] = (256, 144),
    dark: bool = True,
    radius: int = 10,
) -> Image.Image:
    """Create a sleek media-card placeholder thumbnail with rounded corners."""
    width, height = size
    scale = 2
    sw, sh = width * scale, height * scale

    bg_top = (28, 28, 42) if dark else (232, 235, 242)
    bg_bottom = (18, 18, 28) if dark else (218, 222, 232)
    circle_fill = (38, 38, 54) if dark else (255, 255, 255)
    circle_border = (64, 64, 88) if dark else (200, 206, 220)
    play_fill = (255, 0, 51) if dark else (230, 0, 46)

    img = Image.new("RGB", (sw, sh), bg_top)
    draw = ImageDraw.Draw(img)

    # Subtle vertical gradient
    for y in range(sh):
        t = y / max(1, sh - 1)
        r = int(bg_top[0] + (bg_bottom[0] - bg_top[0]) * t)
        g = int(bg_top[1] + (bg_bottom[1] - bg_top[1]) * t)
        b = int(bg_top[2] + (bg_bottom[2] - bg_top[2]) * t)
        draw.line([(0, y), (sw, y)], fill=(r, g, b))

    # Subtle corner grid accents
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

    resized = img.resize(size, Image.Resampling.LANCZOS)
    img.close()
    try:
        return apply_rounded_corners(resized, radius=radius)
    finally:
        resized.close()


def _render_vector_icon(
    draw_fn: Callable[[ImageDraw.ImageDraw, int, str], None],
    color: str,
    size: int = 18,
) -> Image.Image:
    """Render a 4x supersampled vector icon for crisp edges on all DPIs."""
    scale = 4
    canvas_size = size * scale
    img = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw_fn(draw, canvas_size, color)
    try:
        return img.resize((size, size), Image.Resampling.LANCZOS)
    finally:
        img.close()


def make_dual_icon(
    draw_fn: Callable[[ImageDraw.ImageDraw, int, str], None],
    light_color: str,
    dark_color: str,
    size: int = 18,
) -> ctk.CTkImage:
    """Create a theme-aware CTkImage vector icon."""
    light_img = _render_vector_icon(draw_fn, light_color, size=size)
    dark_img = _render_vector_icon(draw_fn, dark_color, size=size)
    return ctk.CTkImage(light_image=light_img, dark_image=dark_img, size=(size, size))


# ------------------------------------------------------------------
# Vector Icon Drawing Routines (normalized to s x s canvas)
# ------------------------------------------------------------------


def draw_download_icon(draw: ImageDraw.ImageDraw, s: int, color: str) -> None:
    w = max(2, int(s * 0.10))
    cx = s // 2
    # Vertical shaft
    draw.line([(cx, int(s * 0.16)), (cx, int(s * 0.64))], fill=color, width=w)
    # Arrowhead
    draw.line([(int(s * 0.30), int(s * 0.46)), (cx, int(s * 0.66))], fill=color, width=w)
    draw.line([(int(s * 0.70), int(s * 0.46)), (cx, int(s * 0.66))], fill=color, width=w)
    # Tray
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
    # Head
    draw.ellipse(
        (int(s * 0.34), int(s * 0.16), int(s * 0.66), int(s * 0.48)),
        outline=color,
        width=w,
    )
    # Shoulders arc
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
    # Crisp centered play triangle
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
