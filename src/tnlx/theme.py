"""
Identidade visual TN-LX + modo escuro.
"""

from __future__ import annotations

from dataclasses import dataclass

import tkinter as tk
from tkinter import ttk

# Paleta clara (logótipo TN-LX)
TNLX_BLACK = "#000000"
TNLX_YELLOW = "#FFDD00"
TNLX_YELLOW_ACTIVE = "#E6C700"
TNLX_WHITE = "#FFFFFF"
TNLX_GRAY_LINE = "#E8E8E8"
TNLX_TEXT_MUTED = "#333333"

FONT_UI = ("Segoe UI", 9)
FONT_UI_BOLD = ("Segoe UI", 9, "bold")
FONT_TITLE = ("Segoe UI", 10, "bold")


@dataclass(frozen=True)
class ThemeTokens:
    bg: str
    fg: str
    fg_muted: str
    border: str
    log_bg: str
    log_fg: str
    log_select_bg: str
    tree_group: str
    tree_ativo: str
    tree_inativo: str
    tree_erro: str
    tree_select: str
    log_ok: str
    log_erro: str
    log_stop: str
    log_info: str
    secondary_btn_bg: str
    secondary_btn_active: str
    trough: str


def get_theme_tokens(dark: bool) -> ThemeTokens:
    if not dark:
        return ThemeTokens(
            bg=TNLX_WHITE,
            fg=TNLX_BLACK,
            fg_muted=TNLX_TEXT_MUTED,
            border="#DDDDDD",
            log_bg=TNLX_WHITE,
            log_fg=TNLX_BLACK,
            log_select_bg="#FFF8B8",
            tree_group="#E8E8E8",
            # Ativo = verde suave; seleção = azul (antes ambos amarelos, indistinguíveis).
            tree_ativo="#c8e6c9",
            tree_inativo=TNLX_WHITE,
            tree_erro="#FFE0E0",
            tree_select="#b3d9ff",
            log_ok="#0d5016",
            log_erro="#c1121f",
            log_stop="#6b5a00",
            log_info=TNLX_BLACK,
            secondary_btn_bg=TNLX_WHITE,
            secondary_btn_active=TNLX_GRAY_LINE,
            trough=TNLX_WHITE,
        )
    return ThemeTokens(
        bg="#1e1e1e",
        fg="#e4e4e4",
        fg_muted="#a8a8a8",
        border="#3c3c3c",
        log_bg="#141414",
        log_fg="#d4d4d4",
        log_select_bg="#3d3d1a",
        tree_group="#2d2d2d",
        tree_ativo="#1e4d2e",
        tree_inativo="#252526",
        tree_erro="#4a2828",
        tree_select="#2a4a70",
        log_ok="#6bcf7f",
        log_erro="#ff7a7a",
        log_stop="#d4a84b",
        log_info="#d4d4d4",
        secondary_btn_bg="#3c3c3c",
        secondary_btn_active="#505050",
        trough="#1e1e1e",
    )


