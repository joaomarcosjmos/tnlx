"""Janela principal do gerenciador de túneis SSH (CustomTkinter)."""

import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from tnlx.infrastructure.profile_store import (
    load_app_config,
    normalize_gui_active_tunnels_height,
    save_app_config,
)
from tnlx.branding import build_header_row, update_header_colors
from tnlx.constants import (
    SSH_HOST_DEFAULT,
    TAG_ERRO,
    TAG_INFO,
    TAG_OK,
    TAG_STOP,
)
from tnlx.ctk_theme import (
    configure_ctk_appearance,
    muted_text_color,
    primary_button_kwargs,
    secondary_button_kwargs,
)
from tnlx.infrastructure.csv_catalog import load_tunnels_from_csv
from tnlx.editor_window import TunnelEditorWindow
from tnlx.import_json_window import ImportJsonWindow
from tnlx.infrastructure.openssh import Tunnel
from tnlx.settings_window import SettingsWindow
from tnlx.theme import (
    FONT_TITLE,
    apply_log_tags,
    apply_tnlx_theme,
    apply_tree_row_tags,
    get_theme_tokens,
)

# Filtro da lista: quando o toggle está desligado, mostra todos os grupos.
FILTER_ALL_PLACEHOLDER = "(todos)"


class TunnelApp(ctk.CTk):
    def __init__(
        self,
        csv_path: str,
        ssh_host: str,
        ssh_identity_file: Optional[str] = None,
    ):
        super().__init__()

        self.title("TN-LX · túneis SSH")
        self.geometry("1000x620")
        self.minsize(800, 500)

        _cfg = load_app_config()
        self.dark_mode = tk.BooleanVar(value=bool(_cfg.get("dark_mode", False)))
        self.reconnect_var = tk.BooleanVar(
            value=bool(_cfg.get("gui_auto_reconnect", True))
        )
        self._active_area_height_px = normalize_gui_active_tunnels_height(
            _cfg.get("gui_active_tunnels_height_px")
        )
        configure_ctk_appearance(self.dark_mode.get())
        apply_tnlx_theme(self, dark=self.dark_mode.get())

        self.csv_path = csv_path
        self.ssh_host = ssh_host
        self.ssh_identity_file = ssh_identity_file

        self.tunnels: List[Tunnel] = []
        self.tunnel_by_iid: dict[str, Tunnel] = {}
        self._watch_after_id: Optional[str] = None
        self._reconnect_after_ids: dict[int, str] = {}
        self._last_running_sig: tuple = ()

        err = self._load_tunnels()
        if err and not self._suppress_startup_csv_error(err):
            messagebox.showerror("Erro ao carregar CSV", err)

        self._create_widgets()
        self._populate_tree()
        self._update_setup_banners()
        self._update_status_counter()

        self._schedule_tunnel_watch()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._bind_shortcuts()

        # Primeiro arranque sem CSV: perguntar se quer abrir um existente
        if not self.tunnels and not Path(self.csv_path).exists():
            self.after(200, self._prompt_open_csv_on_first_run)

    def _header_text(self) -> str:
        parts = [f"Arquivo: {self.csv_path}", f"SSH host: {self.ssh_host}"]
        if self.ssh_identity_file:
            parts.append(f"Chave: {self.ssh_identity_file}")
        return "  |  ".join(parts)

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-r>", lambda _e: self.reload_csv())
        self.bind("<F5>", lambda _e: self.reload_csv())
        self.bind("<Control-q>", lambda _e: self.on_close())
        self.bind("<Control-comma>", lambda _e: self.open_settings())
        self.bind("<Control-o>", lambda _e: self.open_csv_file())

    def _prompt_open_csv_on_first_run(self) -> None:
        """Pergunta, no primeiro arranque, se o utilizador quer abrir um CSV existente."""
        answer = messagebox.askyesno(
            "Abrir ficheiro de túneis",
            "Não foi encontrado nenhum ficheiro de túneis.\n\n"
            "Deseja abrir um ficheiro CSV existente?\n\n"
            "(«Não» para começar com uma lista vazia)",
        )
        if answer:
            self.open_csv_file()

    def open_csv_file(self) -> None:
        """Abre um selector de ficheiro para escolher um CSV de túneis."""
        path = filedialog.askopenfilename(
            title="Abrir ficheiro de túneis",
            filetypes=[
                ("Ficheiros CSV", "*.csv"),
                ("Todos os ficheiros", "*.*"),
            ],
            initialdir=str(Path(self.csv_path).parent),
        )
        if not path:
            return  # utilizador cancelou

        self.csv_path = path
        save_app_config(csv_path=path)
        self.header_var.set(self._header_text())
        self.append_log(f"CSV alterado para: {path}", TAG_INFO)
        self.reload_csv(silent=True)

    def _update_window_title(self, active: int) -> None:
        if active:
            self.title(f"TN-LX · túneis SSH  [{active} ativo(s)]")
        else:
            self.title("TN-LX · túneis SSH")

    def _visible_filter_group(self) -> Optional[str]:
        """Se definido, só essas linhas aparecem na árvore."""
        if not self.filter_list_enabled.get():
            return None
        g = self.list_filter_var.get().strip()
        return g if g and g != FILTER_ALL_PLACEHOLDER else None

    def _on_filter_toggle(self):
        groups = self._group_order_from_csv()
        if self.filter_list_enabled.get():
            self.list_filter_combo.configure(values=groups or [FILTER_ALL_PLACEHOLDER])
            self.list_filter_combo.configure(state="readonly")
            if groups:
                cur = self.list_filter_var.get()
                if cur not in groups:
                    dev = "DEV" if "DEV" in groups else groups[0]
                    self.list_filter_var.set(dev)
        else:
            self.list_filter_var.set(FILTER_ALL_PLACEHOLDER)
            self.list_filter_combo.configure(
                values=[FILTER_ALL_PLACEHOLDER], state="disabled"
            )
        self._populate_tree()

    def _on_filter_group_picked(self, _event=None):
        if self.filter_list_enabled.get():
            self._populate_tree()

    def _on_reconnect_toggle(self) -> None:
        err = save_app_config(gui_auto_reconnect=self.reconnect_var.get())
        if err:
            self.append_log(
                f"Não foi possível gravar a preferência de reconexão: {err}",
                TAG_ERRO,
            )

    def _cancel_pending_reconnect_timers(self) -> None:
        for aid in list(self._reconnect_after_ids.values()):
            try:
                self.after_cancel(aid)
            except tk.TclError:
                pass
        self._reconnect_after_ids.clear()

    def _cancel_reconnect_timer_for_idx(self, idx: int) -> None:
        aid = self._reconnect_after_ids.pop(idx, None)
        if aid is not None:
            try:
                self.after_cancel(aid)
            except tk.TclError:
                pass

    def _sync_ctk_theme_colors(self, d: bool) -> None:
        """Atualiza fundos CTk/tk após mudar tema (transparent fica preso ao modo escuro)."""
        tok = get_theme_tokens(d)
        self._main_frame.configure(fg_color=tok.bg)
        for attr in (
            "_filter_outer",
            "_filter_bar",
            "_group_scroll",
            "_btn_scroll",
            "_banner_tunnel_frame",
            "_banner_ssh_frame",
            "_banner_tunnel_btn_row",
            "_status_row",
        ):
            w = getattr(self, attr, None)
            if w is not None:
                try:
                    w.configure(fg_color=tok.bg)
                except tk.TclError:
                    pass
        for attr in ("_tree_outer", "_log_frame"):
            w = getattr(self, attr, None)
            if w is not None:
                try:
                    w.configure(fg_color=tok.bg)
                except tk.TclError:
                    pass
        if getattr(self, "_tree_inner", None):
            self._tree_inner.configure(bg=tok.bg)
        if getattr(self, "_log_inner", None):
            self._log_inner.configure(bg=tok.log_bg)
        if getattr(self, "_tree_section_title", None):
            self._tree_section_title.configure(text_color=tok.fg)
        if getattr(self, "_log_section_title", None):
            self._log_section_title.configure(text_color=tok.fg)
        if getattr(self, "_status_label", None):
            self._status_label.configure(text_color=muted_text_color(d))
        if getattr(self, "_banner_tunnel_lbl", None):
            self._banner_tunnel_lbl.configure(text_color=muted_text_color(d))
        if getattr(self, "_banner_ssh_lbl", None):
            self._banner_ssh_lbl.configure(text_color=muted_text_color(d))
        for attr in ("_active_block", "_active_rows_scroll"):
            w = getattr(self, attr, None)
            if w is not None:
                try:
                    w.configure(fg_color=tok.bg)
                except tk.TclError:
                    pass
        if getattr(self, "_active_scroll_wrap", None):
            try:
                self._active_scroll_wrap.configure(bg=tok.bg)
            except tk.TclError:
                pass
        if getattr(self, "_active_title_lbl", None):
            self._active_title_lbl.configure(text_color=tok.fg)
        # ComboBoxes e checkbox da barra de ferramentas
        try:
            self.list_filter_combo.configure(
                fg_color=tok.secondary_btn_bg,
                button_color=tok.secondary_btn_bg,
                button_hover_color=tok.secondary_btn_active,
                text_color=tok.fg,
            )
            self.group_combo.configure(
                fg_color=tok.secondary_btn_bg,
                button_color=tok.secondary_btn_bg,
                button_hover_color=tok.secondary_btn_active,
                text_color=tok.fg,
            )
        except tk.TclError:
            pass
        for cb in getattr(self, "_theme_checkboxes", []):
            try:
                cb.configure(text_color=tok.fg)
            except tk.TclError:
                pass

    def _on_dark_toggle(self):
        d = self.dark_mode.get()
        if save_app_config(dark_mode=d):
            return  # erro ao gravar — mantém UI
        configure_ctk_appearance(d)
        apply_tnlx_theme(self, dark=d)
        update_header_colors(self._main_frame, d)
        self._sync_ctk_theme_colors(d)
        apply_tree_row_tags(self.tree, d)
        apply_log_tags(
            self.log_text,
            d,
            TAG_OK,
            TAG_ERRO,
            TAG_STOP,
            TAG_INFO,
        )
        _tok = get_theme_tokens(d)
        self.log_text.configure(
            bg=_tok.log_bg,
            fg=_tok.log_fg,
            insertbackground=_tok.log_fg,
        )
        self._populate_tree()
        self._last_running_sig = ()  # forçar barra de ativos a repintar com o novo tema
        self._update_status_counter()

    @staticmethod
    def _group_item_id(group: str) -> str:
        """iid estável para o nó-pai do grupo (evita colisões com índices numéricos)."""
        return "grp:" + group

    def _group_order_from_csv(self) -> List[str]:
        """Ordem dos grupos = primeira ocorrência no CSV (não ordenar alfabeticamente)."""
        seen: List[str] = []
        for t in self.tunnels:
            if t.group not in seen:
                seen.append(t.group)
        return seen

    @staticmethod
    def _tunnel_row_signature(t: Tunnel) -> Tuple[str, str, str, str, str]:
        return (
            (t.group or "").strip(),
            (t.service or "").strip(),
            (t.local_port or "").strip(),
            (t.remote_ip or "").strip(),
            (t.remote_port or "").strip(),
        )

    def _snapshot_running_tunnel_signatures(self) -> List[Tuple[str, str, str, str, str]]:
        return [self._tunnel_row_signature(t) for t in self.tunnels if t.is_running]

    def _restart_tunnels_matching_snapshot(
        self, snapshot: List[Tuple[str, str, str, str, str]]
    ) -> int:
        """Reinicia túneis que estavam ativos antes de um recarregar CSV / config."""
        if not snapshot:
            return 0
        self.append_log(
            "A reiniciar túneis que estavam ativos antes da operação…",
            TAG_INFO,
        )
        restarted = 0
        for sig in snapshot:
            matched = False
            for idx, tunnel in enumerate(self.tunnels):
                if self._tunnel_row_signature(tunnel) != sig:
                    continue
                matched = True
                ok, msg = tunnel.start()
                if ok:
                    restarted += 1
                    self._set_row_status_safe(idx, "● Ativo", "ativo")
                    self.append_log(
                        f"Túnel reiniciado: {tunnel.group}/{tunnel.service}  "
                        f"localhost:{tunnel.local_port} -> "
                        f"{tunnel.remote_ip}:{tunnel.remote_port}",
                        TAG_OK,
                    )
                else:
                    self._set_row_status_safe(idx, "✗ Erro ao reiniciar", "erro")
                    self.append_log(
                        f"Falha ao reiniciar {tunnel.group}/{tunnel.service}: {msg}",
                        TAG_ERRO,
                    )
                break
            if not matched:
                g, s, _, _, _ = sig
                self.append_log(
                    f"Túnel em execução anteriormente não encontrado no CSV: "
                    f"{g}/{s} (portas ou linha alteradas).",
                    TAG_INFO,
                )
        return restarted

    def _load_tunnels(self) -> Optional[str]:
        tunnels, err = load_tunnels_from_csv(
            self.csv_path,
            self.ssh_host,
            self.ssh_identity_file,
        )
        self.tunnels = tunnels
        return err

    @staticmethod
    def _suppress_startup_csv_error(err: str) -> bool:
        """Primeiro arranque sem CSV: não bloquear com messagebox."""
        low = err.lower()
        if "não encontrado" in low or "not found" in low or "no such file" in low:
            return True
        return False

    def _needs_ssh_banner(self) -> bool:
        """Aviso até host diferente do default e chave privada indicada."""
        host = (self.ssh_host or "").strip()
        key = (self.ssh_identity_file or "").strip()
        if host == SSH_HOST_DEFAULT:
            return True
        if not key:
            return True
        return False

    def _update_setup_banners(self) -> None:
        if not hasattr(self, "_banner_tunnel_frame"):
            return
        if len(self.tunnels) == 0:
            self._banner_tunnel_frame.pack(
                fill=tk.X, pady=(0, 6), before=self._after_banners_widget
            )
        else:
            self._banner_tunnel_frame.pack_forget()
        if self._needs_ssh_banner():
            self._banner_ssh_frame.pack(
                fill=tk.X, pady=(0, 6), before=self._after_banners_widget
            )
        else:
            self._banner_ssh_frame.pack_forget()

    def _open_import_json_window(self) -> None:
        def on_ok() -> None:
            self.reload_csv(silent=True)
            self.append_log(
                "Túneis importados a partir de JSON e CSV guardado.",
                TAG_OK,
            )

        ImportJsonWindow(self, self.csv_path, on_success=on_ok)

    # ------------------------------------------------------------------
    # Construção da interface
    # ------------------------------------------------------------------

    def _create_widgets(self) -> None:
        d = self.dark_mode.get()
        tok = get_theme_tokens(d)
        main_frame = ctk.CTkFrame(self, fg_color=tok.bg, corner_radius=0)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=14, pady=12)
        self._main_frame = main_frame

        self.header_var = tk.StringVar(value=self._header_text())
        build_header_row(
            main_frame,
            self.header_var,
            dark=d,
        )

        self._banner_tunnel_frame = ctk.CTkFrame(main_frame, fg_color=tok.bg)
        self._banner_tunnel_lbl = ctk.CTkLabel(
            self._banner_tunnel_frame,
            text=(
                "Ainda não há túneis. Cole um JSON com a lista de túneis ou edite o CSV à mão."
            ),
            text_color=muted_text_color(d),
            anchor="w",
            justify="left",
            wraplength=900,
        )
        self._banner_tunnel_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self._banner_tunnel_btn_row = ctk.CTkFrame(self._banner_tunnel_frame, fg_color=tok.bg)
        self._banner_tunnel_btn_row.pack(side=tk.RIGHT)
        bf = self._banner_tunnel_btn_row
        ctk.CTkButton(
            bf,
            text="Configurar túneis (JSON)",
            command=self._open_import_json_window,
            **primary_button_kwargs(),
        ).pack(side=tk.LEFT, padx=(0, 6))
        ctk.CTkButton(
            bf,
            text="Editar túneis (CSV)",
            command=self.open_tunnel_editor,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT)

        self._banner_ssh_frame = ctk.CTkFrame(main_frame, fg_color=tok.bg)
        self._banner_ssh_lbl = ctk.CTkLabel(
            self._banner_ssh_frame,
            text=(
                "Configure o host SSH e o ficheiro de chave privada antes de iniciar túneis."
            ),
            text_color=muted_text_color(d),
            anchor="w",
            justify="left",
            wraplength=900,
        )
        self._banner_ssh_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        ctk.CTkButton(
            self._banner_ssh_frame,
            text="Abrir configuração",
            command=self.open_settings,
            **primary_button_kwargs(),
        ).pack(side=tk.RIGHT)

        filter_outer = ctk.CTkFrame(main_frame, fg_color=tok.bg)
        self._filter_outer = filter_outer
        self._after_banners_widget = filter_outer
        filter_outer.pack(fill=tk.X, pady=(0, 6))

        filter_bar = ctk.CTkScrollableFrame(
            filter_outer,
            orientation="horizontal",
            height=42,
            fg_color=tok.bg,
        )
        self._filter_bar = filter_bar
        filter_bar.pack(fill=tk.X)

        self.filter_list_enabled = tk.BooleanVar(value=False)
        self.list_filter_var = tk.StringVar(value=FILTER_ALL_PLACEHOLDER)

        self._theme_checkboxes = []
        _fcb = ctk.CTkCheckBox(
            filter_bar,
            text="Só mostrar o grupo:",
            variable=self.filter_list_enabled,
            command=self._on_filter_toggle,
            text_color=tok.fg,
        )
        _fcb.pack(side=tk.LEFT, padx=(4, 8))
        self._theme_checkboxes.append(_fcb)

        self.list_filter_combo = ctk.CTkComboBox(
            filter_bar,
            values=[FILTER_ALL_PLACEHOLDER],
            variable=self.list_filter_var,
            width=140,
            state="disabled",
            command=lambda _v: self._on_filter_group_picked(),
        )
        self.list_filter_combo.pack(side=tk.LEFT, padx=(0, 6))

        ctk.CTkLabel(
            filter_bar,
            text="(desligado = ver STG, TST, PRD, etc.)",
            text_color=muted_text_color(d),
        ).pack(side=tk.LEFT, padx=(0, 8))

        _rcb = ctk.CTkCheckBox(
            filter_bar,
            text="Reconectar se cair (só GUI)",
            variable=self.reconnect_var,
            command=self._on_reconnect_toggle,
            text_color=tok.fg,
        )
        _rcb.pack(side=tk.LEFT, padx=(12, 0))
        self._theme_checkboxes.append(_rcb)

        tree_outer = ctk.CTkFrame(main_frame, fg_color=tok.bg, corner_radius=8)
        self._tree_outer = tree_outer
        tree_outer.pack(fill=tk.BOTH, expand=True)

        self._active_block = ctk.CTkFrame(tree_outer, fg_color=tok.bg)
        self._active_block.pack(fill=tk.X, padx=8, pady=(6, 2))
        self._active_title_lbl = ctk.CTkLabel(
            self._active_block,
            text="Túneis ativos",
            anchor="w",
            font=FONT_TITLE,
            text_color=tok.fg,
        )
        self._active_title_lbl.pack(anchor="w", padx=4, pady=(0, 4))
        # O CTkScrollableFrame tende a expandir em altura; um tk.Frame com altura
        # fixa + pack_propagate(False) força o tamanho configurável (px) a ser respeitado.
        self._active_scroll_wrap = tk.Frame(
            self._active_block,
            height=int(self._active_area_height_px),
            bg=tok.bg,
            highlightthickness=0,
        )
        self._active_scroll_wrap.pack(fill=tk.X, pady=(0, 4))
        self._active_scroll_wrap.pack_propagate(False)
        self._active_rows_scroll = ctk.CTkScrollableFrame(
            self._active_scroll_wrap,
            fg_color=tok.bg,
        )
        self._active_rows_scroll.pack(fill=tk.BOTH, expand=True)

        self._tree_section_title = ctk.CTkLabel(
            tree_outer,
            text="Todos os túneis  (Ctrl+clique para selecionar)",
            anchor="w",
            text_color=tok.fg,
        )
        self._tree_section_title.pack(anchor="w", padx=8, pady=(8, 4))

        tree_inner = tk.Frame(tree_outer, bg=tok.bg)
        self._tree_inner = tree_inner
        tree_inner.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 6))

        columns = ("grupo", "local", "remoto", "status")
        self.tree = ttk.Treeview(
            tree_inner,
            columns=columns,
            show="tree headings",
            selectmode="extended",
        )

        self.tree.heading("#0", text="Grupo / serviço", anchor=tk.W)
        self.tree.column("#0", width=200, anchor=tk.W, stretch=True)

        col_cfg = [
            ("grupo", "Grupo", 90, tk.CENTER),
            ("local", "Local", 150, tk.CENTER),
            ("remoto", "Remoto", 200, tk.CENTER),
            ("status", "Status", 100, tk.CENTER),
        ]
        for col, heading, width, anchor in col_cfg:
            self.tree.heading(col, text=heading, anchor=anchor)
            self.tree.column(col, width=width, anchor=anchor, stretch=(col == "remoto"))

        apply_tree_row_tags(self.tree, d)

        vsb = ttk.Scrollbar(tree_inner, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        # Scroll horizontal: janela estreita não esconde grupo/stop/start grupo
        group_scroll = ctk.CTkScrollableFrame(
            main_frame,
            orientation="horizontal",
            height=46,
            fg_color=tok.bg,
        )
        self._group_scroll = group_scroll
        group_scroll.pack(fill=tk.X, pady=(6, 0))

        ctk.CTkLabel(group_scroll, text="Grupo:", text_color=tok.fg).pack(
            side=tk.LEFT, padx=(4, 4), pady=4
        )

        self.group_var = tk.StringVar()
        self.group_combo = ctk.CTkComboBox(
            group_scroll,
            values=[],
            variable=self.group_var,
            width=120,
            state="readonly",
        )
        self.group_combo.pack(side=tk.LEFT, padx=(0, 6), pady=4)

        ctk.CTkButton(
            group_scroll,
            text="▶  start grupo",
            command=self.start_group,
            **primary_button_kwargs(),
        ).pack(side=tk.LEFT, padx=(0, 5), pady=4)

        ctk.CTkButton(
            group_scroll,
            text="■  stop grupo",
            command=self.stop_group,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=5, pady=4)

        btn_scroll = ctk.CTkScrollableFrame(
            main_frame,
            orientation="horizontal",
            height=46,
            fg_color=tok.bg,
        )
        self._btn_scroll = btn_scroll
        btn_scroll.pack(fill=tk.X, pady=(4, 0))

        ctk.CTkButton(
            btn_scroll,
            text="▶  start selecionados",
            command=self.start_selected,
            **primary_button_kwargs(),
        ).pack(side=tk.LEFT, padx=(4, 5))

        ctk.CTkButton(
            btn_scroll,
            text="■  stop selecionados",
            command=self.stop_selected,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=5)

        ctk.CTkButton(
            btn_scroll,
            text="■■ stop todos",
            command=self.stop_all,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=5)

        ctk.CTkButton(
            btn_scroll,
            text="📂 abrir CSV",
            command=self.open_csv_file,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=5)

        ctk.CTkButton(
            btn_scroll,
            text="⟳  recarregar csv",
            command=self.reload_csv,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=5)

        ctk.CTkButton(
            btn_scroll,
            text="✎  editar túneis",
            command=self.open_tunnel_editor,
            **primary_button_kwargs(),
        ).pack(side=tk.LEFT, padx=5)

        ctk.CTkButton(
            btn_scroll,
            text="⎘  importar JSON",
            command=self._open_import_json_window,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=5)

        ctk.CTkButton(
            btn_scroll,
            text="⚙  configuração",
            command=self.open_settings,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=5)

        _dcb = ctk.CTkCheckBox(
            btn_scroll,
            text="modo escuro",
            variable=self.dark_mode,
            command=self._on_dark_toggle,
            text_color=tok.fg,
        )
        _dcb.pack(side=tk.LEFT, padx=(12, 8))
        self._theme_checkboxes.append(_dcb)

        self.status_var = tk.StringVar(value="0 túneis ativos")
        status_row = ctk.CTkFrame(main_frame, fg_color=tok.bg)
        self._status_row = status_row
        status_row.pack(fill=tk.X, pady=(2, 0))
        self._status_label = ctk.CTkLabel(
            status_row,
            textvariable=self.status_var,
            text_color=muted_text_color(d),
            anchor="e",
        )
        self._status_label.pack(side=tk.RIGHT, padx=8)

        log_frame = ctk.CTkFrame(main_frame, fg_color=tok.bg, corner_radius=8)
        self._log_frame = log_frame
        log_frame.pack(fill=tk.BOTH, expand=False, pady=(5, 0))
        self._log_section_title = ctk.CTkLabel(
            log_frame,
            text="Log",
            anchor="w",
            text_color=tok.fg,
        )
        self._log_section_title.pack(anchor="w", padx=8, pady=(6, 4))

        log_inner = tk.Frame(log_frame, bg=tok.log_bg)
        self._log_inner = log_inner
        log_inner.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        self.log_text = tk.Text(
            log_inner,
            height=7,
            state="disabled",
            wrap="word",
            font=("Consolas", 9),
            relief="flat",
            highlightthickness=1,
            bg=tok.log_bg,
            fg=tok.log_fg,
        )
        log_vsb = ttk.Scrollbar(
            log_inner, orient=tk.VERTICAL, command=self.log_text.yview
        )
        self.log_text.configure(yscrollcommand=log_vsb.set)

        apply_log_tags(
            self.log_text,
            d,
            TAG_OK,
            TAG_ERRO,
            TAG_STOP,
            TAG_INFO,
        )

        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_vsb.pack(side=tk.RIGHT, fill=tk.Y)

    def _populate_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.tunnel_by_iid.clear()

        only_group = self._visible_filter_group()
        group_order = self._group_order_from_csv()

        for g in group_order:
            if only_group is not None and g != only_group:
                continue
            indices = [i for i, t in enumerate(self.tunnels) if t.group == g]
            if not indices:
                continue
            gid = self._group_item_id(g)
            n = len(indices)
            n_label = f"{n} túnel" if n == 1 else f"{n} túneis"
            self.tree.insert(
                "",
                tk.END,
                iid=gid,
                text=g,
                open=True,
                values=("", "", "", n_label),
                tags=("group_header",),
            )
            for idx in indices:
                tunnel = self.tunnels[idx]
                iid = str(idx)
                self.tree.insert(
                    gid,
                    tk.END,
                    iid=iid,
                    text=tunnel.service,
                    values=(
                        tunnel.group,
                        f"localhost:{tunnel.local_port}",
                        f"{tunnel.remote_ip}:{tunnel.remote_port}",
                        self._status_text_for_tunnel(idx),
                    ),
                    tags=(self._tag_for_tunnel_state(idx),),
                )
                self.tunnel_by_iid[iid] = tunnel

        groups = self._group_order_from_csv()
        self.group_combo.configure(values=groups or [])
        if groups and not self.group_var.get():
            self.group_combo.set(groups[0])

        if self.filter_list_enabled.get() and groups:
            self.list_filter_combo.configure(values=groups)
            cur = self.list_filter_var.get()
            if cur not in groups:
                self.list_filter_var.set(groups[0])

    def _status_text_for_tunnel(self, idx: int) -> str:
        t = self.tunnels[idx]
        if not t.is_running:
            return "● Inativo"
        return "● Ativo"

    def _tag_for_tunnel_state(self, idx: int) -> str:
        t = self.tunnels[idx]
        if t.is_running:
            return "ativo"
        return "inativo"

    def _set_row_status_safe(self, idx: int, status: str, tag: str):
        iid = str(idx)
        if iid in self.tunnel_by_iid:
            self._set_row_status(iid, status, tag)

    # ------------------------------------------------------------------
    # Log
    # ------------------------------------------------------------------

    def append_log(self, message: str, tag: str = TAG_INFO):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {message}\n"
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, line, tag)
        self.log_text.see(tk.END)
        self.log_text.configure(state="disabled")

    # ------------------------------------------------------------------
    # Status na Treeview
    # ------------------------------------------------------------------

    def _set_row_status(self, iid: str, status: str, tag: str):
        if iid not in self.tunnel_by_iid:
            return
        values = list(self.tree.item(iid, "values"))
        if len(values) >= 4:
            values[3] = status
        self.tree.item(iid, values=tuple(values), tags=(tag,))

    def _running_signature(self) -> tuple:
        return tuple(
            (i, self._tunnel_row_signature(t))
            for i, t in enumerate(self.tunnels)
            if t.is_running
        )

    def _update_status_counter(self):
        count = sum(1 for t in self.tunnels if t.is_running)
        self.status_var.set(f"{count} túnel(is) ativo(s)")
        self._update_window_title(count)
        sig = self._running_signature()
        if sig != self._last_running_sig:
            self._last_running_sig = sig
            self._refresh_active_tunnels_bar()

    def _refresh_active_tunnels_bar(self) -> None:
        scroll = getattr(self, "_active_rows_scroll", None)
        if scroll is None:
            return
        for ch in scroll.winfo_children():
            ch.destroy()
        d = self.dark_mode.get()
        tok = get_theme_tokens(d)
        running = [(i, t) for i, t in enumerate(self.tunnels) if t.is_running]
        if not running:
            ctk.CTkLabel(
                scroll,
                text="Nenhum túnel ativo.",
                text_color=muted_text_color(d),
                anchor="w",
            ).pack(anchor="w", padx=6, pady=4)
            return
        for idx, t in running:
            row = ctk.CTkFrame(
                scroll,
                fg_color=tok.secondary_btn_bg,
                corner_radius=6,
            )
            row.pack(fill=tk.X, pady=3, padx=2)
            line = (
                f"{t.group} / {t.service}   "
                f"localhost:{t.local_port} -> {t.remote_ip}:{t.remote_port}"
            )
            ctk.CTkLabel(
                row,
                text=line,
                anchor="w",
                text_color=tok.fg,
            ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8, pady=6)
            ctk.CTkButton(
                row,
                text="Parar",
                width=70,
                command=lambda i=idx: self._stop_tunnel_by_idx(i),
                **secondary_button_kwargs(d),
            ).pack(side=tk.RIGHT, padx=6, pady=4)

    def _stop_tunnel_by_idx(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.tunnels):
            return
        tunnel = self.tunnels[idx]
        if not tunnel.is_running:
            self._update_status_counter()
            return
        self.append_log(
            f"Encerrando (lista de ativos): {tunnel.group}/{tunnel.service}",
            TAG_STOP,
        )
        tunnel.stop()
        self._cancel_reconnect_timer_for_idx(idx)
        self._set_row_status_safe(idx, "● Inativo", "inativo")
        self._update_status_counter()

    def _apply_active_area_height(self) -> None:
        h = int(self._active_area_height_px)
        wrap = getattr(self, "_active_scroll_wrap", None)
        if wrap is not None:
            try:
                wrap.configure(height=h)
            except tk.TclError:
                pass
        sc = getattr(self, "_active_rows_scroll", None)
        if sc is not None:
            try:
                sc.configure(height=h)
            except tk.TclError:
                pass

    def _schedule_tunnel_watch(self):
        self._watch_after_id = self.after(2000, self._watch_tunnels)

    def _schedule_tunnel_reconnect(self, idx: int, attempt: int = 0) -> None:
        """Reconexão automática apenas na GUI; backoff exponencial até 60 s."""
        if not self.reconnect_var.get() or not self.winfo_exists():
            return
        if idx < 0 or idx >= len(self.tunnels):
            return
        tunnel = self.tunnels[idx]
        tunnel_id = id(tunnel)
        delay_ms = min(60_000, 2_000 * (2 ** min(attempt, 5)))

        if idx in self._reconnect_after_ids:
            try:
                self.after_cancel(self._reconnect_after_ids[idx])
            except Exception:
                pass

        def _fire() -> None:
            self._reconnect_after_ids.pop(idx, None)
            if not self.winfo_exists():
                return
            if idx >= len(self.tunnels) or id(self.tunnels[idx]) != tunnel_id:
                return
            self._reconnect_tunnel_attempt(idx, tunnel_id, attempt)

        aid = self.after(delay_ms, _fire)
        self._reconnect_after_ids[idx] = aid
        sec = max(1, delay_ms // 1000)
        self.append_log(
            f"Reconexão de {tunnel.group}/{tunnel.service} agendada daqui a ~{sec}s "
            f"(tentativa {attempt + 1})…",
            TAG_INFO,
        )

    def _reconnect_tunnel_attempt(
        self, idx: int, tunnel_id: int, attempt: int
    ) -> None:
        if not self.winfo_exists():
            return
        if idx >= len(self.tunnels) or id(self.tunnels[idx]) != tunnel_id:
            return
        tunnel = self.tunnels[idx]
        if tunnel.is_running:
            return
        if not self.reconnect_var.get():
            self._set_row_status_safe(idx, "● Inativo", "inativo")
            return

        self._set_row_status_safe(idx, "⏳ A reconectar…", "inativo")
        self.update_idletasks()
        ok, msg = tunnel.start()
        if ok:
            self._set_row_status_safe(idx, "● Ativo", "ativo")
            self.append_log(
                f"Túnel recuperado após queda: {tunnel.group}/{tunnel.service}  "
                f"localhost:{tunnel.local_port} -> {tunnel.remote_ip}:{tunnel.remote_port}",
                TAG_OK,
            )
            self._update_status_counter()
            return

        self._set_row_status_safe(idx, "✗ Reconexão falhou", "erro")
        self.append_log(
            f"Falha na reconexão de {tunnel.group}/{tunnel.service}: {msg}",
            TAG_ERRO,
        )
        self._update_status_counter()
        self._schedule_tunnel_reconnect(idx, attempt + 1)

    def _watch_tunnels(self):
        if not self.winfo_exists():
            return
        try:
            for idx, tunnel in enumerate(self.tunnels):
                if tunnel.sync_state():
                    if tunnel._user_requested_stop:
                        tunnel._user_requested_stop = False
                        self._set_row_status_safe(idx, "● Inativo", "inativo")
                        continue
                    detail = tunnel._last_stderr
                    if detail and len(detail) > 200:
                        detail = detail[:200] + "…"
                    extra = f" — {detail}" if detail else ""
                    self._set_row_status_safe(idx, "● Caído", "erro")
                    self.append_log(
                        f"Túnel encerrado (processo ssh terminou): "
                        f"{tunnel.group}/{tunnel.service}{extra}",
                        TAG_ERRO,
                    )
                    if self.reconnect_var.get():
                        self._schedule_tunnel_reconnect(idx, attempt=0)
            self._update_status_counter()
        finally:
            if self.winfo_exists():
                self._schedule_tunnel_watch()

    # ------------------------------------------------------------------
    # Ações
    # ------------------------------------------------------------------

    def open_tunnel_editor(self):
        TunnelEditorWindow(self, self.csv_path, on_saved=self._after_editor_saved)

    def _after_editor_saved(self):
        self.reload_csv(silent=True)

    def open_settings(self):
        SettingsWindow(self, on_saved=self._on_settings_saved)

    def _on_settings_saved(
        self, host: str, identity: Optional[str], active_tunnels_height_px: int
    ):
        self.ssh_host = host
        self.ssh_identity_file = identity
        self._active_area_height_px = normalize_gui_active_tunnels_height(
            active_tunnels_height_px
        )
        self._apply_active_area_height()
        self.header_var.set(self._header_text())
        self.append_log(
            "Configuração guardada. A recarregar lista de túneis…",
            TAG_INFO,
        )
        self.reload_csv(silent=True)

    def start_selected(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo(
                "Nenhum túnel selecionado",
                "Selecione pelo menos um túnel na tabela para iniciar.\n"
                "(Use Ctrl+clique para múltipla seleção)",
            )
            return

        started = 0
        for iid in selected:
            tunnel = self.tunnel_by_iid.get(iid)
            if tunnel is None:
                continue

            if tunnel.is_running:
                self.append_log(
                    f"[AVISO] {tunnel.group}/{tunnel.service} já está ativo, pulando.",
                    TAG_INFO,
                )
                continue

            self._set_row_status(iid, "⏳ Iniciando...", "inativo")
            self.update_idletasks()

            ok, msg = tunnel.start()
            if ok:
                started += 1
                self._set_row_status(iid, "● Ativo", "ativo")
                self.append_log(
                    f"Túnel iniciado: {tunnel.group}/{tunnel.service}  "
                    f"localhost:{tunnel.local_port} -> {tunnel.remote_ip}:{tunnel.remote_port}",
                    TAG_OK,
                )
            else:
                self._set_row_status(iid, "✗ Erro", "erro")
                self.append_log(
                    f"Falha ao iniciar {tunnel.group}/{tunnel.service}: {msg}",
                    TAG_ERRO,
                )

        self._update_status_counter()

        if started:
            messagebox.showinfo(
                "Túneis iniciados",
                f"{started} túnel(is) iniciado(s) com sucesso.\n"
                "Eles ficarão ativos enquanto este app estiver aberto.",
            )
        else:
            messagebox.showwarning(
                "Nenhum túnel iniciado",
                "Nenhum túnel foi iniciado com sucesso.\n"
                "Verifique o log abaixo para detalhes.",
            )

    def stop_selected(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo(
                "Nenhum túnel selecionado",
                "Selecione pelo menos um túnel na tabela para parar.",
            )
            return

        stopped = 0
        for iid in selected:
            tunnel = self.tunnel_by_iid.get(iid)
            if tunnel is None:
                continue

            if not tunnel.is_running:
                self.append_log(
                    f"[AVISO] {tunnel.group}/{tunnel.service} já está inativo, pulando.",
                    TAG_INFO,
                )
                continue

            self.append_log(
                f"Encerrando túnel: {tunnel.group}/{tunnel.service}",
                TAG_STOP,
            )
            tunnel.stop()
            try:
                self._cancel_reconnect_timer_for_idx(int(iid))
            except ValueError:
                pass
            self._set_row_status(iid, "● Inativo", "inativo")
            stopped += 1

        self._update_status_counter()

        if stopped:
            messagebox.showinfo(
                "Túneis parados",
                f"{stopped} túnel(is) parado(s) com sucesso.",
            )
        else:
            messagebox.showinfo(
                "Nenhum túnel ativo",
                "Os túneis selecionados já estão inativos.",
            )

    def start_group(self):
        group = self.group_var.get()
        if not group:
            messagebox.showinfo(
                "Grupo não selecionado",
                "Selecione um grupo no combobox antes de iniciar.",
            )
            return

        tunnels_in_group = [
            (idx, t)
            for idx, t in enumerate(self.tunnels)
            if t.group == group
        ]
        if not tunnels_in_group:
            messagebox.showinfo(
                "Grupo vazio",
                f"Nenhum túnel encontrado no grupo '{group}'.",
            )
            return

        self.append_log(
            f"Iniciando todos os túneis do grupo '{group}'...", TAG_INFO
        )

        started = 0
        for idx, tunnel in tunnels_in_group:
            if tunnel.is_running:
                self.append_log(
                    f"[AVISO] {tunnel.group}/{tunnel.service} já está ativo, pulando.",
                    TAG_INFO,
                )
                continue

            self._set_row_status_safe(idx, "⏳ Iniciando...", "inativo")
            self.update_idletasks()

            ok, msg = tunnel.start()
            if ok:
                started += 1
                self._set_row_status_safe(idx, "● Ativo", "ativo")
                self.append_log(
                    f"Túnel iniciado: {tunnel.group}/{tunnel.service}  "
                    f"localhost:{tunnel.local_port} -> {tunnel.remote_ip}:{tunnel.remote_port}",
                    TAG_OK,
                )
            else:
                self._set_row_status_safe(idx, "✗ Erro", "erro")
                self.append_log(
                    f"Falha ao iniciar {tunnel.group}/{tunnel.service}: {msg}",
                    TAG_ERRO,
                )

        self._update_status_counter()

        if started:
            messagebox.showinfo(
                "Grupo iniciado",
                f"{started} túnel(is) do grupo '{group}' iniciado(s) com sucesso.\n"
                "Eles ficarão ativos enquanto este app estiver aberto.",
            )
        else:
            messagebox.showwarning(
                "Nenhum túnel iniciado",
                f"Nenhum túnel do grupo '{group}' foi iniciado com sucesso.\n"
                "Verifique o log abaixo para detalhes.",
            )

    def stop_group(self):
        group = self.group_var.get()
        if not group:
            messagebox.showinfo(
                "Grupo não selecionado",
                "Selecione um grupo no combobox antes de parar.",
            )
            return

        tunnels_in_group = [
            (idx, t)
            for idx, t in enumerate(self.tunnels)
            if t.group == group
        ]

        stopped = 0
        for idx, tunnel in tunnels_in_group:
            if tunnel.is_running:
                self.append_log(
                    f"Encerrando túnel: {tunnel.group}/{tunnel.service}",
                    TAG_STOP,
                )
                tunnel.stop()
                self._cancel_reconnect_timer_for_idx(idx)
                self._set_row_status_safe(idx, "● Inativo", "inativo")
                stopped += 1

        self._update_status_counter()

        if stopped:
            messagebox.showinfo(
                "Grupo parado",
                f"{stopped} túnel(is) do grupo '{group}' parado(s) com sucesso.",
            )
        else:
            messagebox.showinfo(
                "Nenhum ativo",
                f"Não há túneis ativos no grupo '{group}' no momento.",
            )

    def stop_all(self):
        any_running = any(t.is_running for t in self.tunnels)

        for idx, tunnel in enumerate(self.tunnels):
            if tunnel.is_running:
                self.append_log(
                    f"Encerrando túnel: {tunnel.group}/{tunnel.service}",
                    TAG_STOP,
                )
            tunnel.stop()
            self._cancel_reconnect_timer_for_idx(idx)
            self._set_row_status_safe(idx, "● Inativo", "inativo")

        self._update_status_counter()

        if any_running:
            messagebox.showinfo("Túneis parados", "Todos os túneis foram parados.")
        else:
            messagebox.showinfo("Nenhum ativo", "Não há túneis ativos no momento.")

    def reload_csv(self, silent: bool = False):
        self.append_log("Recarregando CSV e parando túneis atuais...", TAG_INFO)
        self._cancel_pending_reconnect_timers()
        snapshot = self._snapshot_running_tunnel_signatures()
        n_prev = len(snapshot)
        if n_prev:
            self.append_log(
                f"A parar {n_prev} túnel(is) antes de recarregar o ficheiro…",
                TAG_INFO,
            )

        for idx, tunnel in enumerate(self.tunnels):
            if tunnel.is_running:
                tunnel.stop()
            self._cancel_reconnect_timer_for_idx(idx)

        err = self._load_tunnels()
        self._populate_tree()
        restarted = 0
        if not err:
            restarted = self._restart_tunnels_matching_snapshot(snapshot)
        self._update_status_counter()

        self.header_var.set(self._header_text())
        self._update_setup_banners()

        if err:
            messagebox.showerror("Erro ao carregar CSV", err)
            self.append_log(f"Erro ao recarregar CSV: {err}", TAG_ERRO)
            return

        self.append_log(
            f"CSV recarregado — {len(self.tunnels)} túnel(is) carregado(s).", TAG_INFO
        )
        if not silent:
            body = (
                f"Arquivo de túneis recarregado com sucesso.\n"
                f"{len(self.tunnels)} túnel(is) disponível(is)."
            )
            if restarted:
                body += f"\n\n{restarted} túnel(is) ativo(s) anteriormente foram reiniciados."
            messagebox.showinfo("CSV recarregado", body)

    def on_close(self):
        if self._watch_after_id is not None:
            try:
                self.after_cancel(self._watch_after_id)
            except tk.TclError:
                pass
            self._watch_after_id = None
        self._cancel_pending_reconnect_timers()
        self.append_log("Fechando aplicação. Parando todos os túneis...", TAG_INFO)
        for tunnel in self.tunnels:
            tunnel.stop()
        self.destroy()


def main():
    """
    Uso:
      python -m tnlx
        - usa data/tuneis.csv; host/chave em data/app_config.json (se existir)

      python -m tnlx caminho/para/tuneis.csv outro_host_ssh
    """
    from tnlx.infrastructure.profile_store import resolve_startup_ssh

    argv_csv = sys.argv[1] if len(sys.argv) > 1 else None
    argv_host = sys.argv[2] if len(sys.argv) > 2 else None
    csv_path, ssh_host, ssh_identity = resolve_startup_ssh(argv_csv, argv_host)

    app = TunnelApp(csv_path, ssh_host, ssh_identity_file=ssh_identity)
    app.mainloop()


if __name__ == "__main__":
    main()
