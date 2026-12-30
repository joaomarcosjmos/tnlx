"""Configure the SSH host and private key path."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, Optional, Union

import customtkinter as ctk

from tnlx.infrastructure.profile_store import (
    load_app_config,
    normalize_gui_active_tunnels_height,
    save_app_config,
)
from tnlx.branding import build_header_row
from tnlx.constants import (
    GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX,
    GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN,
    SSH_HOST_DEFAULT,
)
from tnlx.ctk_theme import primary_button_kwargs, secondary_button_kwargs
from tnlx.theme import apply_tnlx_theme, get_theme_tokens


class SettingsWindow(ctk.CTkToplevel):
    def __init__(
        self,
        parent: Union[tk.Tk, ctk.CTk],
        on_saved: Optional[Callable[[str, Optional[str], int], None]] = None,
    ):
        super().__init__(parent)
        self.on_saved = on_saved

        self.title("TN-LX · Settings")
        self.geometry("640x480")
        self.minsize(520, 400)
        self._theme_dark = bool(load_app_config().get("dark_mode", False))
        apply_tnlx_theme(self, dark=self._theme_dark)
        self.transient(parent)
        self.grab_set()

        cfg = load_app_config()
        self._host_var = tk.StringVar(value=cfg.get("ssh_host") or SSH_HOST_DEFAULT)
        self._key_var = tk.StringVar(value=cfg.get("ssh_identity_file") or "")
        self._subtitle = tk.StringVar(
            value="SSH host, key and active tunnel list height"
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
            title="Settings",
            dark=d,
        )

        form = ctk.CTkFrame(main, fg_color=tok.bg, corner_radius=8)
        form.pack(fill=tk.BOTH, expand=True, pady=(8, 0))

        inner = ctk.CTkFrame(form, fg_color="transparent")
        inner.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        ctk.CTkLabel(
            inner,
            text="SSH host (alias or user@server):",
            text_color=tok.fg,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))
        ctk.CTkEntry(
            inner,
            textvariable=self._host_var,
            width=520,
        ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 12))

        ctk.CTkLabel(
            inner,
            text="Private key (optional):",
            text_color=tok.fg,
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=(0, 4))
        key_row = ctk.CTkFrame(inner, fg_color="transparent")
        key_row.grid(row=3, column=0, columnspan=2, sticky="ew")
        ctk.CTkEntry(
            key_row,
            textvariable=self._key_var,
            width=420,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ctk.CTkButton(
            key_row,
            text="Browse…",
            command=self._browse_key,
            width=100,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=(8, 0))

        h0 = normalize_gui_active_tunnels_height(
            load_app_config().get("gui_active_tunnels_height_px")
        )
        ctk.CTkLabel(
            inner,
            text="Active tunnel list height (pixels):",
            text_color=tok.fg,
            anchor="w",
        ).grid(row=4, column=0, sticky="w", pady=(16, 4))
        h_row = ctk.CTkFrame(inner, fg_color="transparent")
        h_row.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self._active_h_display = tk.StringVar(value=str(h0))
        self._active_h_slider = ctk.CTkSlider(
            h_row,
            from_=GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN,
            to=GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX,
            number_of_steps=(
                GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX
                - GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN
            )
            // 2,
            command=lambda v: self._active_h_display.set(str(int(round(float(v))))),
        )
        self._active_h_slider.set(float(h0))
        self._active_h_slider.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        ctk.CTkLabel(
            h_row,
            textvariable=self._active_h_display,
            width=44,
            text_color=tok.fg,
        ).pack(side=tk.LEFT)
        ctk.CTkLabel(
            inner,
            text=f"({GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN}–{GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX} px; saved in app_config.json)",
            text_color=tok.fg_muted,
            anchor="w",
            font=("Segoe UI", 8),
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(0, 4))

        _tok = get_theme_tokens(self._theme_dark)
        hint = tk.Text(
            inner,
            height=5,
            wrap="word",
            font=("Segoe UI", 8),
            bg=_tok.bg,
            fg=_tok.fg_muted,
            relief="flat",
            highlightthickness=0,
        )
        hint.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        hint.insert(
            "1.0",
            "Tunnels run SSH in non-interactive mode (BatchMode, standard input closed, "
            "IdentityAgent=none). SSH will not ask for a password. Use a "
            "key file with IdentityFile in ~/.ssh/config or select a key here.\n\n"
            "Interactive password-only authentication and PKCS11 without a "
            "key file are unsupported in this mode.",
        )
        hint.configure(state="disabled")

        inner.columnconfigure(0, weight=1)

        btn_row = ctk.CTkFrame(main, fg_color="transparent")
        btn_row.pack(fill=tk.X, pady=(14, 0))

        ctk.CTkButton(
            btn_row,
            text="Save",
            command=self._save,
            **primary_button_kwargs(),
        ).pack(side=tk.LEFT, padx=(0, 8))
        ctk.CTkButton(
            btn_row,
            text="Cancel",
            command=self._on_cancel,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT)

    def _browse_key(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="SSH private key",
            filetypes=[
                ("SSH key", "*.pem *.key id_* *_rsa *_ed25519 *"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self._key_var.set(path)

    def _save(self):
        host = self._host_var.get().strip()
        key = self._key_var.get().strip()

        if not host:
            messagebox.showerror(
                "Validation",
                "Enter an SSH host (alias in ~/.ssh/config or user@server).",
                parent=self,
            )
            return

        if key:
            p = Path(key).expanduser()
            if not p.is_file():
                messagebox.showerror(
                    "Validation",
                    f"Key file does not exist:\n{p}",
                    parent=self,
                )
                return

        h_px = normalize_gui_active_tunnels_height(
            int(round(float(self._active_h_slider.get())))
        )

        err = save_app_config(
            ssh_host=host,
            ssh_identity_file=key,
            gui_active_tunnels_height_px=h_px,
        )
        if err:
            messagebox.showerror("Save failed", err, parent=self)
            return

        identity_opt: Optional[str] = key if key else None
        if self.on_saved:
            self.on_saved(host, identity_opt, h_px)

        messagebox.showinfo(
            "Saved",
            "Settings saved to data/app_config.json",
            parent=self,
        )
        self.grab_release()
        self.destroy()

    def _on_cancel(self):
        self.grab_release()
        self.destroy()