def apply_tnlx_theme(root: tk.Misc, dark: bool = False) -> ttk.Style:
    """Aplica tema claro ou escuro (ttk + fundo da janela). Suporta CTk."""
    tok = get_theme_tokens(dark)
    try:
        import customtkinter as ctk

        if isinstance(root, (ctk.CTk, ctk.CTkToplevel)):
            root.configure(fg_color=tok.bg)
        else:
            root.configure(bg=tok.bg)
    except (ImportError, tk.TclError):
        try:
            root.configure(bg=tok.bg)
        except tk.TclError:
            pass
    style = ttk.Style(root)

    if "clam" in style.theme_names():
        style.theme_use("clam")

    style.configure(".", background=tok.bg, foreground=tok.fg, font=FONT_UI)
    style.configure("TLabel", background=tok.bg, foreground=tok.fg)
    style.configure("TFrame", background=tok.bg)
    style.configure("TLabelframe", background=tok.bg, foreground=tok.fg)
    style.configure(
        "TLabelframe.Label",
        background=tok.bg,
        foreground=tok.fg,
        font=FONT_TITLE,
    )

    style.configure(
        "Muted.TLabel",
        background=tok.bg,
        foreground=tok.fg_muted,
        font=FONT_UI,
    )

    style.configure(
        "TNLXPrimary.TButton",
        background=TNLX_YELLOW,
        foreground=TNLX_BLACK,
        font=FONT_UI_BOLD,
        padding=(10, 6),
        borderwidth=0,
        focuscolor=TNLX_YELLOW,
    )
    style.map(
        "TNLXPrimary.TButton",
        background=[("active", TNLX_YELLOW_ACTIVE), ("pressed", TNLX_YELLOW_ACTIVE)],
    )

    style.configure(
        "TNLXSecondary.TButton",
        background=tok.secondary_btn_bg,
        foreground=tok.fg,
        font=FONT_UI,
        padding=(8, 5),
        borderwidth=1,
        relief="solid",
    )
    style.map(
        "TNLXSecondary.TButton",
        background=[
            ("active", tok.secondary_btn_active),
            ("pressed", tok.secondary_btn_active),
        ],
    )

    style.configure(
        "TCheckbutton",
        background=tok.bg,
        foreground=tok.fg,
        focuscolor=tok.bg,
    )
    style.map("TCheckbutton", background=[("active", tok.bg)])

    style.configure(
        "TCombobox",
        fieldbackground=tok.secondary_btn_bg if dark else TNLX_WHITE,
        background=tok.secondary_btn_bg if dark else TNLX_WHITE,
        foreground=tok.fg,
        arrowcolor=tok.fg,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", tok.secondary_btn_bg if dark else TNLX_WHITE)],
    )

    style.configure(
        "Treeview",
        background=tok.tree_inativo,
        fieldbackground=tok.tree_inativo,
        foreground=tok.fg,
        rowheight=24,
        font=FONT_UI,
    )
    style.configure(
        "Treeview.Heading",
        background=TNLX_YELLOW,
        foreground=TNLX_BLACK,
        font=FONT_UI_BOLD,
        relief="flat",
    )
    if dark:
        style.configure(
            "Treeview.Heading",
            background="#c9b000",
            foreground=TNLX_BLACK,
        )
    style.map(
        "Treeview",
        background=[("selected", tok.tree_select)],
        foreground=[("selected", tok.fg)],
    )

    style.configure(
        "Vertical.TScrollbar",
        background=tok.secondary_btn_bg,
        troughcolor=tok.trough,
        arrowcolor=tok.fg,
    )
    style.configure(
        "Horizontal.TScrollbar",
        background=tok.secondary_btn_bg,
        troughcolor=tok.trough,
        arrowcolor=tok.fg,
    )

    return style


def apply_tree_row_tags(tree: ttk.Treeview, dark: bool) -> None:
    """Cores das linhas da Treeview (grupo, estados)."""
    tok = get_theme_tokens(dark)
    tree.tag_configure(
        "group_header",
        background=tok.tree_group,
        foreground=tok.fg,
    )
    fg_ativo = "#14532d" if not dark else "#b8f0c8"
    tree.tag_configure(
        "ativo",
        background=tok.tree_ativo,
        foreground=fg_ativo,
    )
    tree.tag_configure(
        "inativo",
        background=tok.tree_inativo,
        foreground=tok.fg,
    )
    tree.tag_configure(
        "erro",
        background=tok.tree_erro,
        foreground="#ff9999" if dark else "#8B0000",
    )


def apply_log_tags(
    text_widget: tk.Text,
    dark: bool,
    tag_ok: str,
    tag_erro: str,
    tag_stop: str,
    tag_info: str,
) -> None:
    tok = get_theme_tokens(dark)
    text_widget.configure(
        bg=tok.log_bg,
        fg=tok.log_fg,
        insertbackground=tok.log_fg,
        selectbackground=tok.log_select_bg,
        highlightbackground=tok.border,
    )
    text_widget.tag_configure(tag_ok, foreground=tok.log_ok)
    text_widget.tag_configure(tag_erro, foreground=tok.log_erro)
    text_widget.tag_configure(tag_stop, foreground=tok.log_stop)
    text_widget.tag_configure(tag_info, foreground=tok.log_info)
