"""Local configuration tools for a single stdio MCP session."""

import os
import secrets
import shutil
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from tnlx import cli, state
from tnlx.application import catalog_management as management
from tnlx.application import profiles
from tnlx.application.catalog import Catalog, RequestError, key, read_catalog
from tnlx.application.catalog_management import Draft, require
from tnlx.constants import CSV_HEADER_LINE
from tnlx.infrastructure import audit, ssh_auth
from tnlx.infrastructure import profile_store as app_config
from tnlx.infrastructure.csv_catalog import default_local_overlay_path
from tnlx.infrastructure.enterprise import ENVIRONMENTS
from tnlx.interfaces.tunnel_commands import CommandResult

TTL = 300
LOCK = RLock()
Scope = Literal["local", "shared"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class SettingsPatch(Input):
    ssh_agent: bool | None = Field(None, description="Allow the local OpenSSH agent after approval. No agent forwarding.")
    ssh_host: str | None = Field(None, description="OpenSSH alias or user@host. Empty resets.")
    jump_hosts: dict[str, str] | None = Field(
        None, description="Merge by group, empty value removes one override, {} clears all."
    )
    ssh_identity_file: str | None = Field(
        None,
        description="Existing absolute local path or ~/.ssh/... only. Never send key material. Empty clears.",
    )
    csv_path: str | None = Field(
        None, description="Existing absolute CSV path, empty selects the default tuneis.csv."
    )
    shared_csv_url: str | None = Field(
        None, description="HTTP(S) source, empty clears. Do not send secrets."
    )
    webhook_url: str | None = Field(
        None, description="HTTP(S) destination for CLI watch events. Empty clears."
    )
    default_group: str | None = None
    dark_mode: bool | None = None
    gui_auto_reconnect: bool | None = None
    gui_active_tunnels_height_px: int | None = Field(None, ge=48, le=400)
    refresh_interval: int | None = Field(None, ge=1, le=3600)
    pause_on_blur: bool | None = None
    autoreload: bool | None = None
    ssh_user: str | None = Field(
        None, description="Legacy web preference. For SSH use user@host in ssh_host."
    )
    auto_check: bool | None = None
    show_latency: bool | None = None
    confirm_delete: bool | None = None


class TunnelRow(Input):
    group: str
    service: str
    local_port: int = Field(ge=1, le=65535)
    remote_ip: str
    remote_port: int = Field(ge=1, le=65535)


def blocked_groups():
    blocked = {
        g.strip().upper() for g in os.getenv("TNLX_MCP_BLOCK_GROUPS", "").split(",") if g.strip()
    }
    for names in ENVIRONMENTS:
        if blocked.intersection(names):
            blocked.update(names)
    return blocked


def guard(groups):
    require(not blocked_groups().intersection(g.strip().upper() for g in groups), "group_blocked")


def tool_result(fn):
    """Keep raw exception details, including URLs and profile data, off the wire."""

    @wraps(fn)
    def run(*args, **kwargs):
        try:
            with LOCK:
                value = fn(*args, **kwargs)
                status = value.exit_code if isinstance(value, CommandResult) else 0
                audit.record("mcp." + fn.__name__, "failed" if status else "ok")
                if isinstance(value, CommandResult):
                    return {"_exit_code": value.exit_code, "result": value.payload}
                return {"_exit_code": 0, "result": value}
        except RequestError as exc:
            code = str(exc)
        except (OSError, RuntimeError):
            code = "unavailable"
        except (KeyError, ValueError, TypeError, OverflowError):
            code = "invalid"
        denied = code in {"group_blocked", "approval_denied", "restricted"}
        audit.record("mcp." + fn.__name__, "denied" if denied else "failed")
        return {"_exit_code": 5 if denied else 2,
                "result": {"error": code}}

    return run


def csv_file(file):
    if file:
        return file
    saved = app_config.load_app_config()["csv_path"]
    return str(
        Path(saved).expanduser() if saved else app_config.CONFIG_PATH.with_name("tuneis.csv")
    )


def catalog(selected=None):
    if selected:
        require(selected.suffix.lower() == ".csv", "path")
    return read_catalog(app_config.CONFIG_PATH.parent, selected, allow_missing=True)


def local_path(value):
    require(value.strip() == value and not any(c in value for c in ("\0", "\n", "\r")))
    path = Path(value).expanduser()
    require(path.is_absolute() and not str(path).startswith(("\\\\", "//")), "path")
    return path


def safe_host(host):
    if not host:
        return ""
    profiles.validate_host(host)
    user, _, endpoint = host.rpartition("@")
    require(
        ":" not in user
        and "@" not in user
        and endpoint
        and not endpoint.startswith("-")
        and not any(
            c in host
            for c in ("/", "\\", "?", "#", "%", "'", '"', ";", "|", "&", "$", "`", "<", ">")
        ),
        "host",
    )
    return host


def display_host(value):
    try:
        return safe_host(value)
    except RequestError:
        return "[redacted]"


@tool_result
def setup_status(include_aliases: bool = False) -> dict:
    """Check local setup without connecting, revealing destinations or modifying files.
    Ask permission before setting include_aliases to list simple Host aliases from OpenSSH.
    If SSH is missing, ask which authorized alias or user@host to use. Preview ssh_host or
    jump_hosts with config_prepare before asking for confirmation. Never request secrets.
    """
    cat = catalog()
    missing = {
        row["group"] for row in cat.rows if not app_config.resolve_ssh_host(row["group"], cat.cfg)
    }
    result = dict(
        initialized=cat.source.is_file(),
        tunnel_count=len(cat.rows),
        ssh_installed=bool(shutil.which("ssh")),
        ssh_required=bool(missing) or not (cat.cfg["ssh_host"] or cat.cfg["jump_hosts"]),
        groups_without_host=len(missing),
        has_identity=bool(cat.cfg["ssh_identity_file"]),
    )
    if include_aliases:
        result["aliases"] = ssh_auth.aliases()
        result["agent_status"] = ssh_auth.agent_status()
    return result


@tool_result
def config_get() -> dict:
    """Start here. Read the current profile and missing setup steps without changing files.
    Use config_prepare for preferences and tunnels_prepare for CSV. Check tunnels_doctor afterwards.
    """
    cat = catalog()
    cfg = cat.cfg
    ready = cat.source.is_file()
    steps = []
    if not ready:
        steps.append(
            "Select an existing csv_path" if cfg["csv_path"] else "Initialize or select a CSV"
        )
    if not cat.rows:
        steps.append("Add or import tunnels")
    missing = sorted(
        {row["group"] for row in cat.rows if not app_config.resolve_ssh_host(row["group"], cfg)}
    )
    if missing or not (cfg["ssh_host"] or cfg["jump_hosts"]):
        steps.append("Set ssh_host or jump_hosts")
    return profiles.settings(cat) | dict(
        initialized=ready,
        csv_path=str(cat.source),
        local_csv_path=str(default_local_overlay_path(str(cat.source))),
        overlay=cat.overlay,
        ssh_agent=cfg["ssh_agent"],
        ssh_host=display_host(cfg["ssh_host"]),
        jump_hosts={g: display_host(v) for g, v in cfg["jump_hosts"].items()},
        ssh_user=display_host(cfg.get("ssh_user", "")),
        has_webhook=bool(cfg.get("webhook_url")),
        confirm_delete=cfg.get("confirm_delete", True),
        auto_check=cfg.get("auto_check", False),
        show_latency=cfg.get("show_latency", False),
        blocked_groups=sorted(blocked_groups()),
        groups=sorted({row["group"] for row in cat.rows}),
        groups_without_host=missing,
        tunnel_count=len(cat.rows),
        next_steps=steps,
    )


@dataclass
class Plan:
    draft: Draft
    current: Catalog
    selected: Catalog
    groups: set[str]
    identity: Path | None = None
    expires: float = 0

    def preview(self):
        global pending
        guard(self.groups)
        self.expires = monotonic() + TTL
        pending = self
        return dict(
            token=self.draft.token,
            expires_in_seconds=TTL,
            file=self.draft.path.name,
            changes=self.draft.changes,
            requires_confirmation=True,
        )

    def commit(self):
        guard(self.groups)
        current = catalog()
        require(current.revision == self.current.revision, "stale")
        if self.identity:
            require(self.identity.is_file(), "identity")
        if self.selected.source != current.source:
            require(catalog(self.selected.source).revision == self.selected.revision, "stale")
        self.draft.commit(current, self.draft.token)
        return dict(action="applied", file=self.draft.path.name, changes=self.draft.changes)


pending: Plan | None = None


@tool_result
def config_prepare(patch: SettingsPatch) -> dict:
    """Preview a partial profile update. Omitted values stay unchanged. Does not connect or write.
    Show the changes and request approval before config_apply. A new preview replaces the previous one.
    """
    proposed = SettingsPatch.model_validate(patch).model_dump(exclude_none=True)
    values = proposed.copy()
    require(values)
    current = selected = catalog()
    cfg = current.cfg
    groups = set()
    for field in ("ssh_host", "ssh_user"):
        if field in values:
            safe_host(values[field])
    if "jump_hosts" in values:
        previous = cfg["jump_hosts"]
        changes = values["jump_hosts"]
        merged = previous.copy() if changes else {}
        for group, host in changes.items():
            require(group and group.strip() == group and "/" not in group)
            if host:
                merged[group] = safe_host(host)
            else:
                merged.pop(group, None)
        groups.update(
            g for g in previous.keys() | merged.keys() if previous.get(g) != merged.get(g)
        )
        values["jump_hosts"] = merged
    identity = None
    if "ssh_identity_file" in values:
        name = values.pop("ssh_identity_file")
        if name:
            identity = local_path(name)
            require(identity.is_file(), "identity")
        else:
            values["remove_identity"] = True
    if "csv_path" in values:
        path = values.pop("csv_path")
        source = local_path(path) if path else current.profile / "tuneis.csv"
        require(source.suffix.lower() == ".csv" and not source.is_symlink(), "path")
        require(not path or source.is_file(), "missing")
        selected = catalog(source)
        require(not any(row["invalid"] for row in selected.rows), "invalid_row")
        values["remember"] = bool(path)
    draft = management.prepare(
        selected,
        dict(kind="settings", payload=values, identity=str(identity) if identity else None),
    )
    # A source change must check both the old and new CSV and any active services in the old one.
    draft.revision = current.revision
    if (
        selected.source != current.source
        or values.get("ssh_host", cfg["ssh_host"]) != cfg["ssh_host"]
        or "ssh_agent" in values
        or identity
        or values.get("remove_identity")
    ):
        groups.update(r["group"] for r in current.rows + selected.rows)
    draft.affected = {key(r) for r in current.rows if r["group"] in groups}
    for field in ("ssh_identity_file", "shared_csv_url", "webhook_url"):
        if field in proposed:
            proposed[field] = "set" if proposed[field] else "clear"
    return Plan(draft, current, selected, groups, identity).preview() | {"proposed": proposed}


def tunnel_plan(cat, operation, payload):
    if operation == "initialize":
        require(
            not cat.cfg["csv_path"] and not cat.source.exists() and not cat.source.is_symlink(),
            "exists",
        )
        draft = Draft(
            cat.source,
            None,
            CSV_HEADER_LINE.encode(),
            secrets.token_hex(16),
            cat.revision,
            set(),
            ["Create empty tuneis.csv"],
        )
    else:
        require(cat.source.is_file() or operation in ("pull", "add", "remove"), "missing")
        draft = management.prepare(cat, dict(kind=operation, payload=payload))
    return Plan(draft, cat, cat, {g for g, _ in draft.affected})


@tool_result
def tunnels_prepare(
    operation: Literal[
        "initialize", "add", "edit", "remove", "document", "import", "restore", "pull"
    ],
    scope: Scope | None = None,
    target: str | None = None,
    row: TunnelRow | None = None,
    text: str | None = None,
    url: str | None = None,
) -> dict:
    """Preview CSV changes. Initialize creates the default CSV, pull fetches shared CSV once.
    Others default to local. Add needs row, edit needs GROUP/SERVICE target and complete replacement
    row, remove needs target. Document replaces one layer with semicolon CSV text, import replaces
    it with JSON array text (PT or EN). Restore uses that layer's .bak. For pull omit url to use
    the saved URL. Show changes and ask before config_apply. Only the latest preview remains valid.
    """
    scope = scope or ("shared" if operation in ("initialize", "pull") else "local")
    require(
        scope in ("shared", "local")
        and (operation not in ("initialize", "pull") or scope == "shared")
    )
    require((row is not None) == (operation in ("add", "edit")))
    require((target is not None) == (operation in ("edit", "remove")))
    require((text is not None) == (operation in ("document", "import")))
    require(url is None or operation == "pull")
    payload = {"scope": scope, "text": text, "url": url}
    if target is not None:
        group, service = state.parse_target(target)
        require(service, "invalid_target")
        payload["target"] = dict(group=group, service=service)
    if row is not None:
        payload["row"] = {k: str(v) for k, v in TunnelRow.model_validate(row).model_dump().items()}
    cat = catalog()
    require(cat.source.is_file() or operation == "initialize", "missing")
    return tunnel_plan(cat, operation, payload).preview()


def take(token):
    global pending
    require(pending and secrets.compare_digest(pending.draft.token, token), "stale")
    plan, pending = pending, None
    require(monotonic() < plan.expires, "expired")
    return plan


@tool_result
def config_apply(token: str, confirm: bool) -> dict:
    """Apply the latest preview once, only after explicit user approval. Does not start tunnels."""
    require(confirm is True, "confirmation_required")
    return take(token).commit()


@tool_result
def config_cancel(token: str) -> dict:
    """Discard a pending preview without writing any files."""
    take(token)
    return {"action": "cancelled"}


@tool_result
def list_layer(scope, file, group, service):
    cat = catalog(Path(file).absolute() if file else None)
    data = management.contents(management.csv_path(cat, scope)) or b""
    result = []
    for _, fields in management.parse(data)[1].values():
        row = dict(zip(management.FIELDS, fields, strict=True))
        if (group and group != row["group"]) or (service and service != row["service"]):
            continue
        for port in ("local_port", "remote_port"):
            row[port] = int(row[port])
        result.append(row)
    return result


@tool_result
def change_row(operation, target, shared, file, local_port=None, remote=None):
    """Keep the original single-call add/remove contract and the same write checks as previews."""
    group, service = state.parse_target(target)
    require(service, "invalid_target")
    guard({group})
    cat = catalog(Path(file).absolute() if file else None)
    scope = "shared" if shared else "local"
    path = management.csv_path(cat, scope)
    result = dict(group=group, service=service, file=str(path))
    payload = dict(scope=scope, target=dict(group=group, service=service))
    if operation == "add":
        require(not any(key(r) == (group, service) for r in cat.rows), "duplicate")
        try:
            host, port = cli._parse_remote_endpoint(remote)
        except ValueError as exc:
            raise RequestError("invalid_remote") from exc
        payload["row"] = dict(
            group=group,
            service=service,
            local_port=str(local_port),
            remote_ip=host,
            remote_port=port,
        )
        result.update(action="added", local_port=local_port, remote_ip=host, remote_port=int(port))
    else:
        if (group, service) not in management.parse(management.contents(path) or b"", False)[1]:
            return result | dict(action="noop", reason="not_found")
        result.update(action="removed")
    plan = tunnel_plan(cat, operation, payload)
    guard(plan.groups)
    plan.draft.commit(cat, plan.draft.token)
    return result


@tool_result
def pull(url, file):
    """Compatibility path for the existing immediate pull tool."""
    cat = catalog(Path(file).absolute() if file else None)
    try:
        plan = tunnel_plan(cat, "pull", {"scope": "shared", "url": url})
    except RequestError as exc:
        if str(exc) == "unchanged":
            return {"action": "noop", "reason": "unchanged"}
        raise
    guard(plan.groups)
    latest = catalog(cat.source) if file else catalog()
    plan.draft.commit(latest, plan.draft.token)
    return dict(
        action="pulled", file=str(cat.source), rows=len(management.parse(plan.draft.after)[1])
    )
