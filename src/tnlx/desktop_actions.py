"""Reconcile against live SSH processes before each operation."""

import hashlib
import os
import re
import webbrowser
from pathlib import Path

import psutil

from tnlx import doctor, sessions, state
from tnlx.app_config import resolve_ssh_host
from tnlx.desktop_catalog import RequestError, key
from tnlx.tunnel import Tunnel


def suggest_port(port, reserved):
    for offset in range(1, 129):
        candidate = 1024 + (max(port, 1023) + offset - 1024) % (65536 - 1024)
        if candidate not in reserved and not sessions.port_busy(candidate):
            reserved.add(candidate)
            return str(candidate)
    return None


def observe(rows, source=None, *, configured=None):
    running = state.list_running_tunnels()
    live = state.match_against_config([r for r in rows if not r["invalid"]], running)
    by_key = {key(row): row for row in live}
    by_port = {}
    for entry in rows if configured is None else configured:
        if not entry["invalid"]:
            by_port.setdefault(int(entry["local_port"]), []).append(entry)
    reserved = set(by_port) | {int(p["local_port"]) for p in running}
    seen = {}
    result = []
    for row in rows:
        flags = {}
        item = by_key.get(key(row))
        status = "invalid" if not item else item["state"]
        if status == "up":
            matching = [p for p in running if p["local_port"] == int(row["local_port"])]
            if len(matching) != 1:
                status = "conflict"
            else:
                try:
                    proc = psutil.Process(item["pid"])
                    seen[key(row)] = sessions.identity(proc)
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
                peer = next(p for p in peers if key(p) != key(row))
                flags["port_peer"] = " / ".join(key(peer))
        if status == "conflict" and source is not None:
            suggestion = suggest_port(int(row["local_port"]), reserved)
            if suggestion:
                flags["suggested_port"] = suggestion
        result.append({k: v for k, v in row.items() if k != "invalid"} | {"state": status} | flags)
    return result, seen


def instance_id(identity):
    return hashlib.sha256(repr(identity).encode()).hexdigest()


def open_tunnel(catalog, req, seen):
    """Build the loopback URL from the current verified forward, never from a supplied URL."""
    target, scheme, path = req["target"], req["scheme"], req["path"]
    if (
        not isinstance(target, dict)
        or set(target) != {"group", "service"}
        or scheme not in ("http", "https")
        or not isinstance(path, str)
        or not re.fullmatch(r"/[A-Za-z0-9._~/-]{0,255}", path)
        or "//" in path
        or any(part in (".", "..") for part in path.split("/"))
    ):
        raise RequestError("invalid")
    name = key(target)
    expected = seen.get(name)
    if expected is None or req["instance"] != instance_id(expected):
        raise RequestError("stale")
    row = next((r for r in catalog.rows if key(r) == name and not r["invalid"]), None)
    if row is None:
        raise RequestError("stale")
    current, identities = observe([row], catalog.source, configured=catalog.rows)
    live = current[0]
    if (
        identities.get(name) != expected
        or live["state"] != "up"
        or any(live.get(flag) for flag in ("external", "starting", "unverified"))
    ):
        raise RequestError("stale")
    url = f"{scheme}://127.0.0.1:{int(row['local_port'])}{path}"
    try:
        if webbrowser.open(url, new=2):
            return {}
    except (OSError, webbrowser.Error):
        pass
    raise RequestError("browser")


def check(port):
    from tnlx.cli import _probe_tcp

    result = _probe_tcp("127.0.0.1", int(port), timeout=1.5)
    if result["state"] == "reachable":
        return "reachable", result["latency_ms"]
    return "failed", "tcp"


def operate(op, catalog, row, expected, *, retry=None, remember=None):
    live, _ = observe([row], configured=catalog.rows)
    status = live[0]["state"]
    if status in ("invalid", "conflict", "unknown"):
        return "skipped", status
    if op == "check":
        return check(row["local_port"])
    if op == "down":
        action, reason = sessions.stop(catalog.source, row, expected, require_instance=True)
        return action, None if action == "noop" else reason
    if op == "up" and status == "up":
        return "noop", None
    host = resolve_ssh_host(row["group"], catalog.cfg)
    identity_file = catalog.cfg.get("ssh_identity_file") or None
    if not host or host.startswith("-") or any(c.isspace() for c in host):
        return "failed", "host"
    tunnel = Tunnel(
        *key(row), row["local_port"], row["remote_ip"], row["remote_port"], host, identity_file,
        ssh_agent=catalog.cfg["ssh_agent"],
    )
    if identity_file:
        path = Path(identity_file).expanduser()
        if not path.is_absolute() or not path.is_file() or not os.access(path, os.R_OK):
            return "failed", "identity"
    if doctor.check_ssh_binary()["severity"] != "ok":
        return "failed", "binary"
    ok, error, _ = sessions.start(tunnel, catalog.source, row, retry=retry, remember=remember)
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


def diagnose(catalog):
    ports = [int(row["local_port"]) for row in catalog.rows if not row["invalid"]]
    identity_file = catalog.cfg.get("ssh_identity_file")
    return {
        "binary": doctor.check_ssh_binary()["severity"] == "ok",
        "identity": not identity_file
        or all(f["severity"] != "error" for f in doctor.check_identity_file(identity_file)),
        "host": all(resolve_ssh_host(row["group"], catalog.cfg) for row in catalog.rows),
        "csv": not any(row["invalid"] for row in catalog.rows),
        "ports": len(ports) == len(set(ports)),
    }
