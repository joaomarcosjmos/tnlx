"""Leitura e escrita do CSV de túneis (delimitador `;`)."""

from __future__ import annotations

import csv
import os
import tempfile
from pathlib import Path
from typing import Any, List, Optional, Tuple

from tnlx.constants import CSV_HEADER_LINE, FIELDNAMES
from tnlx.tunnel import Tunnel


def normalize_tunnel_rows(tunnels: List[dict[str, Any]]) -> List[dict[str, Any]]:
    """
    Insere automaticamente uma linha separadora entre túneis cujo grupo muda.
    Preserva a ordem dos túneis; não altera campos dos túneis.
    """
    if not tunnels:
        return []
    out: List[dict[str, Any]] = []
    prev: Optional[str] = None
    for t in tunnels:
        if t.get("_separator"):
            continue
        g = (t.get("grupo") or "").strip()
        if prev is not None and g != prev:
            out.append({"_separator": True})
        out.append(t)
        prev = g
    return out


def _pad_row(parts: List[str]) -> List[str]:
    out = list(parts)
    while len(out) < 5:
        out.append("")
    return out[:5]


def load_document_rows(csv_path: str) -> Tuple[List[dict[str, Any]], Optional[str]]:
    """
    Lê o ficheiro (delimitador `;`), ignora o cabeçalho comentado.
    Linhas vazias no ficheiro são ignoradas na reconstrução; os separadores entre
    grupos são recalculados automaticamente.
    """
    path = Path(csv_path)
    if not path.exists():
        return [], None

    rows: List[dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, delimiter=";")
            for parts in reader:
                parts = _pad_row(parts)
                g0 = (parts[0] or "").strip()
                if g0.startswith("#") and "grupo" in g0.lower():
                    continue
                if all(not (parts[i] or "").strip() for i in range(5)):
                    rows.append({"_separator": True})
                    continue
                rows.append(
                    {
                        "grupo": (parts[0] or "").strip(),
                        "servico": (parts[1] or "").strip(),
                        "porta_local": (parts[2] or "").strip(),
                        "ip_remoto": (parts[3] or "").strip(),
                        "porta_remota": (parts[4] or "").strip(),
                    }
                )
    except Exception as e:
        return [], str(e)

    tunnels = [r for r in rows if not r.get("_separator")]
    return normalize_tunnel_rows(tunnels), None


