"""Periodic tunnel-state watcher for `tnlx watch`.

Polls `state.list_running_tunnels()` on a configurable interval, joins with
the configured tunnels, and emits structured events when something changes.
Optionally POSTs each state-change event to a webhook (Slack incoming
webhook, Teams connector, custom HTTP endpoint).

Events emitted (one JSON object per line on stdout):
  {"event": "watch_started", "interval_seconds": 60, "tunnels": N, ...}
  {"event": "snapshot",      "tunnels": [...]}        # baseline + on demand
  {"event": "state_change",  "group": ..., "service": ..., "previous": ...,
                             "current": ..., "pid": ..., "timestamp": ...}
  {"event": "watch_stopped", "iterations": N}
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request

from tnlx import state
from tnlx.infrastructure.profile_store import load_app_config
from tnlx.constants import CSV_DEFAULT, SSH_HOST_DEFAULT
from tnlx.infrastructure.csv_catalog import default_local_overlay_path, load_tunnels_layered, load_tunnels_from_csv


# Indirection so tests can monkeypatch urlopen at module level.
def _urlopen(req, timeout: Optional[float] = None):
    from urllib.request import urlopen as _real_urlopen
    return _real_urlopen(req, timeout=timeout)


Key = Tuple[str, str]
StateMap = Dict[Key, Dict[str, Any]]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def snapshot_states(
    csv_path: str, group: Optional[str] = None
) -> StateMap:
    """Take a single snapshot of (configured ∪ running) keyed by (group, service)."""
    cfg = load_app_config()
    ssh_host = cfg.get("ssh_host") or SSH_HOST_DEFAULT
    identity = (cfg.get("ssh_identity_file") or "").strip() or None

    local_overlay = default_local_overlay_path(csv_path)
    if local_overlay.exists():
        tunnels, _ = load_tunnels_layered(
            csv_path, str(local_overlay), ssh_host, identity
        )
    else:
        tunnels, _ = load_tunnels_from_csv(csv_path, ssh_host, identity)

    configured = [
        {
            "group": t.group, "service": t.service,
            "local_port": int(t.local_port),
            "remote_ip": t.remote_ip,
            "remote_port": int(t.remote_port),
        }
        for t in tunnels
        if not group or t.group == group
    ]
    joined = state.match_against_config(configured, state.list_running_tunnels())
    return {(it["group"], it["service"]): it for it in joined}


def diff_states(prev: StateMap, curr: StateMap) -> List[dict]:
    """Return state_change events for keys present in BOTH snapshots whose state differs.

    Keys that appeared in `curr` but not `prev` are baseline and don't fire
    (the consumer already saw them in the initial snapshot). Keys removed
    between snapshots are CSV-config changes and also don't fire.
    """
    events: List[dict] = []
    for key, current in curr.items():
        if key not in prev:
            continue
        previous = prev[key]
        if previous["state"] == current["state"]:
            continue
        events.append({
            "event": "state_change",
            "group": key[0],
            "service": key[1],
            "previous": previous["state"],
            "current": current["state"],
            "pid": current.get("pid"),
            "local_port": current.get("local_port"),
            "timestamp": _now_iso(),
        })
    return events


def post_to_webhook(url: str, payload: dict, timeout: float = 5.0) -> bool:
    """POST `payload` as JSON to `url`. Returns True on 2xx, False otherwise.

    Only http/https URLs are attempted — anything else (file://, gopher://, …)
    is refused so a stray webhook config can't turn into a local-scheme SSRF.
    """
    if urlparse(url).scheme.lower() not in ("http", "https"):
        return False
    body = json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            return 200 <= int(status) < 300
    except (HTTPError, URLError, OSError, ValueError):
        return False


def run_watch(
    csv_path: str,
    interval: int = 60,
    webhook: Optional[str] = None,
    *,
    once: bool = False,
    iterations: Optional[int] = None,
    group: Optional[str] = None,
    on_event: Optional[Callable[[dict], None]] = None,
) -> dict:
    """Main loop.

    `once=True` runs exactly one snapshot iteration (no diff). `iterations=N`
    runs N iterations and exits (useful for tests). Otherwise loops until
    KeyboardInterrupt. `on_event` is invoked for every emitted event — pass
    a callback to capture events (tests) or write them to stdout.
    """
    on_event = on_event or (lambda _e: None)
    initial = snapshot_states(csv_path, group=group)
    on_event({
        "event": "watch_started",
        "interval_seconds": interval,
        "tunnels": len(initial),
        "webhook": webhook,
        "group_filter": group,
        "timestamp": _now_iso(),
    })
    on_event({
        "event": "snapshot",
        "tunnels": list(initial.values()),
        "timestamp": _now_iso(),
    })
    if webhook and urlparse(webhook).scheme.lower() != "https":
        on_event({
            "event": "webhook_insecure",
            "message": ("webhook is not https; internal tunnel topology "
                        "(IPs, ports, services) is sent in cleartext"),
            "webhook": webhook,
            "timestamp": _now_iso(),
        })

    if once:
        on_event({"event": "watch_stopped", "iterations": 1})
        return {"iterations": 1, "stopped_by": "once"}

    prev = initial
    count = 1
    stopped_by = "interrupt"
    target = iterations  # may be None for unbounded
    try:
        while target is None or count < target:
            time.sleep(interval)
            curr = snapshot_states(csv_path, group=group)
            for ev in diff_states(prev, curr):
                on_event(ev)
                if webhook:
                    post_to_webhook(webhook, ev)
            prev = curr
            count += 1
            if target is not None and count >= target:
                stopped_by = "iterations"
                break
    except KeyboardInterrupt:
        stopped_by = "interrupt"

    on_event({"event": "watch_stopped", "iterations": count})
    return {"iterations": count, "stopped_by": stopped_by}
