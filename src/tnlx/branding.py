"""Cabeçalho com logótipo TN-LX e referência institucional."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Any, Optional

from tnlx.constants import ASSETS_DIR
from tnlx.theme import FONT_UI, get_theme_tokens


def logo_path(dark: bool = False) -> Path:
    """Logótipo para fundo claro (`tnlx_logo.png`) ou escuro (`tnlx_logo_dark.png`)."""
    name = "tnlx_logo_dark.png" if dark else "tnlx_logo.png"
    return ASSETS_DIR / name


def load_logo_photo(path: Path, max_height: int = 56) -> Optional[tk.PhotoImage]:
    """Carrega PNG; reduz por subsample se for muito alto."""
    if not path.is_file():
        return None
    try:
        img = tk.PhotoImage(file=str(path))
    except tk.TclError:
        return None
    h = img.height()
    if h > max_height and h > 0:
        factor = max(1, round(h / max_height))
        img = img.subsample(factor, factor)
    return img


def build_header_row(
    parent: Any,
    subtitle_var: tk.StringVar,
    title: str = "túneis ssh",
    dark: bool = False,
) -> None:
    """
    Linha superior: logótipo TN-LX (se existir) + texto de contexto.
    Mantém referência à imagem em parent._tnlx_logo_photo para o GC do Tk.
    """
    tok = get_theme_tokens(dark)
    row = ttk.Frame(parent)
    row.pack(fill=tk.X, pady=(0, 8))

    photo = load_logo_photo(logo_path(dark))
    if photo is None and dark:
        photo = load_logo_photo(logo_path(False))
    if photo is not None:
        parent._tnlx_logo_photo = photo  # type: ignore[attr-defined]
        lbl_img = tk.Label(row, image=photo, bg=tok.bg, bd=0)
        lbl_img.pack(side=tk.LEFT, padx=(0, 16))
        parent._tnlx_logo_label = lbl_img  # type: ignore[attr-defined]
    else:
        parent._tnlx_logo_label = None  # type: ignore[attr-defined]

    text_col = ttk.Frame(row)
    text_col.pack(side=tk.LEFT, fill=tk.X, expand=True)

    lbl_title = tk.Label(
        text_col,
        text=title,
        font=("Segoe UI", 11, "bold"),
        fg=tok.fg,
        bg=tok.bg,
    )
    lbl_title.pack(anchor="w")
    parent._header_title_lbl = lbl_title  # type: ignore[attr-defined]

    lbl_sub = tk.Label(
        text_col,
        textvariable=subtitle_var,
        font=FONT_UI,
        fg=tok.fg_muted,
        bg=tok.bg,
        wraplength=560,
        justify=tk.LEFT,
    )
    lbl_sub.pack(anchor="w", pady=(2, 0))
    parent._header_subtitle_lbl = lbl_sub  # type: ignore[attr-defined]

    ref = tk.Label(
        text_col,
        text="TN-LX · Joao Silva",
        font=("Segoe UI", 8),
        fg=tok.fg_muted,
        bg=tok.bg,
        cursor="hand2",
    )
    ref.pack(anchor="w", pady=(6, 0))
    parent._header_link_lbl = ref  # type: ignore[attr-defined]

    def _open_site(_event=None):
        import webbrowser

        webbrowser.open("https://github.com/joaomarcosjmos")

    ref.bind("<Button-1>", _open_site)


def update_header_colors(main_frame: Any, dark: bool) -> None:
    """Atualiza logo e labels do cabeçalho após mudar tema."""
    tok = get_theme_tokens(dark)
    logo = getattr(main_frame, "_tnlx_logo_label", None)
    if logo is not None:
        photo = load_logo_photo(logo_path(dark))
        if photo is None and dark:
            photo = load_logo_photo(logo_path(False))
        if photo is not None:
            main_frame._tnlx_logo_photo = photo  # type: ignore[attr-defined]
            logo.configure(image=photo, bg=tok.bg)
        else:
            logo.configure(bg=tok.bg)
    for attr, fg in (
        ("_header_title_lbl", tok.fg),
        ("_header_subtitle_lbl", tok.fg_muted),
        ("_header_link_lbl", tok.fg_muted),
    ):
        w = getattr(main_frame, attr, None)
        if w is not None:
            w.configure(bg=tok.bg, fg=fg)
