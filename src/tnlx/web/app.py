"""FastAPI app factory + endpoints for the tnlx local web UI."""

from __future__ import annotations

import json as _json
import re
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from tnlx import doctor, state
from tnlx.constants import CSV_DEFAULT, SSH_HOST_DEFAULT
from tnlx.infrastructure.csv_catalog import (
    default_local_overlay_path,
    load_document_rows,
    load_tunnels_from_csv,
    load_tunnels_layered,
    save_document_rows,
    validate_tunnel_row,
)
from tnlx.infrastructure.openssh import Tunnel
from tnlx.infrastructure.profile_store import load_app_config, resolve_ssh_host

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


# ---------------------------------------------------------------------------
# Shared helpers — same shape as cli.TunnelManager outputs.
# ---------------------------------------------------------------------------
def _load_tunnels(csv_path: str) -> List[dict]:
    cfg = load_app_config()
    ssh_host = cfg.get("ssh_host") or SSH_HOST_DEFAULT
    identity = (cfg.get("ssh_identity_file") or "").strip() or None
    overlay = default_local_overlay_path(csv_path)
    if overlay.exists():
        tunnels, _ = load_tunnels_layered(
            csv_path, str(overlay), ssh_host, identity
        )
    else:
        tunnels, _ = load_tunnels_from_csv(csv_path, ssh_host, identity)
    return [
        {
            "group": t.group, "service": t.service,
            "local_port": int(t.local_port),
            "remote_ip": t.remote_ip,
            "remote_port": int(t.remote_port),
        }
        for t in tunnels
    ]


def _joined_status(csv_path: str, group: Optional[str] = None) -> List[dict]:
    configured = _load_tunnels(csv_path)
    if group:
        configured = [c for c in configured if c["group"] == group]
    running = state.list_running_tunnels()
    joined = state.match_against_config(configured, running)
    # The status-table template renders `r.latency_ms` (only populated when
    # the user explicitly clicks "check"). Ensure the key exists so Jinja
    # doesn't choke on an undefined attribute during initial render.
    for item in joined:
        item.setdefault("latency_ms", None)
    return joined


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class TargetBody(BaseModel):
    target: str  # GROUP or GROUP/SERVICE


class TunnelBody(BaseModel):
    group: str
    service: str
    local_port: int
    remote_ip: str
    remote_port: int
    shared: bool = False  # write to shared CSV instead of local overlay


class ConfigPatch(BaseModel):
    refresh_interval: Optional[int] = None
    pause_on_blur: Optional[bool] = None
    bastion_host: Optional[str] = None
    ssh_user: Optional[str] = None
    identity_file: Optional[str] = None
    csv_path: Optional[str] = None
    autoreload: Optional[bool] = None
    default_group: Optional[str] = None
    confirm_delete: Optional[bool] = None
    auto_check: Optional[bool] = None
    show_latency: Optional[bool] = None


# ---------------------------------------------------------------------------
# CRUD helpers (write side)
# ---------------------------------------------------------------------------
def _target_csv_path(csv_path: str, shared: bool) -> Path:
    """Pick the file to write — shared CSV or the per-user overlay."""
    if shared:
        return Path(csv_path)
    return default_local_overlay_path(csv_path)


def _load_rows_or_empty(path: Path) -> List[dict]:
    if not path.exists():
        return []
    rows, _err = load_document_rows(str(path))
    return [r for r in rows if not r.get("_separator")]


