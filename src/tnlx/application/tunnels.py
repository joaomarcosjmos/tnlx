"""Coordinate tunnel state, startup and shutdown against live SSH sessions."""

import os
from pathlib import Path

import psutil

from tnlx import doctor, state
from tnlx.infrastructure.profile_store import resolve_ssh_host
from tnlx.domain.tunnels import tunnel_key
from tnlx.infrastructure import sessions
from tnlx.infrastructure.openssh import Tunnel


def _suggest_port(port, reserved):
    for offset in range(1, 129):
        candidate = 1024 + (max(port, 1023) + offset - 1024) % (65536 - 1024)
        if candidate not in reserved and not sessions.port_busy(candidate):
            reserved.add(candidate)
            return str(candidate)
    return None


def inspect_forwards(rows, *, running=None):
    """Match configured endpoints to a snapshot of live forwards."""
    if running is None:
        running = state.list_running_tunnels()
    return state.match_against_config(rows, running)


def observe(rows, source=None, *, configured=None):
    """Read live states and identities without changing a session.

    Rows must be normalized catalog entries, including their validation flag.
    A subset can be observed against the port reservations of the full catalog.
    """
    running = state.list_running_tunnels()
    live = inspect_forwards([r for r in rows if not r["invalid"]], running=running)
    by_key = {tunnel_key(row): row for row in live}
    by_port = {}
    for entry in rows if configured is None else configured:
        if not entry["invalid"]:
            by_port.setdefault(int(entry["local_port"]), []).append(entry)
    reserved = set(by_port) | {int(p["local_port"]) for p in running}
    seen = {}
    result = []
    for row in rows:
        flags = {}
        item = by_key.get(tunnel_key(row))
        status = "invalid" if not item else item["state"]
        if status == "up":
            matching = [p for p in running if p["local_port"] == int(row["local_port"])]
            if len(matching) != 1:
                status = "conflict"
            else:
                try:
                    proc = psutil.Process(item["pid"])
                    seen[tunnel_key(row)] = sessions.identity(proc)
                    if source is not None:
                        flags = sessions.describe(proc, source, row)
                except (psutil.Error, OSError):
                    status = "unknown"
        if status == "conflict":
            flags["port_issue"] = "ssh"
        elif status == "down":
            port = int(row["local_port"])
            peers = by_port[port]
            if sessions.port_busy(port):
                status = "conflict"
                flags["port_issue"] = "occupied"
            elif len(peers) > 1:
                status = "conflict"
                flags["port_issue"] = "duplicate"
                peer = next(p for p in peers if tunnel_key(p) != tunnel_key(row))
                flags["port_peer"] = " / ".join(tunnel_key(peer))
        if status == "conflict" and source is not None:
            suggestion = _suggest_port(int(row["local_port"]), reserved)
            if suggestion:
                flags["suggested_port"] = suggestion
        result.append({k: v for k, v in row.items() if k != "invalid"} | {"state": status} | flags)
    return result, seen


def operation_state(row, configured):
    """Check a single target against all configured reservations."""
    live, _ = observe([row], configured=configured)
    return live[0]["state"]


def _configured_tunnel(row, config):
    return Tunnel(
        *tunnel_key(row),
        str(row["local_port"]),
        row["remote_ip"],
        str(row["remote_port"]),
        resolve_ssh_host(row["group"], config),
        (config.get("ssh_identity_file") or "").strip() or None,
        ssh_agent=config.get("ssh_agent") is True,
    )


def start_tunnel(row, *, source, configured, config, retry=None, remember=None):
    """Start an available forward, or leave an already running session alone."""
    status = operation_state(row, configured)
    if status in ("invalid", "conflict", "unknown"):
        return "skipped", status
    if status == "up":
        return "noop", None
    tunnel = _configured_tunnel(row, config)
    host = tunnel.ssh_host
    identity_file = tunnel.ssh_identity_file
    if not host or host.startswith("-") or any(c.isspace() for c in host):
        return "failed", "host"
    if identity_file:
        path = Path(identity_file).expanduser()
        if not path.is_absolute() or not path.is_file() or not os.access(path, os.R_OK):
            return "failed", "identity"
    if doctor.check_ssh_binary()["severity"] != "ok":
        return "failed", "binary"
    ok, error, _ = sessions.start(tunnel, source, row, retry=retry, remember=remember)
    if ok:
        return "started", None
    if error in ("cancelled", "conflict"):
        return "skipped", error
    message = error.lower()
    for marker, reason in (
        ("identification has changed", "host_changed"),
        ("host key verification failed", "host_unverified"),
        ("bad permissions", "key_permissions"),
        ("unprotected private key file", "key_permissions"),
        ("invalid format", "key_format"),
        ("agent refused operation", "agent_refused"),
        ("too many authentication failures", "too_many_keys"),
        ("permission denied", "auth"),
    ):
        if marker in message:
            return "failed", reason
    return "failed", "ssh"


def stop_tunnel(row, *, source, configured, expected):
    """Stop only a session whose observed process identity still matches."""
    status = operation_state(row, configured)
    if status in ("invalid", "conflict", "unknown"):
        return "skipped", status
    action, reason = sessions.stop(source, row, expected, require_instance=True)
    return action, None if action == "noop" else reason


def start_batch(rows, *, source, config):
    """Start selected forwards in order using the terminal and MCP result contract."""
    by_key = {}
    for row in rows:
        by_key.setdefault(tunnel_key(row), row)
    results = []
    for live in inspect_forwards(rows):
        if live["state"] == "up":
            result = {k: live[k] for k in ("group", "service", "local_port")}
            results.append(dict(result, action="noop", reason="already_up", pid=live["pid"]))
        elif live["state"] == "conflict":
            result = {k: live[k] for k in ("group", "service", "local_port")}
            results.append(
                dict(result, error="port_in_use", port=live["local_port"], holder_pid=live["pid"])
            )
        else:
            row = by_key[tunnel_key(live)]
            result = {k: row[k] for k in ("group", "service", "local_port")}
            ok, error, pid = sessions.start(_configured_tunnel(row, config), source, row)
            results.append(
                dict(result, action="started", pid=pid)
                if ok
                else dict(result, action="failed", error=error)
            )
    return results


def stop_batch(rows, *, source):
    """Stop only forwards owned by the selected profile."""
    return [sessions.stop_result(source, item) for item in inspect_forwards(rows)]
