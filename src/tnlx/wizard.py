"""Interactive setup wizard for tnlx (used by `tnlx wizard`).

Aimed at humans during first-time setup or onboarding a new collaborator.
LLM agents should use the scriptable subcommands (`tnlx pull`, `tnlx add`)
instead — those work in non-interactive contexts.

The wizard:
  1. asks for ssh_host and (optional) ssh_identity_file,
  2. asks for an optional shared_csv_url (used by `tnlx pull`),
  3. offers a loop to add tunnels with on-the-fly validation,
  4. writes app_config.json + appends rows to the shared CSV.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from tnlx.infrastructure.csv_catalog import (
    load_document_rows,
    save_document_rows,
    validate_tunnel_row,
)


def _say(msg: str = "") -> None:
    """Write a human-facing line to stderr (stdout is reserved for JSON)."""
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()


def _app_config_path() -> Path:
    """Indirection so tests can redirect writes to tmp_path."""
    from tnlx.infrastructure.profile_store import CONFIG_PATH
    return CONFIG_PATH


def _prompt(question: str, default: Optional[str] = None) -> str:
    """Read a single answer with an optional default. Strips whitespace."""
    suffix = f" [{default}]" if default else ""
    sys.stderr.write(f"{question}{suffix}: ")
    sys.stderr.flush()
    answer = input().strip()
    if not answer and default is not None:
        return default
    return answer


def _prompt_yes_no(question: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        sys.stderr.write(f"{question} [{hint}]: ")
        sys.stderr.flush()
        raw = input().strip().lower()
        if not raw:
            return default
        if raw in ("y", "yes", "s", "sim"):
            return True
        if raw in ("n", "no", "nao", "não"):
            return False
        _say("  (please answer y or n)")


def _prompt_port(label: str) -> int:
    while True:
        raw = _prompt(label)
        if raw.isdigit() and 1 <= int(raw) <= 65535:
            return int(raw)
        _say(f"  port must be 1-65535, got {raw!r}")


def _prompt_remote() -> Tuple[str, int]:
    while True:
        raw = _prompt("remote endpoint (host:port)")
        if ":" not in raw:
            _say("  expected host:port")
            continue
        host, _, port = raw.rpartition(":")
        if host and port.isdigit() and 1 <= int(port) <= 65535:
            return host, int(port)
        _say("  invalid host:port")


def _collect_tunnel_rows() -> List[dict]:
    rows: List[dict] = []
    while True:
        _say(f"\n  Tunnel #{len(rows) + 1}:")
        group = _prompt("    group (e.g. DEV)")
        service = _prompt("    service (e.g. mongo)")
        local_port = _prompt_port("    local port")
        remote_ip, remote_port = _prompt_remote()
        row = {
            "grupo": group,
            "servico": service,
            "porta_local": str(local_port),
            "ip_remoto": remote_ip,
            "porta_remota": str(remote_port),
        }
        err = validate_tunnel_row(row)
        if err:
            _say(f"    rejected: {err}")
            continue
        rows.append(row)
        if not _prompt_yes_no("  add another?", default=False):
            break
    return rows


def run(csv_path: str, dry_run: bool = False) -> dict:
    """Drive the wizard end-to-end. Returns a JSON-friendly summary dict."""
    _say("=" * 60)
    _say(" tnlx setup wizard")
    _say("=" * 60)
    _say("Configures data/app_config.json (per-user settings) and lets you")
    _say("add tunnels to the shared CSV. Press Ctrl+C anytime to abort.\n")

    ssh_host = _prompt("ssh host (jump/bastion)", default="")
    ssh_identity = _prompt("ssh identity file (blank to use ~/.ssh/config)",
                           default="")
    shared_url = _prompt("shared CSV URL (blank to skip `tnlx pull` integration)",
                         default="")

    tunnels: List[dict] = []
    if _prompt_yes_no("\nAdd tunnels now?", default=True):
        tunnels = _collect_tunnel_rows()

    cfg = {
        "ssh_host": ssh_host,
        "ssh_identity_file": ssh_identity,
    }
    if shared_url:
        cfg["shared_csv_url"] = shared_url

    summary = {
        "action": "wizard_complete",
        "ssh_host": ssh_host,
        "ssh_identity_file": ssh_identity,
        "shared_csv_url": "configured" if shared_url else None,
        "tunnels_added": len(tunnels),
        "config_file": str(_app_config_path()),
        "csv_file": str(csv_path),
        "dry_run": dry_run,
    }
    if dry_run:
        return summary

    # Persist app config.
    cfg_path = _app_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    from tnlx.infrastructure import vault
    from tnlx.infrastructure.local_files import contents
    before = contents(cfg_path)
    if before is not None:
        try:
            existing = json.loads(before)
            if isinstance(existing, dict):
                existing.update(cfg)
                cfg = existing
            else:
                raise ValueError("Invalid profile")
        except json.JSONDecodeError:
            raise ValueError("Invalid profile") from None
    vault.save(cfg_path, before, json.dumps(cfg, indent=2).encode())

    # Append tunnels to the CSV (preserving the existing rows).
    if tunnels:
        existing_rows, err = (
            load_document_rows(csv_path) if Path(csv_path).exists() else ([], None)
        )
        if not err:
            existing_rows = [r for r in existing_rows if not r.get("_separator")]
            save_document_rows(csv_path, existing_rows + tunnels)

    return summary
