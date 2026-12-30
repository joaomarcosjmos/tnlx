"""Constrain what the local MCP client can inspect and operate."""

import json
import os
import shutil
from collections import Counter
from pathlib import Path
from time import monotonic
from typing import Literal

from pydantic import Field

from tnlx import doctor, mcp_config
from tnlx.application import profiles
from tnlx.application.catalog import read_catalog
from tnlx.application.tunnels import inspect_forwards
from tnlx.domain.errors import require
from tnlx.infrastructure import enterprise, local_approval, ssh_auth
from tnlx.infrastructure import profile_store as store
from tnlx.infrastructure.csv_catalog import default_local_overlay_path
from tnlx.infrastructure.local_files import MAX
from tnlx.interfaces import tunnel_commands


class SshSettingsPatch(mcp_config.Input):
    ssh_host: str | None = Field(None, description="OpenSSH alias or user@host.")
    jump_hosts: dict[str, str] | None = Field(None, description="OpenSSH hosts by allowed group.")
    ssh_identity_file: str | None = Field(
        None, description="Local path only. Never provide private key contents or a passphrase."
    )
    ssh_agent: bool | None = Field(None, description="Use the local OpenSSH agent.")


def access():
    """Read policy again on each call, including after a local approval."""
    path = store.CONFIG_PATH
    _local_file(path)
    raw = json.loads(path.read_bytes()) if path.exists() else {}
    require(isinstance(raw, dict), "profile")
    mode = os.getenv("TNLX_MCP_MODE", "").strip().lower()
    limit = os.getenv("TNLX_MCP_ALLOWED_GROUPS")
    allowed = {g.strip().upper() for g in (limit or "").split(",") if g.strip()}
    blocked = mcp_config.blocked_groups()
    limits = enterprise.policy().get("mcp_max", {})
    if "mcp_access" not in raw:
        legacy = allowed - blocked if mode == "interactive" else set()
        return None, legacy, limits
    levels = raw["mcp_access"]
    require(profiles.valid_access(levels), "profile")
    effective = {}
    for group, level in levels.items():
        key = group.strip().upper()
        if key in blocked or (limit is not None and key not in allowed):
            level = "off"
        elif mode not in ("", "interactive") and level != "off":
            level = "diagnostic"
        effective[group] = enterprise.ceiling(group, level, limits)
    return effective, set(), limits


def capabilities():
    levels, legacy, limits = access()
    if levels is None:
        candidates = [enterprise.ceiling(g, "manage", limits) for g in legacy]
        candidates.extend(enterprise.ceiling(g, "diagnostic", limits) for g in (*limits, "*"))
        return max(candidates, key=profiles.MCP_LEVELS.index)
    return max(levels.values(), key=profiles.MCP_LEVELS.index, default="off")


def permitted(group, minimum, policy):
    levels, legacy, limits = policy
    if levels is None:
        requested = "manage" if group.strip().upper() in legacy else "diagnostic"
        level = enterprise.ceiling(group, requested, limits)
    else:
        level = levels.get(group, "off")
    order = profiles.MCP_LEVELS
    return order.index(level) >= order.index(minimum)


def require_groups(groups, minimum="manage"):
    policy = access()
    levels, legacy, _ = policy
    require(any(permitted(g, minimum, policy) for g in (levels or legacy)), "group_blocked")
    require(all(permitted(g, minimum, policy) for g in groups), "group_blocked")


def diagnostic_rows(cat):
    require(capabilities() != "off", "group_blocked")
    policy = access()
    return [row for row in cat.rows if permitted(row["group"], "diagnostic", policy)]


def _local_file(path: Path):
    require(path.is_absolute() and not str(path).startswith(("\\", "//")), "path")
    require(not path.is_symlink(), "path")
    if path.exists():
        require(path.is_file() and path.stat().st_size <= MAX, "limit")


def _profile():
    path = store.CONFIG_PATH
    _local_file(path)
    config = store.read_profile(path, strict=True)
    source = Path(config["csv_path"]).expanduser() if config["csv_path"] else path.with_name("tuneis.csv")
    return path.parent, config, source


def _snapshot():
    profile, _, source = _profile()
    _local_file(source)
    _local_file(default_local_overlay_path(str(source)))
    return read_catalog(profile, source, allow_missing=True)


