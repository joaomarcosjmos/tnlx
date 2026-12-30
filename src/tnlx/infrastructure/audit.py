"""Bounded local security events. Never persist arguments, paths or exception text."""

import json
import os
import sys
import threading
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

LOCK = threading.Lock()
LIMIT = 1024 * 1024
EVENTS = {
    "tunnel.start",
    "tunnel.stop",
    "profile.save",
    "catalog.save",
    "update.staged",
    "mcp.app_update",
    "mcp.config_apply",
    "mcp.tunnel_up",
    "mcp.tunnel_down",
    "mcp.app_check_update",
    "vault.migrate",
}


def directory():
    if sys.platform == "win32" and os.getenv("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "tnlx-programa" / "audit"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "TN-LX"
    return Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / "tnlx/audit"


def record(event, outcome):
    if event not in EVENTS or outcome not in ("ok", "failed", "denied", "skipped"):
        return
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "event": event,
        "outcome": outcome,
        "pid": os.getpid(),
    }
    try:
        with LOCK:
            folder = directory()
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = folder / "events.jsonl"
            if folder.is_symlink() or path.is_symlink():
                return
            if path.exists() and path.stat().st_size >= LIMIT:
                path.replace(folder / "events.1.jsonl")
            flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
            with os.fdopen(os.open(path, flags, 0o600), "a", encoding="utf8") as stream:
                stream.write(json.dumps(entry) + "\n")
    except OSError:
        # A full disk must not leave the caller uncertain about an already applied operation.
        return


def lifecycle(event):
    def decorate(fn):
        @wraps(fn)
        def run(*args, **kwargs):
            try:
                result = fn(*args, **kwargs)
            except Exception:
                record(event, "failed")
                raise
            action = result[0]
            outcome = "ok" if action in (True, "stopped") else "failed"
            if action in ("skipped", "noop"):
                outcome = "skipped"
            record(event, outcome)
            return result

        return run

    return decorate
