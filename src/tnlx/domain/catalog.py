"""Validation and overlay rules for tunnel catalogs."""

from typing import Any

from tnlx.domain.errors import require

FIELDS = ("group", "service", "local_port", "remote_ip", "remote_port")
PT = ("grupo", "servico", "porta_local", "ip_remoto", "porta_remota")


def merge_overlay_rows(
    shared: list[dict[str, Any]], local: list[dict[str, Any]]
) -> list[dict[str, Any]]:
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
    out: list[dict[str, Any]] = []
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


def validate_tunnel_row(r: dict[str, Any]) -> str | None:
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


def validate(values):
    require(
        len(values) == 5
        and all(isinstance(s, str) and not any(x in s for x in ("\r", "\n", "\0")) for s in values)
    )
    fields = tuple(x.strip() for x in values)
    require(
        not fields[0].startswith("#")
        and not validate_tunnel_row(dict(zip(PT, fields, strict=False))),
        "invalid_row",
    )
    return fields
