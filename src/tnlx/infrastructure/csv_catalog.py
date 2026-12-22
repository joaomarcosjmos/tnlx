"""Leitura e escrita do CSV de túneis (delimitador `;`)."""

from __future__ import annotations

import csv
import io
import os
import tempfile
from pathlib import Path
from typing import Any, List, Optional, Tuple

from tnlx.constants import CSV_HEADER_LINE
from tnlx.constants import FIELDNAMES as FIELDNAMES
from tnlx.domain.catalog import merge_overlay_rows, validate
from tnlx.domain.catalog import validate_tunnel_row as validate_tunnel_row
from tnlx.infrastructure.openssh import Tunnel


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


def line_for(fields, ending):
    out = io.StringIO()
    csv.writer(out, delimiter=";", lineterminator=ending).writerow(validate(fields))
    return out.getvalue()
