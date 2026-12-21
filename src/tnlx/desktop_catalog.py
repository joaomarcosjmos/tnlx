"""Read-only, session-local view of the existing TN-LX profile."""

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from tnlx.app_config import read_profile
from tnlx.csv_io import (
    default_local_overlay_path,
    load_document_rows,
    merge_overlay_rows,
    validate_tunnel_row,
)
from tnlx.domain.tunnels import tunnel_key

key = tunnel_key


class RequestError(Exception):
    """Only stable error codes cross the desktop boundary."""


@dataclass(frozen=True)
class Catalog:
    profile: Path
    source: Path
    cfg: dict
    rows: list
    overlay: bool
    revision: str
    dark: bool


def read_catalog(profile: Path, selected: Path | None, *, allow_missing: bool = False) -> Catalog:
    config = profile / "app_config.json"
    try:
        cfg = read_profile(config, strict=True)
        dark = cfg["dark_mode"] if config.exists() else True
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        raise RequestError("profile") from exc
    source = selected or (
        Path(cfg["csv_path"]).expanduser() if cfg["csv_path"] else profile / "tuneis.csv"
    )
    if not source.is_absolute():
        raise RequestError("relative")
    missing = not source.exists()
    if missing and not allow_missing:
        raise RequestError("missing")
    overlay = default_local_overlay_path(str(source))
    digest = hashlib.sha256()
    for path in (config, source, overlay):
        digest.update(hashlib.sha256(path.read_bytes()).digest() if path.is_file() else bytes(32))
    shared, err = load_document_rows(str(source))
    local, err2 = load_document_rows(str(overlay))
    if err or err2 or (not missing and not source.is_file()):
        raise RequestError("read")
    rows = []
    for item in merge_overlay_rows(shared, local):
        if item["grupo"].startswith("#"):
            continue
        try:
            invalid = bool(validate_tunnel_row(item))
        except (ValueError, TypeError):
            invalid = True
        rows.append(
            dict(
                group=item["grupo"],
                service=item["servico"],
                local_port=item["porta_local"],
                remote_ip=item["ip_remoto"],
                remote_port=item["porta_remota"],
                origin="local" if item in local else "shared",
                invalid=invalid,
            )
        )
    counts = Counter(map(key, rows))
    for row in rows:
        row["invalid"] |= counts[key(row)] > 1
    signature = json.dumps([str(profile), str(source), cfg, rows], sort_keys=True).encode()
    return Catalog(
        profile,
        source,
        cfg,
        rows,
        overlay.is_file(),
        hashlib.sha256(signature + digest.digest()).hexdigest(),
        dark,
    )
