"""Parse de JSON para linhas de túnel (CSV). Chaves PT ou sinónimos EN."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from tnlx.domain.catalog import validate_tunnel_row

# Chaves canónicas (CSV)
_KEYS = ("grupo", "servico", "porta_local", "ip_remoto", "porta_remota")

# Sinónimos em inglês → chave interna
_ALIASES: Dict[str, str] = {
    "group": "grupo",
    "service": "servico",
    "local_port": "porta_local",
    "remote_ip": "ip_remoto",
    "remote_port": "porta_remota",
}

_PT_LOWER = {k.lower(): k for k in _KEYS}


def _normalize_key(name: str) -> Optional[str]:
    n = name.strip().lower()
    if n in _ALIASES:
        return _ALIASES[n]
    if n in _PT_LOWER:
        return _PT_LOWER[n]
    return None


def _item_to_row(obj: Any, index: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not isinstance(obj, dict):
        return None, f"Elemento {index}: esperado um objeto JSON, obtido {type(obj).__name__}."
    raw: Dict[str, Any] = {}
    for k, v in obj.items():
        if not isinstance(k, str):
            continue
        canon = _normalize_key(k)
        if canon is None:
            continue
        raw[canon] = "" if v is None else str(v).strip()
    row: Dict[str, Any] = {k: raw.get(k, "") for k in _KEYS}
    err = validate_tunnel_row(row)
    if err:
        return None, f"Elemento {index}: {err}"
    return row, None


def parse_tunnels_json(text: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Interpreta JSON (array de objetos) e devolve linhas de túnel válidas.
    Retorna (lista, None) ou ([], mensagem de erro).
    """
    text = (text or "").strip()
    if not text:
        return [], "Cole um JSON (array de objetos)."

    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return [], f"JSON inválido: {e}"

    if isinstance(data, dict):
        # Aceitar um único objeto como [obj]
        data = [data]

    if not isinstance(data, list):
        return [], "O JSON tem de ser um array de túneis ou um único objeto."

    if len(data) == 0:
        return [], "O array está vazio; adicione pelo menos um túnel."

    rows: List[Dict[str, Any]] = []
    for i, item in enumerate(data, start=1):
        row, err = _item_to_row(item, i)
        if err:
            return [], err
        assert row is not None
        rows.append(row)

    return rows, None
