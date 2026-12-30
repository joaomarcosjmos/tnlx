"""Persist SSH host settings and private key references."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from tnlx.constants import (
    CSV_DEFAULT,
    DATA_DIR,
    GUI_ACTIVE_TUNNELS_AREA_HEIGHT_DEFAULT,
    GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX,
    GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN,
    SSH_HOST_DEFAULT,
)

CONFIG_PATH = DATA_DIR / "app_config.json"


def normalize_gui_active_tunnels_height(value: Any) -> int:
    """Return the height of the active tunnel list in pixels."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return GUI_ACTIVE_TUNNELS_AREA_HEIGHT_DEFAULT
    return max(
        GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN,
        min(GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX, n),
    )


def default_config() -> Dict[str, Any]:
    return {
        "ssh_host": SSH_HOST_DEFAULT,
        "ssh_identity_file": "",
        "ssh_agent": False,
        "csv_path": "",
        "dark_mode": False,
        "gui_auto_reconnect": True,
        "gui_active_tunnels_height_px": GUI_ACTIVE_TUNNELS_AREA_HEIGHT_DEFAULT,
        # Optional per-group jump host: {"PRD": "jump-prod", ...}. A group with
        # no entry uses the global ssh_host (the historical single-host behaviour).
        "jump_hosts": {},
    }


def load_app_config() -> Dict[str, Any]:
    return read_profile(CONFIG_PATH)


def read_profile(
    path: Path, *, strict: bool = False, preserve_extra: bool = False
) -> Dict[str, Any]:
    """Read a selected profile without redirecting the application's global paths."""
    out = default_config()
    if not path.exists():
        return out
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("Invalid profile")
        for field in ("shared_csv_url", "webhook_url", "default_group", "ssh_user"):
            if isinstance(data.get(field), str):
                out[field] = data[field]
        for field in ("ssh_agent", "pause_on_blur", "autoreload", "auto_check", "confirm_delete", "show_latency"):
            if isinstance(data.get(field), bool):
                out[field] = data[field]
        if type(data.get("refresh_interval")) is int and 1 <= data["refresh_interval"] <= 3600:
            out["refresh_interval"] = data["refresh_interval"]
        if isinstance(data.get("ssh_host"), str) and data["ssh_host"].strip():
            out["ssh_host"] = data["ssh_host"].strip()
        if isinstance(data.get("ssh_identity_file"), str):
            out["ssh_identity_file"] = data["ssh_identity_file"].strip()
        if isinstance(data.get("csv_path"), str):
            out["csv_path"] = data["csv_path"].strip()
        if isinstance(data.get("jump_hosts"), dict):
            out["jump_hosts"] = {
                str(k): str(v).strip()
                for k, v in data["jump_hosts"].items()
                if isinstance(v, str) and v.strip()
            }
        if "dark_mode" in data:
            out["dark_mode"] = bool(data["dark_mode"])
        if "gui_auto_reconnect" in data:
            out["gui_auto_reconnect"] = bool(data["gui_auto_reconnect"])
        if "gui_active_tunnels_height_px" in data:
            out["gui_active_tunnels_height_px"] = normalize_gui_active_tunnels_height(
                data["gui_active_tunnels_height_px"]
            )
        if preserve_extra:
            return {**data, **out}
    except (OSError, json.JSONDecodeError, ValueError, KeyError):
        if strict:
            raise
    return out


def save_app_config(
    ssh_host: Optional[str] = None,
    ssh_identity_file: Optional[str] = None,
    csv_path: Optional[str] = None,
    dark_mode: Optional[bool] = None,
    gui_auto_reconnect: Optional[bool] = None,
    gui_active_tunnels_height_px: Optional[int] = None,
) -> Optional[str]:
    """Merge settings into the existing profile and return any write error."""
    from tnlx.domain.errors import RequestError
    from tnlx.infrastructure import vault
    from tnlx.infrastructure.local_files import contents

    try:
        before = contents(CONFIG_PATH)
        cfg = read_profile(CONFIG_PATH, strict=True, preserve_extra=True)
        if ssh_host is not None:
            cfg["ssh_host"] = ssh_host.strip()
        if ssh_identity_file is not None:
            cfg["ssh_identity_file"] = ssh_identity_file.strip()
        if csv_path is not None:
            cfg["csv_path"] = csv_path.strip()
        if dark_mode is not None:
            cfg["dark_mode"] = bool(dark_mode)
        if gui_auto_reconnect is not None:
            cfg["gui_auto_reconnect"] = bool(gui_auto_reconnect)
        if gui_active_tunnels_height_px is not None:
            cfg["gui_active_tunnels_height_px"] = normalize_gui_active_tunnels_height(
                gui_active_tunnels_height_px
            )

        vault.save(CONFIG_PATH, before, json.dumps(cfg, indent=2, ensure_ascii=False).encode())
    except (RequestError, OSError, ValueError, OverflowError) as e:
        return str(e)
    return None


def resolve_startup_ssh(
    argv_csv: Optional[str],
    argv_host: Optional[str],
) -> Tuple[str, str, Optional[str]]:
    """Resolve the CSV path from command line arguments, saved preferences or the default, in that order."""
    cfg = load_app_config()
    saved_csv = (cfg.get("csv_path") or "").strip()
    if argv_csv:
        csv_path = argv_csv
    elif saved_csv:
        csv_path = saved_csv
    else:
        csv_path = CSV_DEFAULT
    host = argv_host if argv_host else (cfg.get("ssh_host") or SSH_HOST_DEFAULT)
    identity = (cfg.get("ssh_identity_file") or "").strip()
    identity_opt: Optional[str] = identity if identity else None
    return csv_path, host, identity_opt


def resolve_ssh_host(group: str, cfg: Optional[Dict[str, Any]] = None) -> str:
    """Jump host for a group: cfg['jump_hosts'][group] when set, otherwise the
    global ssh_host.

    Lets PRD/PP go through a different bastion without touching the CSV; a group
    with no entry keeps the historical single-host behaviour.
    """
    cfg = cfg if cfg is not None else load_app_config()
    jump = cfg.get("jump_hosts")
    if isinstance(jump, dict):
        specific = jump.get(group)
        if specific:
            return str(specific)
    return cfg.get("ssh_host") or SSH_HOST_DEFAULT
