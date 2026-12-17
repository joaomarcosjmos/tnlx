"""Tema CustomTkinter alinhado à identidade TN-LX (amarelo/preto)."""

from __future__ import annotations

from typing import Any, Dict

import customtkinter as ctk

from tnlx.theme import TNLX_BLACK, TNLX_YELLOW, TNLX_YELLOW_ACTIVE, get_theme_tokens

# Largura de cantos e tipografia mais próximos de apps modernas
CTK_CORNER = 8
CTK_FONT = ("Segoe UI", 13)
CTK_FONT_SMALL = ("Segoe UI", 12)


def configure_ctk_appearance(dark: bool) -> None:
    ctk.set_appearance_mode("dark" if dark else "light")
    ctk.set_default_color_theme("dark-blue")


def primary_button_kwargs() -> Dict[str, Any]:
    return {
        "fg_color": TNLX_YELLOW,
        "text_color": TNLX_BLACK,
        "hover_color": TNLX_YELLOW_ACTIVE,
        "corner_radius": CTK_CORNER,
        "font": CTK_FONT,
        "border_width": 0,
    }


def secondary_button_kwargs(dark: bool) -> Dict[str, Any]:
    tok = get_theme_tokens(dark)
    return {
        "fg_color": tok.secondary_btn_bg,
        "text_color": tok.fg,
        "hover_color": tok.secondary_btn_active,
        "border_width": 1,
        "border_color": tok.border,
        "corner_radius": CTK_CORNER,
        "font": CTK_FONT,
    }


def frame_fg(dark: bool) -> str:
    return get_theme_tokens(dark).bg


def muted_text_color(dark: bool) -> str:
    return get_theme_tokens(dark).fg_muted
