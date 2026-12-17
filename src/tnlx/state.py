"""Runtime state inspection — match configured tunnels against running ssh processes.

Used by `tnlx status`, `tnlx up` (idempotency check) and `tnlx down`.
Pure functions are unit-testable without psutil; only `list_running_tunnels`
touches the OS.
"""

from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

import psutil

# Accepts "17017:192.0.2.2:27017", the glued "-L17017:...", an optional
# bind-address prefix ("127.0.0.1:17017:host:port"), and IPv6 hosts wrapped
# in brackets ("17017:[::1]:27017").
_FORWARD_RE = re.compile(
    r"^(?:(?P<bind>\[[0-9a-fA-F:]+\]|[\w.\-]+):)?"
    r"(?P<local>\d{1,5}):"
    r"(?P<host>\[[0-9a-fA-F:]+\]|[^:\s]+):"
    r"(?P<remote>\d{1,5})$"
)


def parse_ssh_forward_args(cmdline: Sequence[str]) -> List[dict]:
    """Extract -L local_port:remote_ip:remote_port mappings from an ssh command line.

    Returns an empty list for non-ssh processes or unparseable forwards.
    """
    if not cmdline:
        return []
    # The executable name (first token) must look like ssh.
    exe = cmdline[0].lower()
    exe_basename = exe.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if exe_basename not in ("ssh", "ssh.exe"):
        return []

    forwards: List[dict] = []
    i = 0
    while i < len(cmdline):
        tok = cmdline[i]
        value: Optional[str] = None
        if tok == "-L" and i + 1 < len(cmdline):
            value = cmdline[i + 1]
            i += 2
        elif tok.startswith("-L") and len(tok) > 2:
            value = tok[2:]
            i += 1
        else:
            i += 1
            continue

        m = _FORWARD_RE.match(value or "")
        if not m:
            continue
        host = m.group("host")
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]  # unwrap IPv6 literal
        forwards.append(
            {
                "local_port": int(m.group("local")),
                "remote_ip": host,
                "remote_port": int(m.group("remote")),
            }
        )
    return forwards


def match_against_config(
    configured: Sequence[dict], running: Sequence[dict]
) -> List[dict]:
    """Join configured tunnels with running ssh forwards by local_port.

    Each result item has the configured fields plus:
      - state: "up" if remote_ip+remote_port match,
               "conflict" if local_port matches but remote differs,
               "down" otherwise
      - pid: the matching/conflicting ssh process pid (or None)
    """
    out: List[dict] = []
    by_port: dict = {}
    for r in running:
        by_port.setdefault(int(r["local_port"]), []).append(r)

    for cfg in configured:
        try:
            local_port = int(cfg["local_port"])
        except (TypeError, ValueError):
            # Malformed row (hand-edited non-numeric port). Report as invalid
            # instead of crashing status/up/down/doctor.
            out.append({**cfg, "state": "invalid", "pid": None})
            continue
        runners = by_port.get(local_port, [])
        state_value = "down"
        pid: Optional[int] = None
        for r in runners:
            try:
                remote_match = (
                    r["remote_ip"] == cfg["remote_ip"]
                    and int(r["remote_port"]) == int(cfg["remote_port"])
                )
            except (TypeError, ValueError):
                remote_match = False
            if remote_match:
                state_value = "up"
                pid = r["pid"]
                break
        else:
            if runners:
                state_value = "conflict"
                pid = runners[0]["pid"]
        out.append({**cfg, "state": state_value, "pid": pid})
    return out


def parse_target(target: str) -> Tuple[str, Optional[str]]:
    """Parse 'GROUP' or 'GROUP/SERVICE' into (group, service|None).

    Whitespace is stripped from each segment. Raises ValueError for empty
    input or for targets with more than one '/' (which would be ambiguous).
    """
    if not target or not target.strip():
        raise ValueError("target must not be empty")
    parts = [p.strip() for p in target.split("/")]
    if len(parts) == 1:
        return parts[0], None
    if len(parts) == 2:
        if not parts[0] or not parts[1]:
            raise ValueError(f"invalid target: {target!r}")
        return parts[0], parts[1]
    raise ValueError(
        f"invalid target {target!r}: expected GROUP or GROUP/SERVICE"
    )


def _looks_like_ssh(proc: "psutil.Process") -> bool:
    """True when the process still looks like an ssh client. Guards against
    killing a recycled PID the OS has since handed to something else."""
    try:
        name = (proc.name() or "").lower()
    except (psutil.Error, OSError):
        name = ""
    if name.rsplit(".", 1)[0] == "ssh" or name in ("ssh", "ssh.exe"):
        return True
    try:
        cmdline = proc.cmdline() or []
    except (psutil.Error, OSError):
        cmdline = []
    if cmdline:
        base = cmdline[0].lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        return base in ("ssh", "ssh.exe")
    return False


def stop_tunnel_by_pid(pid: int, timeout: float = 3.0,
                       verify_ssh: bool = True) -> bool:
    """Terminate the ssh process at `pid`. Returns True if it exited.

    Uses psutil.Process.terminate() first; falls back to kill() if the
    process is still alive after `timeout` seconds. Returns False if the
    pid does not exist or cannot be controlled (permission denied).

    With verify_ssh (default) the process is re-checked to still be an ssh
    client immediately before terminate() — on Windows a PID can be recycled
    quickly, and we must never kill an unrelated process.
    """
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return False
    if verify_ssh and not _looks_like_ssh(proc):
        return False
    try:
        proc.terminate()
        try:
            proc.wait(timeout=timeout)
            return True
        except psutil.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=timeout)
                return True
            except psutil.TimeoutExpired:
                return False
    except psutil.NoSuchProcess:
        return True
    except psutil.AccessDenied:
        return False


def list_running_tunnels() -> List[dict]:
    """Enumerate live ssh processes and extract their -L forwards.

    Each entry: {pid, local_port, remote_ip, remote_port}. One ssh process
    with N -L flags produces N entries (all sharing the same pid).
    """
    out: List[dict] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cmdline = proc.info.get("cmdline") or []
            if not cmdline:
                continue
            forwards = parse_ssh_forward_args(cmdline)
            for fwd in forwards:
                out.append({"pid": proc.info["pid"], **fwd})
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return out