def save_document_rows(csv_path: str, rows: List[dict[str, Any]]) -> Optional[str]:
    """Escreve o CSV com separadores entre grupos recalculados. Retorna erro ou None."""
    tunnels = [r for r in rows if not r.get("_separator")]
    rows = normalize_tunnel_rows(tunnels)
    path = Path(csv_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file in the same directory then atomically replace,
        # so an interrupted save never truncates the real CSV.
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                f.write(CSV_HEADER_LINE)
                writer = csv.writer(f, delimiter=";", lineterminator="\n")
                for r in rows:
                    if r.get("_separator"):
                        writer.writerow(["", "", "", "", ""])
                    else:
                        writer.writerow(
                            [
                                r.get("grupo", ""),
                                r.get("servico", ""),
                                r.get("porta_local", ""),
                                r.get("ip_remoto", ""),
                                r.get("porta_remota", ""),
                            ]
                        )
            os.replace(tmp_name, path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except Exception as e:
        return str(e)
    return None


def load_tunnels_from_csv(
    csv_path: str,
    ssh_host: str,
    ssh_identity_file: Optional[str] = None,
) -> Tuple[List[Tunnel], Optional[str]]:
    """
    Lê túneis utilizáveis (grupo preenchido, não comentário).
    Retorna (lista, mensagem de erro ou None).
    """
    path = Path(csv_path)
    if not path.exists():
        return [], f"Arquivo não encontrado:\n{path}"

    rows, err = load_document_rows(csv_path)
    if err:
        return [], err

    tunnels: List[Tunnel] = []
    for r in rows:
        if r.get("_separator"):
            continue
        grupo = (r.get("grupo") or "").strip()
        if not grupo or grupo.startswith("#"):
            continue
        tunnels.append(
            Tunnel(
                group=grupo,
                service=r.get("servico") or "",
                local_port=r.get("porta_local") or "",
                remote_ip=r.get("ip_remoto") or "",
                remote_port=r.get("porta_remota") or "",
                ssh_host=ssh_host,
                ssh_identity_file=ssh_identity_file,
            )
        )
    return tunnels, None


def merge_overlay_rows(
    shared: List[dict[str, Any]], local: List[dict[str, Any]]
) -> List[dict[str, Any]]:
    """Merge a per-user overlay into the shared rows by (group, service).

    Behaviour:
      - separators in either input are dropped (the caller renormalises later)
      - local rows matching a shared (group, service) replace the shared one,
        preserving the shared row's position in the result
      - local rows with a brand-new (group, service) are appended at the end

    Result is a flat list of tunnel rows (no separators) suitable for the
    rest of the csv_io pipeline.
    """
    shared_clean = [r for r in shared if not r.get("_separator")]
    local_clean = [r for r in local if not r.get("_separator")]
    if not local_clean:
        return shared_clean

    def key(r: dict[str, Any]) -> tuple[str, str]:
        return (
            (r.get("grupo") or "").strip(),
            (r.get("servico") or "").strip(),
        )

    local_by_key: dict[tuple[str, str], dict[str, Any]] = {
        key(r): r for r in local_clean
    }
    out: List[dict[str, Any]] = []
    consumed: set[tuple[str, str]] = set()
    for r in shared_clean:
        k = key(r)
        if k in local_by_key:
            out.append(local_by_key[k])
            consumed.add(k)
        else:
            out.append(r)
    for r in local_clean:
        if key(r) not in consumed:
            out.append(r)
    return out


def load_tunnels_layered(
    shared_path: str,
    local_path: Optional[str],
    ssh_host: str,
    ssh_identity_file: Optional[str] = None,
) -> Tuple[List[Tunnel], Optional[str]]:
    """Load shared + optional per-user overlay and return merged Tunnel list.

    If `local_path` is None, falsy, or refers to a non-existent file, this is
    equivalent to `load_tunnels_from_csv(shared_path, ...)`.
    """
    shared = Path(shared_path)
    if not shared.exists():
        return [], f"Arquivo não encontrado:\n{shared}"

    shared_rows, err = load_document_rows(shared_path)
    if err:
        return [], err

    local_rows: List[dict[str, Any]] = []
    if local_path:
        local = Path(local_path)
        if local.exists():
            local_rows, err = load_document_rows(local_path)
            if err:
                return [], f"overlay: {err}"

    merged = merge_overlay_rows(shared_rows, local_rows)
    tunnels: List[Tunnel] = []
    for r in merged:
        if r.get("_separator"):
            continue
        grupo = (r.get("grupo") or "").strip()
        if not grupo or grupo.startswith("#"):
            continue
        tunnels.append(
            Tunnel(
                group=grupo,
                service=r.get("servico") or "",
                local_port=r.get("porta_local") or "",
                remote_ip=r.get("ip_remoto") or "",
                remote_port=r.get("porta_remota") or "",
                ssh_host=ssh_host,
                ssh_identity_file=ssh_identity_file,
            )
        )
    return tunnels, None


def default_local_overlay_path(shared_path: str) -> Path:
    """Return the conventional overlay path for a given shared CSV.

    `data/tuneis.csv` -> `data/tuneis.local.csv`.
    """
    p = Path(shared_path)
    return p.with_name(p.stem + ".local" + p.suffix)


def validate_tunnel_row(r: dict[str, Any]) -> Optional[str]:
    """Valida uma linha de túnel (não separador). Retorna mensagem de erro ou None."""
    if r.get("_separator"):
        return None
    g = (r.get("grupo") or "").strip()
    s = (r.get("servico") or "").strip()
    pl = (r.get("porta_local") or "").strip()
    rip = (r.get("ip_remoto") or "").strip()
    pr = (r.get("porta_remota") or "").strip()
    if not g:
        return "Grupo é obrigatório."
    if not s:
        return "Serviço é obrigatório."
    if not pl:
        return "Porta local é obrigatória."
    if not rip:
        return "IP remoto é obrigatório."
    if not pr:
        return "Porta remota é obrigatória."
    for name, val in (("Porta local", pl), ("Porta remota", pr)):
        if not val.isdigit():
            return f"{name} deve ser numérica."
        n = int(val)
        if not (1 <= n <= 65535):
            return f"{name} deve estar entre 1 e 65535."
    if rip.startswith("-"):
        return "IP remoto não pode começar por '-' (evita injeção de opção ssh)."
    return None
