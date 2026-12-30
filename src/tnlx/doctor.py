"""Diagnostic checks for tnlx — powers `tnlx doctor`.

Each check returns a `finding` dict with shape:
    {"severity": "ok|warn|error", "category": "ssh|key|config|port",
     "message": str, "fix"?: str}

The structure is intentionally flat so LLM consumers can iterate without
schema discovery. `run_checks()` aggregates everything into a single list.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from pathlib import Path
from typing import List, Optional

from tnlx import state
from tnlx.infrastructure.profile_store import load_app_config
from tnlx.constants import CSV_DEFAULT, SSH_HOST_DEFAULT
from tnlx.infrastructure.csv_catalog import load_tunnels_from_csv


def _finding(
    severity: str,
    category: str,
    message: str,
    fix: Optional[str] = None,
) -> dict:
    out = {"severity": severity, "category": category, "message": message}
    if fix:
        out["fix"] = fix
    return out


def check_ssh_binary() -> dict:
    if shutil.which("ssh"):
        return _finding("ok", "ssh", "ssh binary found on PATH")
    return _finding(
        "error",
        "ssh",
        "ssh binary not found on PATH",
        fix=(
            "Install the OpenSSH client. Windows: Settings -> Apps -> Optional "
            "Features -> Add 'OpenSSH Client'. Linux: apt install openssh-client."
        ),
    )


def check_ssh_host(host: str) -> dict:
    if not host:
        return _finding(
            "warn",
            "ssh",
            "no ssh_host configured in data/app_config.json",
            fix="Open the GUI settings or edit data/app_config.json directly.",
        )
    if host.startswith("-") or host.rsplit("@", 1)[-1].startswith("-") or any(
        c.isspace() or not c.isprintable() for c in host
    ):
        return _finding("error", "ssh", "invalid SSH host configuration")
    try:
        result = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3",
             "-o", "ClearAllForwardings=yes", "-o", "ForwardAgent=no",
             "-o", "StrictHostKeyChecking=yes", "-o", "PermitLocalCommand=no",
             "--", host, "true"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        if result.returncode == 0:
            return _finding("ok", "ssh", f"ssh host '{host}' reachable")
        stderr_lines = (result.stderr or "").strip().splitlines()
        last = stderr_lines[-1] if stderr_lines else "(no stderr)"
        return _finding(
            "error",
            "ssh",
            f"ssh host '{host}' unreachable: {last}",
            fix=f"Confirm VPN/network and try manually: ssh -o BatchMode=yes {host}",
        )
    except subprocess.TimeoutExpired:
        return _finding(
            "error",
            "ssh",
            f"ssh host '{host}' timed out (>8s)",
            fix="Check VPN/network. The bastion may be unreachable.",
        )
    except FileNotFoundError:
        return _finding("error", "ssh", "ssh binary missing while probing host")


_RISKY_ACL_TOKENS = (
    ("Authenticated Users", "authenticated users"),
    ("Authenticated Users", "s-1-5-11"),
    ("BUILTIN\\Users", "builtin\\users"),
    ("BUILTIN\\Users", "s-1-5-32-545"),
    ("Everyone", "everyone"),
    ("Everyone", "s-1-1-0"),
)


def _windows_acl_risky_principals(icacls_output: str) -> List[str]:
    """Principals in `icacls` output that leave a private key broadly readable
    (empty list = the ACL is safe)."""
    low = (icacls_output or "").lower()
    found: List[str] = []
    for label, needle in _RISKY_ACL_TOKENS:
        if needle in low and label not in found:
            found.append(label)
    return found


def _check_identity_file_windows(path: Path) -> List[dict]:
    """Run icacls and warn when the key is readable by broad principals — the
    exact 'bad permissions' failure OpenSSH raises on Windows."""
    try:
        result = subprocess.run(
            ["icacls", str(path)], capture_output=True, text=True, timeout=5)
        if result.returncode:
            return [_finding("warn", "key", "Could not verify key permissions.")]
        output = result.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return [_finding("warn", "key",
                         f"identity file present: {path} (could not run icacls)")]
    risky = _windows_acl_risky_principals(output)
    if risky:
        return [_finding(
            "warn", "key",
            f"identity file {path} is accessible to {', '.join(risky)}; "
            "OpenSSH may refuse it with 'bad permissions'",
            fix="Review key permissions with your OpenSSH administrator.")]
    return [_finding("ok", "key",
                     f"identity file {path} present with a restricted ACL")]


def check_identity_file(identity_path: Optional[str]) -> List[dict]:
    if not identity_path:
        return [
            _finding(
                "warn",
                "key",
                "no ssh_identity_file configured",
                fix=(
                    "If your ~/.ssh/config covers the host that's fine. "
                    "Otherwise set ssh_identity_file in data/app_config.json."
                ),
            )
        ]
    path = Path(identity_path).expanduser()
    if not path.is_file():
        return [
            _finding(
                "error",
                "key",
                f"identity file not found: {path}",
                fix="Update ssh_identity_file in data/app_config.json.",
            )
        ]
    if os.name == "nt":
        return _check_identity_file_windows(path)
    mode = path.stat().st_mode & 0o777
    if mode not in (0o400, 0o600):
        return [
            _finding(
                "warn",
                "key",
                f"identity file {path} has mode {oct(mode)}; ssh expects 0600",
                fix=f"chmod 600 {path}",
            )
        ]
    return [
        _finding(
            "ok",
            "key",
            f"identity file {path} present with mode {oct(mode)}",
        )
    ]


def check_csv(
    csv_path: str, ssh_host: str, identity_file: Optional[str] = None
) -> dict:
    tunnels, err = load_tunnels_from_csv(csv_path, ssh_host, identity_file)
    if err:
        return _finding(
            "error",
            "config",
            f"CSV parse error in {csv_path}: {err}",
            fix=f"Open {csv_path} and correct the offending row.",
        )
    if not tunnels:
        return _finding("warn", "config", f"no tunnels found in {csv_path}")
    return _finding(
        "ok", "config", f"{len(tunnels)} tunnel(s) parsed from {csv_path}"
    )


def check_csv_local_port_collisions(
    csv_path: str, ssh_host: str, identity_file: Optional[str] = None
) -> List[dict]:
    """Flag local ports mapped by more than one service in the CSV. Only one
    can bind at a time, so `up <group>` would silently leave the rest down."""
    tunnels, _ = load_tunnels_from_csv(csv_path, ssh_host, identity_file)
    by_port: dict = {}
    for t in tunnels:
        by_port.setdefault(str(t.local_port).strip(), []).append(
            f"{t.group}/{t.service}")
    findings: List[dict] = []
    for port, svcs in by_port.items():
        if len(svcs) > 1:
            findings.append(_finding(
                "warn", "config",
                f"local port {port} is mapped by {len(svcs)} services "
                f"({', '.join(svcs)}); only one can bind at a time",
                fix="Give each service a distinct local port in data/tuneis.csv."))
    if not findings:
        findings.append(_finding(
            "ok", "config", "no duplicate local ports in the CSV"))
    return findings


def _probe_port_locally(port: int, timeout: float = 0.3) -> bool:
    """True if something on 127.0.0.1 accepts a TCP connection on `port`."""
    try:
        with socket.socket() as s:
            s.settimeout(timeout)
            try:
                s.connect(("127.0.0.1", port))
                return True
            except (ConnectionRefusedError, socket.timeout, OSError):
                return False
    except OSError:
        return False


def check_port_conflicts(
    csv_path: str, ssh_host: str, identity_file: Optional[str] = None
) -> List[dict]:
    """Flag local ports already in use by a non-ssh listener."""
    tunnels, _ = load_tunnels_from_csv(csv_path, ssh_host, identity_file)
    if not tunnels:
        return []

    running_ports = {int(r["local_port"]) for r in state.list_running_tunnels()}
    findings: List[dict] = []
    seen: set = set()
    for t in tunnels:
        port = int(t.local_port)
        if port in seen:
            continue
        seen.add(port)
        if port in running_ports:
            # Already owned by some ssh tunnel — not a conflict for the doctor.
            continue
        if _probe_port_locally(port):
            findings.append(
                _finding(
                    "warn",
                    "port",
                    f"port {port} ({t.group}/{t.service}) is in use by a "
                    "non-ssh process",
                    fix=(
                        f"Identify the process holding {port} (e.g. "
                        f"`netstat -ano | findstr :{port}` on Windows, "
                        f"`lsof -i :{port}` on Unix) and stop it, or change "
                        "the local port in data/tuneis.csv."
                    ),
                )
            )
    if not findings:
        findings.append(
            _finding(
                "ok",
                "port",
                "no port conflicts detected on configured local ports",
            )
        )
    return findings


def run_checks(csv_path: Optional[str] = None, *, verify_host: bool = False) -> List[dict]:
    """Aggregate all diagnostic checks into one flat list of findings."""
    csv_path = csv_path or CSV_DEFAULT
    cfg = load_app_config()
    ssh_host = cfg.get("ssh_host") or SSH_HOST_DEFAULT
    identity_file = (cfg.get("ssh_identity_file") or "").strip() or None

    findings: List[dict] = []
    ssh_finding = check_ssh_binary()
    findings.append(ssh_finding)
    findings.extend(check_identity_file(identity_file))
    findings.append(check_csv(csv_path, ssh_host, identity_file))
    findings.extend(check_csv_local_port_collisions(csv_path, ssh_host, identity_file))
    if verify_host and ssh_finding["severity"] == "ok":
        findings.append(check_ssh_host(ssh_host))
    findings.extend(check_port_conflicts(csv_path, ssh_host, identity_file))
    return findings