def _redacted_setup(cat):
    rows = diagnostic_rows(cat)
    config = cat.cfg
    missing = sum(
        not store.resolve_ssh_host(group, config)
        for group in {row["group"] for row in rows}
    )
    return {
        "initialized": cat.source.is_file(),
        "tunnel_count": len(rows),
        "ssh_installed": bool(shutil.which("ssh")),
        "ssh_required": bool(missing) or not (config["ssh_host"] or config["jump_hosts"]),
        "groups_without_host": missing,
        "has_identity": bool(config["ssh_identity_file"]),
        "ssh_agent": config["ssh_agent"],
        "mode": capabilities(),
    }


@mcp_config.tool_result
def setup_status() -> dict:
    """Inspect installation and setup without exposing paths, hostnames or ports."""
    return _redacted_setup(_snapshot())


@mcp_config.tool_result
def config_get() -> dict:
    """Summarize what is configured without returning profile or key data."""
    return _redacted_setup(_snapshot())


def _identity_status(value):
    if not value:
        return "not_configured"
    path = Path(value).expanduser()
    if not path.is_absolute() or str(path).startswith(("\\", "//")):
        return "not_local"
    if path.is_symlink():
        return "not_local"
    if not path.is_file():
        return "missing"
    findings = doctor.check_identity_file(str(path))
    return "review_permissions" if any(item["severity"] != "ok" for item in findings) else "present"


@mcp_config.tool_result
def ssh_diagnose_local() -> dict:
    """Check SSH setup, identity file metadata and the local agent without logging in."""
    require(capabilities() != "off", "group_blocked")
    _, config, _ = _profile()
    identity = _identity_status(config["ssh_identity_file"])
    agent = ssh_auth.agent_status() if config["ssh_agent"] else "disabled"
    hints = []
    openssh_available = bool(shutil.which("ssh"))
    host_configured = bool(config["ssh_host"] or config["jump_hosts"])
    if not openssh_available:
        hints.append("install_approved_openssh")
    if not host_configured:
        hints.append("choose_authorized_bastion")
    if identity in {"missing", "not_local", "review_permissions"}:
        hints.append("verify_identity_locally")
    if agent == "empty":
        hints.append("unlock_key_locally_in_agent")
    if agent in {"offline", "missing", "unknown"}:
        hints.append("check_agent_locally")
    hints.append("confirm_public_key_is_registered_with_your_organization")
    return dict(identity=identity, agent=agent, openssh_available=openssh_available,
                host_configured=host_configured, next_steps=hints, authentication_tested=False)


def _observed(rows):
    return inspect_forwards([row for row in rows if not row["invalid"]])


@mcp_config.tool_result
def tunnels_status() -> dict:
    """Report tunnel counts by state without identifying destinations."""
    rows = diagnostic_rows(_snapshot())
    counts = Counter(row["state"] for row in _observed(rows))
    counts["invalid"] = sum(row["invalid"] for row in rows)
    return dict(counts=dict(counts))


@mcp_config.tool_result
def tunnels_list() -> dict:
    """List names and states only for groups explicitly enabled for those operations."""
    require_groups((), "read")
    policy = access()
    rows = [r for r in _snapshot().rows if permitted(r["group"], "read", policy)]
    tunnels = [
        {key: item[key] for key in ("group", "service", "state")}
        for item in _observed(rows)
    ]
    return {"tunnels": tunnels}


def _approval_line(value: str) -> str:
    require(len(value) <= 250 and value.isprintable(), "approval_limit")
    return value


def _approve_tunnels(operation, rows):
    groups = {row["group"] for row in rows}
    require_groups(groups, "operate")
    heading = "Connect" if operation == "up" else "Disconnect"
    targets = [
        _approval_line(f'{row["group"]}/{row["service"]} | {row["remote_ip"]}:{row["remote_port"]}')
        for row in rows[:12]
    ]
    if len(rows) > len(targets):
        # Large groups must be selected individually so the approval lists every destination.
        return False
    approved = local_approval.confirm(f"{heading} the tunnels requested by MCP?\n\n" + "\n".join(targets))
    require_groups(groups, "operate")
    return approved


