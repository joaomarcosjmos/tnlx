"""Adapt tunnel operations and browser actions to the Desktop contract."""

import hashlib
import re
import webbrowser

from tnlx import doctor
from tnlx.infrastructure.profile_store import resolve_ssh_host
from tnlx.application.tunnels import observe, operation_state, start_tunnel, stop_tunnel
from tnlx.application.catalog import RequestError, key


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
    if op == "up":
        return start_tunnel(
            row,
            source=catalog.source,
            configured=catalog.rows,
            config=catalog.cfg,
            retry=retry,
            remember=remember,
        )
    if op == "down":
        return stop_tunnel(
            row, source=catalog.source, configured=catalog.rows, expected=expected
        )
    if op == "check":
        status = operation_state(row, catalog.rows)
        if status in ("invalid", "conflict", "unknown"):
            return "skipped", status
        return check(row["local_port"])
    raise ValueError("Invalid tunnel operation")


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