def _row_from_body(body: TunnelBody) -> dict:
    return {
        "grupo": body.group,
        "servico": body.service,
        "porta_local": str(body.local_port),
        "ip_remoto": body.remote_ip,
        "porta_remota": str(body.remote_port),
    }


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------
def create_app(csv_path: Optional[str] = None) -> FastAPI:
    csv_path = csv_path or CSV_DEFAULT
    app = FastAPI(title="tnlx", docs_url=None, redoc_url=None)

    app.mount("/static", StaticFiles(directory=str(_TEMPLATES_DIR.parent / "static")), name="static")

    @app.get("/api/docs", include_in_schema=False, response_class=HTMLResponse)
    def local_docs():
        from html import escape

        schema = escape(_json.dumps(app.openapi(), indent=2))
        return f'<title>TN-LX API</title><a href="/openapi.json">OpenAPI JSON</a><pre>{schema}</pre>'

    @app.middleware("http")
    async def require_local_request(request: Request, call_next):
        hosts = request.headers.getlist("host")
        if (
            request.client is None
            or request.client.host not in ("127.0.0.1", "::1")
            or len(hosts) != 1
            or not re.fullmatch(r"(?:127[.]0[.]0[.]1|localhost|\[::1\])(?::[0-9]{1,5})?", hosts[0])
        ):
            return JSONResponse({"error": "local_only"}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origins = request.headers.getlist("origin")
            if origins not in ([], [f"http://{hosts[0]}"]):
                return JSONResponse({"error": "invalid_origin"}, status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))

    # Last probe result per (group, service), filled by POST /api/check and
    # surfaced in the status table on the next refresh.
    _latency_cache: Dict[tuple, dict] = {}

    def _status_with_latency(group: Optional[str] = None) -> List[dict]:
        joined = _joined_status(csv_path, group=group)
        for item in joined:
            cached = _latency_cache.get((item["group"], item["service"]))
            if cached and cached.get("latency_ms") is not None:
                item["latency_ms"] = cached["latency_ms"]
        return joined

    # ------------------------------------------------------------------- HTML
    def _settings_for_template() -> dict:
        """Merge app_config.json with safe defaults for the settings drawer."""
        cfg = load_app_config()
        return {
            "refresh_interval": cfg.get("refresh_interval", 5),
            "pause_on_blur": cfg.get("pause_on_blur", True),
            "bastion_host": cfg.get("ssh_host", ""),
            "ssh_user": cfg.get("ssh_user", ""),
            "identity_file": cfg.get("ssh_identity_file", ""),
            "autoreload": cfg.get("autoreload", False),
            "default_group": cfg.get("default_group", ""),
            "confirm_delete": cfg.get("confirm_delete", True),
            "auto_check": cfg.get("auto_check", False),
            "show_latency": cfg.get("show_latency", False),
        }

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        rows = _status_with_latency()
        groups = sorted({r["group"] for r in rows})
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "groups": groups,
                "rows": rows,
                "csv_path": csv_path,
                "settings": _settings_for_template(),
            },
        )

    @app.get("/partials/status-table", response_class=HTMLResponse)
    def partial_status_table(request: Request, group: Optional[str] = None):
        rows = _status_with_latency(group=group)
        return templates.TemplateResponse(
            request, "_status_table.html", {"rows": rows},
        )

    # ------------------------------------------------------------------- API
    @app.get("/api/list")
    def api_list(group: Optional[str] = None, service: Optional[str] = None):
        rows = _load_tunnels(csv_path)
        if group:
            rows = [r for r in rows if r["group"] == group]
        if service:
            rows = [r for r in rows if r["service"] == service]
        return rows

    @app.get("/api/status")
    def api_status(group: Optional[str] = None):
        return _joined_status(csv_path, group=group)

    @app.get("/api/which/{port}")
    def api_which(port: int):
        rows = _load_tunnels(csv_path)
        matches = [r for r in rows if r["local_port"] == port]
        if not matches:
            return JSONResponse(
                status_code=404,
                content={"error": "port_not_mapped", "port": port},
            )
        joined = state.match_against_config(matches, state.list_running_tunnels())
        return joined[0] if len(joined) == 1 else joined

    @app.get("/api/doctor")
    def api_doctor():
        return doctor.run_checks(csv_path)

    @app.post("/api/check")
    def api_check(body: TargetBody):
        """TCP-probe the local port of the target tunnel(s) and cache the
        latency so the next status refresh shows it."""
        from tnlx.cli import _probe_tcp
        try:
            group, service = state.parse_target(body.target)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        configured = _load_tunnels(csv_path)
        if service:
            configured = [c for c in configured
                          if c["group"] == group and c["service"] == service]
        else:
            configured = [c for c in configured if c["group"] == group]
        if not configured:
            raise HTTPException(
                status_code=404,
                detail={"error": "target_not_found", "target": body.target})
        results: List[dict] = []
        for c in configured:
            probe = _probe_tcp("127.0.0.1", c["local_port"])
            _latency_cache[(c["group"], c["service"])] = probe
            results.append({
                "group": c["group"], "service": c["service"],
                "local_port": c["local_port"], **probe})
        return results

    @app.post("/api/up")
    def api_up(body: TargetBody):
        try:
            group, service = state.parse_target(body.target)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        configured = _load_tunnels(csv_path)
        if service:
            configured = [c for c in configured
                          if c["group"] == group and c["service"] == service]
        else:
            configured = [c for c in configured if c["group"] == group]
        if not configured:
            raise HTTPException(
                status_code=404,
                detail={"error": "target_not_found", "target": body.target},
            )
        running = state.list_running_tunnels()
        joined = state.match_against_config(configured, running)
        cfg = load_app_config()
        identity = (cfg.get("ssh_identity_file") or "").strip() or None
        results: List[dict] = []
        for item in joined:
            base = {"group": item["group"], "service": item["service"],
                    "local_port": item["local_port"]}
            if item["state"] == "up":
                results.append({**base, "action": "noop",
                                "reason": "already_up", "pid": item["pid"]})
                continue
            if item["state"] == "conflict":
                results.append({**base, "error": "port_in_use",
                                "port": item["local_port"],
                                "holder_pid": item["pid"]})
                continue
            cfg_row = next(c for c in configured
                           if c["group"] == item["group"]
                           and c["service"] == item["service"])
            tunnel = Tunnel(
                group=cfg_row["group"], service=cfg_row["service"],
                local_port=str(cfg_row["local_port"]),
                remote_ip=cfg_row["remote_ip"],
                remote_port=str(cfg_row["remote_port"]),
                ssh_host=resolve_ssh_host(cfg_row["group"], cfg),
                ssh_identity_file=identity,
            )
            from tnlx.infrastructure import sessions
            ok, err, pid = sessions.start(tunnel, csv_path, cfg_row)
            if ok:
                results.append({**base, "action": "started", "pid": pid})
            else:
                results.append({**base, "action": "failed", "error": err})
        return results

    @app.post("/api/down")
    def api_down(body: TargetBody):
        try:
            group, service = state.parse_target(body.target)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        configured = _load_tunnels(csv_path)
        if service:
            configured = [c for c in configured
                          if c["group"] == group and c["service"] == service]
        else:
            configured = [c for c in configured if c["group"] == group]
        if not configured:
            raise HTTPException(
                status_code=404,
                detail={"error": "target_not_found", "target": body.target},
            )
        running = state.list_running_tunnels()
        joined = state.match_against_config(configured, running)
        from tnlx.infrastructure import sessions
        results = [sessions.stop_result(csv_path, item) for item in joined]
        return results

    # ------------------------------------------------------------ CRUD: tunnels
    @app.post("/api/tunnels", status_code=201)
    def api_tunnel_add(body: TunnelBody):
        """Add a new tunnel row. Writes to the per-user overlay by default,
        or to the shared CSV if `shared: true` is passed."""
        row = _row_from_body(body)
        err = validate_tunnel_row(row)
        if err:
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_row", "message": err},
            )
        for existing in _load_tunnels(csv_path):
            if (existing["group"] == body.group
                    and existing["service"] == body.service):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "duplicate",
                        "group": body.group, "service": body.service,
                    },
                )
        target = _target_csv_path(csv_path, body.shared)
        existing_rows = _load_rows_or_empty(target)
        save_err = save_document_rows(str(target), existing_rows + [row])
        if save_err:
            raise HTTPException(status_code=500,
                                detail={"error": "write_failed", "message": save_err})
        return {
            "action": "added", "group": body.group, "service": body.service,
            "file": str(target),
        }

    @app.put("/api/tunnels/{group}/{service}")
    def api_tunnel_update(group: str, service: str, body: TunnelBody):
        """Replace an existing tunnel row identified by group/service.

        The replacement may carry a different local_port/remote/etc. The
        identifying (group, service) on the URL must match the body to
        keep things explicit (prevents accidental rename — for that, do
        delete + add).
        """
        if (body.group, body.service) != (group, service):
            raise HTTPException(
                status_code=400,
                detail={"error": "identity_mismatch",
                        "message": "URL group/service must match body"},
            )
        new_row = _row_from_body(body)
        err = validate_tunnel_row(new_row)
        if err:
            raise HTTPException(status_code=400,
                                detail={"error": "invalid_row", "message": err})
        target = _target_csv_path(csv_path, body.shared)
        existing_rows = _load_rows_or_empty(target)
        replaced = False
        out: List[dict] = []
        for r in existing_rows:
            if (r.get("grupo"), r.get("servico")) == (group, service):
                out.append(new_row)
                replaced = True
            else:
                out.append(r)
        if not replaced:
            # Not in this file — append (covers the case where the row was
            # only in the shared CSV and the user edits via the overlay).
            out.append(new_row)
        save_err = save_document_rows(str(target), out)
        if save_err:
            raise HTTPException(status_code=500,
                                detail={"error": "write_failed", "message": save_err})
        return {"action": "updated", "group": group, "service": service,
                "file": str(target)}

    @app.delete("/api/tunnels/{group}/{service}")
    def api_tunnel_delete(group: str, service: str, shared: bool = False):
        target = _target_csv_path(csv_path, shared)
        if not target.exists():
            return {"action": "noop", "reason": "file_absent",
                    "file": str(target)}
        existing_rows = _load_rows_or_empty(target)
        out = [
            r for r in existing_rows
            if (r.get("grupo"), r.get("servico")) != (group, service)
        ]
        if len(out) == len(existing_rows):
            return {"action": "noop", "reason": "not_found",
                    "group": group, "service": service, "file": str(target)}
        save_err = save_document_rows(str(target), out)
        if save_err:
            raise HTTPException(status_code=500,
                                detail={"error": "write_failed", "message": save_err})
        return {"action": "deleted", "group": group, "service": service,
                "file": str(target)}

    # ------------------------------------------------------ Settings (PATCH)
    @app.patch("/api/config")
    def api_config_patch(body: ConfigPatch):
        """Merge non-null fields into app_config.json. Returns the new dict.

        The legacy `save_app_config()` only knows about six keys; we need
        to persist arbitrary settings (refresh_interval, default_group,
        confirm_delete, …) so we read/merge/write the JSON directly. We
        still go through the same CONFIG_PATH so the GUI sees changes.
        """
        # Re-resolve CONFIG_PATH lazily so tests that monkeypatch it on
        # tnlx.app_config get the new value (the import-time binding here
        # would otherwise pin the original path).
        from tnlx.domain.errors import RequestError
        from tnlx.infrastructure import profile_store as _app_cfg
        from tnlx.infrastructure import vault
        from tnlx.infrastructure.local_files import contents
        cfg_path = _app_cfg.CONFIG_PATH

        patch = body.model_dump(exclude_none=True)
        if "bastion_host" in patch:
            patch["ssh_host"] = patch.pop("bastion_host")
        if "identity_file" in patch:
            patch["ssh_identity_file"] = patch.pop("identity_file")
        if str(patch.get("ssh_host", "")).startswith("-"):
            raise HTTPException(
                status_code=400,
                detail={"error": "invalid_host",
                        "message": "ssh_host must not start with '-'"})
        try:
            before = contents(cfg_path)
            cfg = _app_cfg.read_profile(cfg_path, strict=True, preserve_extra=True)
            cfg.update(patch)
            vault.save(cfg_path, before, _json.dumps(cfg, indent=2, ensure_ascii=False).encode())
        except (RequestError, OSError, ValueError):
            raise HTTPException(
                status_code=500,
                detail={"error": "write_failed", "message": "Could not save settings."},
            ) from None
        return {k: v for k, v in load_app_config().items()
                if k not in ("webhook_url", "shared_csv_url")}

    @app.post("/api/down-all")
    def api_down_all():
        """Stop every tunnel listed in `state.list_running_tunnels()` that
        matches a row in this CSV. We deliberately do NOT touch ssh
        processes that aren't ours (e.g. an interactive ssh session)."""
        configured = _load_tunnels(csv_path)
        running = state.list_running_tunnels()
        joined = state.match_against_config(configured, running)
        from tnlx.infrastructure import sessions
        results = [sessions.stop_result(csv_path, item) for item in joined]
        results = [r for r in results if r["action"] != "noop"]
        return {"action": "down_all", "stopped": sum(r["action"] == "stopped" for r in results), "results": results}

    @app.post("/api/config/reload")
    def api_config_reload():
        """Force a fresh read of the CSV — useful after the user edits the
        file outside the UI. No-op for the in-process app because every
        endpoint re-reads the CSV anyway; here for client-driven trigger."""
        rows = _load_tunnels(csv_path)
        return {"action": "reloaded", "tunnels": len(rows), "file": csv_path}

    return app
