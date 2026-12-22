"""Janela para colar JSON e gerar o CSV de túneis."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Callable, Optional, Union

import customtkinter as ctk

from tnlx.branding import build_header_row
from tnlx.ctk_theme import primary_button_kwargs, secondary_button_kwargs
from tnlx.infrastructure.csv_catalog import save_document_rows
from tnlx.infrastructure.json_catalog import parse_tunnels_json
from tnlx.infrastructure.profile_store import load_app_config
from tnlx.theme import apply_tnlx_theme, get_theme_tokens

_EXAMPLE = """[
  {
    "grupo": "DEV",
    "servico": "exemplo",
    "porta_local": "8080",
    "ip_remoto": "127.0.0.1",
    "porta_remota": "8080"
  }
]"""


class ImportJsonWindow(ctk.CTkToplevel):
    def __init__(
        self,
        parent: Union[tk.Tk, ctk.CTk],
        csv_path: str,
        on_success: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self.csv_path = csv_path
        self.on_success = on_success

        self.title("TN-LX · importar túneis (JSON)")
        self.geometry("720x520")
        self.minsize(560, 400)
        self._theme_dark = bool(load_app_config().get("dark_mode", False))
        apply_tnlx_theme(self, dark=self._theme_dark)
        self.transient(parent)
        self.grab_set()

        self._subtitle = tk.StringVar(
            value="Cole um array JSON; será criado o ficheiro CSV de túneis."
        )
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _build_ui(self) -> None:
        d = self._theme_dark
        tok = get_theme_tokens(d)
        main = ctk.CTkFrame(self, fg_color=tok.bg, corner_radius=0)
        main.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        build_header_row(
            main,
            self._subtitle,
            title="importar túneis (JSON)",
            dark=d,
        )

        ctk.CTkLabel(
            main,
            text=(
                "Cada objeto deve ter: grupo, servico, porta_local, ip_remoto, porta_remota "
                "(ou group, service, local_port, remote_ip, remote_port)."
            ),
            wraplength=660,
            text_color=tok.fg_muted,
            anchor="w",
            justify="left",
        ).pack(anchor="w", pady=(0, 8))

        _tok = get_theme_tokens(self._theme_dark)
        self._json_text = tk.Text(
            main,
            height=16,
            wrap="none",
            font=("Consolas", 9),
            bg=_tok.log_bg,
            fg=_tok.log_fg,
            insertbackground=_tok.log_fg,
            relief="flat",
            highlightthickness=1,
            highlightbackground=_tok.border,
        )
        self._json_text.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        self._json_text.insert("1.0", _EXAMPLE)

        btn_row = ctk.CTkFrame(main, fg_color="transparent")
        btn_row.pack(fill=tk.X)

        ctk.CTkButton(
            btn_row,
            text="Inserir exemplo",
            command=self._insert_example,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=(0, 8))

        ctk.CTkButton(
            btn_row,
            text="Gerar CSV e aplicar",
            command=self._apply,
            **primary_button_kwargs(),
        ).pack(side=tk.LEFT, padx=8)

        ctk.CTkButton(
            btn_row,
            text="Cancelar",
            command=self._on_cancel,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=8)

    def _insert_example(self) -> None:
        self._json_text.delete("1.0", tk.END)
        self._json_text.insert("1.0", _EXAMPLE)

    def _apply(self) -> None:
        raw = self._json_text.get("1.0", tk.END)
        rows, err = parse_tunnels_json(raw)
        if err:
            messagebox.showerror("JSON", err, parent=self)
            return
        werr = save_document_rows(self.csv_path, rows)
        if werr:
            messagebox.showerror("Erro ao guardar", werr, parent=self)
            return
        if self.on_success:
            self.on_success()
        self.grab_release()
        self.destroy()

    def _on_cancel(self) -> None:
        self.grab_release()
        self.destroy()
