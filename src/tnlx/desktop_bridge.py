"""Private, sequential JSON-lines protocol for the packaged desktop engine."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Semaphore

import psutil

from tnlx.app_config import resolve_ssh_host
from tnlx.constants import DATA_DIR
from tnlx.application.tunnels import observe
from tnlx.desktop_actions import diagnose, instance_id, open_tunnel, operate
from tnlx.desktop_catalog import RequestError, key, read_catalog
from tnlx.desktop_management import (
    Reconnect,
    apex,
    document,
    initialize,
    merge_preview,
    prepare,
    settings,
)

LIMIT = 1024 * 1024


class Session:
    def __init__(self, profile=DATA_DIR):
        self.profile = profile
        self.selected = None
        self.seen = {}
        self.revision = None
        self.draft = None
        self.reconnect = Reconnect()

    def request(self, req):
        try:
            if (
                not isinstance(req, dict)
                or req.get("v") != 1
                or not isinstance(req.get("id"), str)
                or not req["id"].strip()
            ):
                raise RequestError("invalid")
            return dict(ok=True, **self.dispatch(req))
        except RequestError as exc:
            return dict(ok=False, error=str(exc))
        except (ValueError, TypeError, KeyError):
            return dict(ok=False, error="invalid")
        except (OSError, psutil.Error):
            return dict(ok=False, error="unavailable")

    def dispatch(self, req):
        op = req["op"]
        if op == "version":
            import re
            from urllib.error import HTTPError
            from urllib.request import Request, urlopen

            url = "https://api.github.com/repos/joaomarcosjmos/tnlx/releases/latest"
            try:
                with urlopen(
                    Request(url, headers={"Accept": "application/vnd.github+json"}), timeout=6
                ) as response:
                    data = json.loads(response.read(256 * 1024))
                value = data.get("tag_name", "") if isinstance(data, dict) else ""
                if isinstance(value, str) and re.fullmatch(
                    r"v?[0-9]{1,6}(?:[.][0-9]{1,6}){2}", value
                ):
                    return {"version": value.removeprefix("v")}
            except HTTPError as exc:
                if exc.code == 404:
                    return {"version": None}
            except (OSError, ValueError):
                pass
            raise RequestError("network")
        if op == "releases":
            import webbrowser

            if not webbrowser.open("https://github.com/joaomarcosjmos/tnlx/releases"):
                raise RequestError("network")
            return {}
        if op == "hello":
            return {}
        profile, selected = self.profile, self.selected
        if op == "selectSource":
            path = Path(req["path"])
            if not path.is_absolute():
                raise RequestError("invalid")
            if req["kind"] == "profile" and path.is_dir():
                profile, selected = path, None
            elif req["kind"] == "csv" and path.suffix.lower() == ".csv" and path.is_file():
                selected = path
            else:
                raise RequestError("invalid")
        if op == "apex":
            return apex(req)
        if op == "initialize":
            if selected:
                raise RequestError("invalid")
            initialize(profile)
            op = "snapshot"
        catalog = read_catalog(profile, selected)
        if op == "commit":
            draft, self.draft = self.draft, None
            if draft is None:
                raise RequestError("stale")
            draft.commit(catalog, req["token"])
            return self.dispatch({"op": "snapshot"})
        if op in ("snapshot", "selectSource", "tick"):
            prefs = settings(catalog)
            if self.revision != catalog.revision or op == "selectSource":
                self.draft = None
                self.reconnect = Reconnect()
            if op == "tick" and req.get("revision") != catalog.revision and not prefs["autoreload"]:
                raise RequestError("stale")
            events = (
                self.reconnect.tick(catalog) if op == "tick" and prefs["gui_auto_reconnect"] else []
            )
            rows, seen = observe(catalog.rows, catalog.source)
            for row in rows:
                if key(row) in self.reconnect.pending and row["state"] == "down":
                    row["reconnecting"] = True
                # Reveal replacement to a pending confirmation without exposing a PID.
                if key(row) in seen:
                    row["instance"] = instance_id(seen[key(row)])
            self.profile, self.selected = profile, selected
            self.seen, self.revision = seen, catalog.revision
            return dict(
                revision=self.revision,
                rows=rows,
                source=catalog.source.name,
                overlay=catalog.overlay,
                dark=catalog.dark,
                profile=profile.name,
                settings=prefs,
                events=events,
            )
        if op == "doctor":
            return dict(checks=diagnose(catalog))
        if op not in (
            "up",
            "down",
            "check",
            "prepare",
            "export",
            "preferences",
            "document",
            "restart",
            "open_tunnel",
        ):
            raise RequestError("invalid")
        if req.get("revision") != catalog.revision or self.revision != catalog.revision:
            raise RequestError("stale")
        if op == "open_tunnel":
            return open_tunnel(catalog, req, self.seen)
        if op == "document":
            return dict(text=document(catalog, req["scope"]))
        if op == "preferences":
            from tnlx import ssh_auth

            return dict(
                ssh_host=catalog.cfg["ssh_host"],
                jump_hosts=catalog.cfg["jump_hosts"],
                ssh_agent=catalog.cfg["ssh_agent"],
                aliases=ssh_auth.aliases(),
                agent_status=ssh_auth.agent_status(),
            )
        if op == "prepare":
            self.draft = None
            if req["kind"] == "merge":
                self.draft, preview = merge_preview(catalog, req["payload"])
                return preview
            draft = prepare(catalog, req)
            self.draft = draft
            return dict(token=draft.token, file=draft.path.name, changes=draft.changes)
        if op == "export":
            from tnlx.cli import _render_skill_markdown

            return dict(text=_render_skill_markdown(catalog.rows))
        targets = req["targets"]
        if not isinstance(targets, list) or not targets:
            raise RequestError("invalid")
        index = {key(r): r for r in catalog.rows}
        unique = set()
        for target in targets:
            if not isinstance(target, dict) or set(target) != {"group", "service"}:
                raise RequestError("invalid")
            k = key(target)
            if (
                k not in index
                or k in unique
                or not all(isinstance(s, str) and s.strip() for s in k)
            ):
                raise RequestError("invalid")
            unique.add(k)
        limits = {resolve_ssh_host(k[0], catalog.cfg): Semaphore(2) for k in unique}

        def execute(target):
            k = key(target)
            with limits[resolve_ssh_host(k[0], catalog.cfg)]:
                return execute_one(k)

        def execute_one(k):
            tokens = []
            try:
                current = read_catalog(profile, selected)
                if current.revision != catalog.revision:
                    action, reason = "skipped", "stale"
                elif op == "restart":
                    action, reason = operate("down", current, index[k], self.seen.get(k))
                    if action == "stopped":
                        latest = read_catalog(profile, selected)
                        if latest.revision == current.revision:
                            action, reason = operate(
                                "up", latest, index[k], None, remember=tokens.append
                            )
                        else:
                            action, reason = "skipped", "stale"
                else:
                    action, reason = operate(
                        op, current, index[k], self.seen.get(k), remember=tokens.append
                    )
            except (OSError, ValueError, RuntimeError, psutil.Error, RequestError):
                action, reason = "failed", "unavailable"
            return action, reason, tokens

        results = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(execute, targets))
        for target, (action, reason, tokens) in zip(targets, outcomes, strict=True):
            k = key(target)
            self.reconnect.track(
                op, k, action, catalog.cfg["gui_auto_reconnect"], tokens[0] if tokens else None
            )
            if action == "reachable":
                results.append(dict(**target, action=action, reason=None, latency_ms=reason))
            else:
                results.append(dict(**target, action=action, reason=reason))
        return dict(results=results)


def serve(session, stream, out):
    while line := stream.readline(LIMIT + 1):
        request_id = ""
        try:
            if len(line) > LIMIT:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(LIMIT + 1)
                raise ValueError
            req = json.loads(line.decode("utf-8"))
            if isinstance(req, dict) and isinstance(req.get("id"), str):
                request_id = req["id"]
            answer = session.request(req)
        except (ValueError, RecursionError):
            answer = dict(ok=False, error="invalid")
        except Exception:
            # Never forward an exception containing a secret or a local path.
            answer = dict(ok=False, error="unavailable")
        payload = json.dumps(dict(v=1, id=request_id, **answer), ensure_ascii=False).encode("utf-8")
        if len(payload) >= LIMIT:
            payload = json.dumps(dict(v=1, id=request_id[:64], ok=False, error="limit")).encode()
        out.write(payload + b"\n")
        out.flush()


if __name__ == "__main__":
    serve(Session(), sys.stdin.buffer, sys.stdout.buffer)
