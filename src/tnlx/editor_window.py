"""Janela modal para editar o CSV de túneis (adicionar, alterar, eliminar)."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable, List, Optional, Union

import customtkinter as ctk

from tnlx.infrastructure.profile_store import load_app_config
from tnlx.branding import build_header_row
from tnlx.infrastructure.csv_catalog import load_document_rows, save_document_rows, validate_tunnel_row
from tnlx.ctk_theme import muted_text_color, primary_button_kwargs, secondary_button_kwargs
from tnlx.theme import apply_tnlx_theme, get_theme_tokens


class TunnelEditorWindow(ctk.CTkToplevel):
    def __init__(
        self,
        parent: Union[tk.Tk, ctk.CTk],
        csv_path: str,
        on_saved: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self.csv_path = csv_path
        self.on_saved = on_saved
        self.rows: List[dict[str, Any]] = []

        self.title("TN-LX · editar túneis")
        self.geometry("920x680")
        self.minsize(720, 520)
        self._theme_dark = bool(load_app_config().get("dark_mode", False))
        apply_tnlx_theme(self, dark=self._theme_dark)
        self.transient(parent)
        self.grab_set()

        self._field_vars = {
            "grupo": tk.StringVar(),
            "servico": tk.StringVar(),
            "porta_local": tk.StringVar(),
            "ip_remoto": tk.StringVar(),
            "porta_remota": tk.StringVar(),
        }
        self._prev_edit_idx: Optional[int] = None
        self._suppress_tree_select = False

        self._build_ui()
        self._load_file()
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

    def _build_ui(self) -> None:
        d = self._theme_dark
        tok = get_theme_tokens(d)
        main = ctk.CTkFrame(self, fg_color=tok.bg, corner_radius=0)
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self._subtitle = tk.StringVar(value=f"Ficheiro: {self.csv_path}")
        build_header_row(
            main,
            self._subtitle,
            title="editar túneis",
            dark=d,
        )

        ctk.CTkLabel(
            main,
            text=(
                "Edite os dados do túnel selecionado abaixo. Ao mudar de linha na lista, as alterações "
                "do formulário são aplicadas ao túnel que estava selecionado. Entre grupos diferentes "
                "aparece uma linha em branco (só para separar visualmente; não é selecionável)."
            ),
            wraplength=880,
            text_color=muted_text_color(d),
            anchor="w",
            justify="left",
        ).pack(anchor="w", pady=(0, 8))

        paned = ttk.PanedWindow(main, orient=tk.VERTICAL)
        self._paned = paned
        paned.pack(fill=tk.BOTH, expand=True)

        tree_outer = ctk.CTkFrame(paned, fg_color=tok.bg, corner_radius=8)
        paned.add(tree_outer, weight=2)
        ctk.CTkLabel(
            tree_outer,
            text="Lista de túneis",
            anchor="w",
            text_color=tok.fg,
        ).pack(anchor="w", padx=8, pady=(6, 4))

        tree_inner = tk.Frame(tree_outer, bg=tok.bg)
        tree_inner.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 6))

        cols = ("grupo", "servico", "pl", "remoto", "pr")
        self.tree = ttk.Treeview(
            tree_inner,
            columns=cols,
            show="headings",
            selectmode="browse",
            height=10,
        )
        headings = [
            ("grupo", "Grupo", 100),
            ("servico", "Nome", 150),
            ("pl", "Local", 80),
            ("remoto", "IP remoto", 130),
            ("pr", "Porta rem.", 80),
        ]
        for c, h, w in headings:
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, stretch=(c == "servico"))

        vsb = ttk.Scrollbar(tree_inner, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        _tok = get_theme_tokens(self._theme_dark)
        self.tree.tag_configure(
            "sep",
            background=_tok.tree_group,
            foreground=_tok.fg_muted,
        )

        self.tree.bind("<Button-1>", self._on_tree_button1, add=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        bottom = ctk.CTkFrame(paned, fg_color=tok.bg, corner_radius=8)
        paned.add(bottom, weight=1)
        try:
            paned.paneconfigure(bottom, minsize=320)
        except tk.TclError:
            pass

        ctk.CTkLabel(
            bottom,
            text="Dados do túnel selecionado",
            anchor="w",
            text_color=tok.fg,
        ).pack(anchor="w", padx=8, pady=(8, 4))

        grid = ctk.CTkFrame(bottom, fg_color="transparent")
        grid.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        labels = [
            ("grupo", "Grupo"),
            ("servico", "Nome (identificador)"),
            ("porta_local", "Porta local"),
            ("ip_remoto", "IP ou host remoto"),
            ("porta_remota", "Porta remota"),
        ]
        for i, (key, label) in enumerate(labels):
            ctk.CTkLabel(grid, text=f"{label}:", text_color=tok.fg).grid(
                row=i, column=0, sticky="nw", pady=2
            )
            ctk.CTkEntry(
                grid,
                textvariable=self._field_vars[key],
                width=420,
            ).grid(row=i, column=1, sticky="ew", pady=2)
        grid.columnconfigure(1, weight=1)

        btn_row = ctk.CTkFrame(bottom, fg_color="transparent")
        btn_row.pack(fill=tk.X, pady=(0, 6))

        ctk.CTkButton(
            btn_row,
            text="Aplicar",
            command=self._apply_fields,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=(0, 6))
        ctk.CTkButton(
            btn_row,
            text="Novo túnel",
            command=self._add_tunnel,
            **primary_button_kwargs(),
        ).pack(side=tk.LEFT, padx=6)
        ctk.CTkButton(
            btn_row,
            text="Remover",
            command=self._delete_line,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=6)

        btn_row2 = ctk.CTkFrame(bottom, fg_color="transparent")
        btn_row2.pack(fill=tk.X, padx=8, pady=(0, 8))

        ctk.CTkButton(
            btn_row2,
            text="Guardar e fechar",
            command=self._save,
            **primary_button_kwargs(),
        ).pack(side=tk.LEFT, padx=(0, 6))
        ctk.CTkButton(
            btn_row2,
            text="Cancelar",
            command=self._on_cancel,
            **secondary_button_kwargs(d),
        ).pack(side=tk.LEFT, padx=6)

        self.after(120, self._init_paned_sash)

    def _load_file(self):
        self.rows, err = load_document_rows(self.csv_path)
        if err:
            messagebox.showerror(
                "Erro ao ler CSV",
                f"Não foi possível ler o arquivo:\n{err}",
                parent=self,
            )
            self.rows = []
        if not self.rows:
            self.rows = [
                {
                    "grupo": "DEV",
                    "servico": "exemplo",
                    "porta_local": "8080",
                    "ip_remoto": "127.0.0.1",
                    "porta_remota": "8080",
                }
            ]
        self._refresh_tree()
        first_tunnel = self._first_tunnel_index()
        if first_tunnel is not None:
            iid = str(first_tunnel)
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.tree.see(iid)

    def _first_tunnel_index(self) -> Optional[int]:
        for i, r in enumerate(self.rows):
            if not r.get("_separator"):
                return i
        return None

    def _nearest_tunnel_index(self, idx: int) -> Optional[int]:
        """Túnel imediato acima; se não houver, o primeiro abaixo."""
        for j in range(idx - 1, -1, -1):
            if not self.rows[j].get("_separator"):
                return j
        for j in range(idx + 1, len(self.rows)):
            if not self.rows[j].get("_separator"):
                return j
        return None

    def _load_row_into_form(self, idx: int) -> None:
        if not (0 <= idx < len(self.rows)):
            return
        r = self.rows[idx]
        if r.get("_separator"):
            return
        for k in self._field_vars:
            self._field_vars[k].set(r.get(k, ""))

    def _row_to_values(self, r: dict[str, Any]):
        if r.get("_separator"):
            return ("", "", "", "", "")
        return (
            r.get("grupo", ""),
            r.get("servico", ""),
            r.get("porta_local", ""),
            r.get("ip_remoto", ""),
            r.get("porta_remota", ""),
        )

    def _refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        for idx, r in enumerate(self.rows):
            iid = str(idx)
            tags = ("sep",) if r.get("_separator") else ()
            self.tree.insert("", tk.END, iid=iid, values=self._row_to_values(r), tags=tags)

    def _stash_form_into_row(self, idx: int) -> None:
        """Copia o formulário para a linha em memória (ao mudar de seleção)."""
        if not (0 <= idx < len(self.rows)):
            return
        r = self.rows[idx]
        if r.get("_separator"):
            return
        for k in self._field_vars:
            r[k] = self._field_vars[k].get().strip()
        self.tree.item(str(idx), values=self._row_to_values(r))

    def _on_tree_button1(self, event: Any) -> Optional[str]:
        """Evita selecionar linhas separadoras ao clicar; passa o foco ao túnel vizinho."""
        rid = self.tree.identify_row(event.y)
        if not rid:
            return None
        idx = int(rid)
        if not (0 <= idx < len(self.rows)) or not self.rows[idx].get("_separator"):
            return None
        alt = self._nearest_tunnel_index(idx)
        self._suppress_tree_select = True
        try:
            if alt is not None:
                self.tree.selection_set(str(alt))
                self.tree.focus(str(alt))
                self.tree.see(str(alt))
                self._load_row_into_form(alt)
                self._prev_edit_idx = alt
            else:
                self.tree.selection_remove(self.tree.selection())
                self._prev_edit_idx = None
        finally:
            self._suppress_tree_select = False
        return "break"

    def _on_select(self, _event=None):
        if self._suppress_tree_select:
            return
        sel = self.tree.selection()
        if sel and self._prev_edit_idx is not None:
            new_idx = int(sel[0])
            if new_idx != self._prev_edit_idx:
                self._stash_form_into_row(self._prev_edit_idx)
        if not sel:
            self._prev_edit_idx = None
            return
        idx = int(sel[0])
        if 0 <= idx < len(self.rows) and self.rows[idx].get("_separator"):
            alt = self._nearest_tunnel_index(idx)
            self._suppress_tree_select = True
            try:
                if alt is not None:
                    self.tree.selection_set(str(alt))
                    self.tree.focus(str(alt))
                    self.tree.see(str(alt))
                else:
                    self.tree.selection_remove(sel)
                    self._prev_edit_idx = None
            finally:
                self._suppress_tree_select = False
            if alt is not None:
                self._load_row_into_form(alt)
                self._prev_edit_idx = alt
            return
        self._prev_edit_idx = idx
        self._load_row_into_form(idx)

    def _apply_fields(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(
                "Seleção",
                "Selecione uma linha na tabela.",
                parent=self,
            )
            return
        idx = int(sel[0])
        if not (0 <= idx < len(self.rows)):
            return
        r = self.rows[idx]
        if r.get("_separator"):
            return
        for k in self._field_vars:
            r[k] = self._field_vars[k].get().strip()
        err = validate_tunnel_row(r)
        if err:
            messagebox.showerror("Validação", err, parent=self)
            return
        self.tree.item(sel[0], values=self._row_to_values(r))

    def _add_tunnel(self):
        self.rows.append(
            {
                "grupo": "DEV",
                "servico": "novo",
                "porta_local": "8080",
                "ip_remoto": "127.0.0.1",
                "porta_remota": "8080",
            }
        )
        self._refresh_tree()
        last = str(len(self.rows) - 1)
        self.tree.selection_set(last)
        self.tree.see(last)
        self._on_select()

    def _init_paned_sash(self) -> None:
        """Menos altura na lista, mais espaço para o formulário e botões."""
        try:
            self.update_idletasks()
            h = max(self.winfo_height(), 520)
            # ~30% para a tabela; painel inferior tem minsize 320px
            self._paned.sashpos(0, min(int(h * 0.30), 280))
        except tk.TclError:
            pass

    def _delete_line(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(
                "Seleção",
                "Selecione uma linha para eliminar.",
                parent=self,
            )
            return
        idx = int(sel[0])
        if not (0 <= idx < len(self.rows)):
            return
        if not messagebox.askyesno(
            "Confirmar",
            "Eliminar esta linha?",
            parent=self,
        ):
            return
        del self.rows[idx]
        self._prev_edit_idx = None
        self._refresh_tree()
        children = self.tree.get_children()
        if not children:
            return
        pick_i = min(idx, len(children) - 1)
        for step in range(len(children)):
            cand = pick_i - step if step <= pick_i else pick_i + (step - pick_i)
            if 0 <= cand < len(self.rows):
                if not self.rows[cand].get("_separator"):
                    self.tree.selection_set(children[cand])
                    self.tree.see(children[cand])
                    self._on_select()
                    return
        ft = self._first_tunnel_index()
        if ft is not None:
            self.tree.selection_set(str(ft))
            self.tree.see(str(ft))
            self._on_select()

    def _save(self):
        sel = self.tree.selection()
        if sel:
            idx = int(sel[0])
            if (
                0 <= idx < len(self.rows)
                and not self.rows[idx].get("_separator")
            ):
                r = self.rows[idx]
                for k in self._field_vars:
                    r[k] = self._field_vars[k].get().strip()
                err = validate_tunnel_row(r)
                if err:
                    messagebox.showerror(
                        "Validação",
                        f"Dados do túnel selecionado: {err}",
                        parent=self,
                    )
                    return
                self.tree.item(sel[0], values=self._row_to_values(r))

        for i, r in enumerate(self.rows):
            if r.get("_separator"):
                continue
            err = validate_tunnel_row(r)
            if err:
                nm = (r.get("servico") or "").strip() or "sem nome"
                gr = (r.get("grupo") or "").strip() or "sem grupo"
                messagebox.showerror(
                    "Validação",
                    f"Túnel «{nm}» ({gr}): {err}",
                    parent=self,
                )
                return
        err_write = save_document_rows(self.csv_path, self.rows)
        if err_write:
            messagebox.showerror(
                "Erro ao guardar",
                err_write,
                parent=self,
            )
            return
        if self.on_saved:
            self.on_saved()
        messagebox.showinfo(
            "Guardado",
            "Lista de túneis guardada com sucesso.",
            parent=self,
        )
        self.grab_release()
        self.destroy()

    def _on_cancel(self):
        self.grab_release()
        self.destroy()