def _operate(operation, target):
    require_groups([target.split("/", 1)[0]], "operate")
    cat = _snapshot()
    result = tunnel_commands.lifecycle(
        operation, str(cat.source), target,
        denied_groups=mcp_config.blocked_groups(),
        approve=lambda rows: _approve_tunnels(operation, rows),
    )
    if isinstance(result.payload, dict):
        return tunnel_commands.CommandResult(
            {"error": result.payload.get("error", "unavailable")}, result.exit_code
        )
    payload = [
        dict(group=row["group"], service=row["service"],
             action=row.get("action", "skipped"),
             error=("port_in_use" if row.get("error") == "port_in_use"
                    else "operation_failed" if row.get("error") else None))
        for row in result.payload
    ]
    return tunnel_commands.CommandResult(payload, result.exit_code)


@mcp_config.tool_result
def tunnel_up(target: str) -> dict:
    """Start a configured tunnel in an approved group after Windows/macOS local consent."""
    return _operate("up", target)


@mcp_config.tool_result
def tunnel_down(target: str) -> dict:
    """Stop an owned tunnel in an approved group after local consent."""
    return _operate("down", target)


@mcp_config.tool_result
def config_prepare(patch: SshSettingsPatch) -> dict:
    """Prepare an SSH-only change. Local consent is required to apply it."""
    require_groups(())
    cat = _snapshot()
    changes = patch.model_dump(exclude_none=True)
    if set(changes) - {"jump_hosts"}:
        require_groups({r["group"] for r in cat.rows} | set(cat.cfg["jump_hosts"]))
    if "jump_hosts" in changes:
        require_groups(changes["jump_hosts"] or cat.cfg["jump_hosts"])
    if changes.get("ssh_identity_file"):
        _local_file(mcp_config.local_path(changes["ssh_identity_file"]))
    preview = mcp_config.config_prepare.__wrapped__(mcp_config.SettingsPatch(**changes))
    return _preview_summary(preview)


def _preview_summary(preview):
    return {
        "token": preview["token"],
        "expires_in_seconds": preview["expires_in_seconds"],
        "requires_confirmation": preview["requires_confirmation"],
        "change_count": len(preview["changes"]),
    }


@mcp_config.tool_result
def tunnels_prepare(
    operation: Literal["initialize", "add", "edit", "remove"],
    target: str | None = None,
    row: mcp_config.TunnelRow | None = None,
) -> dict:
    """Preview a change to the local catalogue in an allowed group, without writing."""
    require_groups(())
    _snapshot()
    if target:
        require_groups([target.split("/", 1)[0]])
    if row:
        require_groups([row.group])
    preview = mcp_config.tunnels_prepare.__wrapped__(operation, target=target, row=row)
    return _preview_summary(preview)


def _approval_details(plan):
    details = plan.draft.changes
    if plan.draft.path == store.CONFIG_PATH:
        before = json.loads(plan.draft.before or b"{}")
        after = json.loads(plan.draft.after)
        labels = {
            "ssh_host": "SSH server",
            "ssh_agent": "SSH agent",
            "ssh_identity_file": "Key file",
            "jump_hosts": "Servers by group",
        }
        details = [
            f"{label} | {json.dumps(after.get(field), ensure_ascii=False)}"
            for field, label in labels.items() if before.get(field) != after.get(field)
        ]
    require(0 < len(details) <= 12, "approval_limit")
    return [_approval_line(change) for change in details]


@mcp_config.tool_result
def config_apply(token: str, confirm: bool) -> dict:
    """Apply a prepared change after the user confirms directly on this computer."""
    require(confirm is True, "confirmation_required")
    plan = mcp_config.take(token)
    _snapshot()
    require_groups(plan.groups)
    if plan.identity:
        _local_file(plan.identity)
    details = _approval_details(plan)
    require(local_approval.confirm("Apply changes requested by MCP?\n\n" + "\n".join(details)),
            "approval_denied")
    require_groups(plan.groups)
    require(monotonic() < plan.expires, "expired")
    if plan.identity:
        _local_file(plan.identity)
    result = plan.commit()
    return {"action": result["action"], "change_count": len(result["changes"])}


@mcp_config.tool_result
def config_cancel(token: str) -> dict:
    """Discard a pending proposal."""
    require_groups(())
    return mcp_config.config_cancel.__wrapped__(token)
