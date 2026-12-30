"""Stdio MCP server with a diagnostic default and explicitly enabled operations."""

from __future__ import annotations

import argparse
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from tnlx import cli, mcp_config
from tnlx.infrastructure import profile_store as app_config
from tnlx.interfaces import mcp_updates, tunnel_commands
from tnlx.mcp_config import (
    config_apply,
    config_cancel,
    config_get,
    config_prepare,
    csv_file,
    setup_status,
    tunnels_prepare,
)

CONFIG_TOOLS = [setup_status, config_get, config_prepare, tunnels_prepare, config_apply, config_cancel]


def registered_tools(monitor=None):
    from tnlx.interfaces import mcp_policy

    level = mcp_policy.capabilities()
    if level == "off":
        return {}
    monitor = monitor or mcp_updates.Monitor()
    names = ["setup_status", "config_get", "ssh_diagnose_local", "tunnels_status"]
    if level in ("read", "operate", "manage"):
        names.append("tunnels_list")
    if level in ("operate", "manage"):
        names.extend(("tunnel_up", "tunnel_down"))
    if level == "manage":
        names.extend(("config_prepare", "tunnels_prepare", "config_apply", "config_cancel"))
    tools = {name: monitor.notify(getattr(mcp_policy, name)) for name in names}
    return {**tools, **monitor.tools(level)}


def create_server():
    monitor = mcp_updates.Monitor()
    server = FastMCP(
        "tnlx",
        lifespan=monitor.lifespan,
        instructions=(
            "Use setup_status and ssh_diagnose_local for local diagnosis. "
            "Never ask for key contents, passwords or passphrases. "
            "Mention each new app_update notice once per version and state. When restart_required is true, "
            "ask the user to reconnect MCP. Only request app_update with explicit user "
            "consent for the version returned by app_check_update. Never stop tunnels to update. "
            "When interactive tools are available, follow their local approval prompt."
        ),
    )
    for name, tool in registered_tools(monitor).items():
        server.tool(name=name)(tool)
    return server


def _invoke(fn, **kwargs: Any) -> dict:
    """Call a cli.cmd_X in JSON mode and return the parsed payload + exit code.

    Shape:
        {"_exit_code": int, "result": <parsed JSON>}
        {"_exit_code": int, "_raw": <stdout>}   # when stdout isn't valid JSON
    """
    namespace = argparse.Namespace(**{**kwargs, "json_output": True})
    buf = io.StringIO()
    exit_code = 0
    try:
        with redirect_stdout(buf):
            fn(namespace)
    except SystemExit as exc:
        exit_code = int(exc.code or 0)
    raw = buf.getvalue().strip()
    if not raw:
        return {"_exit_code": exit_code, "result": None}
    try:
        return {"_exit_code": exit_code, "result": json.loads(raw)}
    except json.JSONDecodeError:
        return {"_exit_code": exit_code, "_raw": raw}


def _lifecycle_result(result: tunnel_commands.CommandResult) -> dict:
    response = {"_exit_code": result.exit_code}
    if result.diagnostic:
        response["_raw"] = f"Error: {result.diagnostic}\n{json.dumps(result.payload)}"
    else:
        response["result"] = result.payload
    return response


# ---------------------------------------------------------------------------
# Inspection tools
# ---------------------------------------------------------------------------
def tunnels_list(
    group: str | None = None,
    service: str | None = None,
    file: str | None = None,
    scope: mcp_config.Scope | None = None,
) -> dict:
    """List configured tunnels (merged view of shared CSV + per-user overlay).

    Args:
        group: Optional filter (DEV / TST / PP / PRD / DEVOPS).
        service: Optional filter by service name (e.g. mongo, pg).
        file: Path to the shared CSV (defaults to the saved CSV or tuneis.csv).
        scope: Inspect only local or shared rows before editing. Omit for merged.
    """
    if scope is not None:
        return mcp_config.list_layer(scope, file, group, service)
    return _invoke(
        cli.cmd_list,
        file=csv_file(file),
        group=group,
        name=service,
    )


def tunnels_status(
    group: str | None = None,
    service: str | None = None,
    file: str | None = None,
) -> dict:
    """Show which configured tunnels are actually running, with PID.

    Each entry has `state` of `up` (running with matching remote),
    `down` (nothing on the local port), or `conflict` (port held but
    remote endpoint differs).
    """
    return _lifecycle_result(tunnel_commands.status(csv_file(file), group, service))


def tunnel_which(port: int, file: str | None = None) -> dict:
    """Reverse lookup: which configured tunnel uses this local port.

    Returns a single object when the port maps to exactly one service, or
    an array when several services share the same local port.
    """
    return _invoke(
        cli.cmd_which,
        file=csv_file(file),
        port=int(port),
    )


def tunnel_check(target: str, file: str | None = None) -> dict:
    """TCP-probe the local port of a configured tunnel and report latency.

    Args:
        target: GROUP/SERVICE (e.g. DEV/mongo) or GROUP for a whole group.
    """
    return _invoke(
        cli.cmd_check,
        file=csv_file(file),
        target=target,
    )


# ---------------------------------------------------------------------------
# Lifecycle tools
# ---------------------------------------------------------------------------
def tunnel_up(target: str, file: str | None = None) -> dict:
    """Start a tunnel (idempotent). Returns the action per matched tunnel.

    `action` is one of `started`, `noop` (already up), or `failed`. If a
    local port is held by a non-matching process, the entry has
    `error: port_in_use` and the call exits with code 4.
    """
    return _lifecycle_result(
        tunnel_commands.lifecycle(
            "up", csv_file(file), target, denied_groups=mcp_config.blocked_groups()
        )
    )


def tunnel_down(target: str, file: str | None = None) -> dict:
    """Stop an owned tunnel. Idempotent."""
    return _lifecycle_result(
        tunnel_commands.lifecycle(
            "down", csv_file(file), target, denied_groups=mcp_config.blocked_groups()
        )
    )


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------
def tunnels_doctor(file: str | None = None) -> dict:
    """Run structured diagnostic checks (ssh binary/host, key, csv, ports).

    Returns an array of findings with `severity` (ok/warn/error), `category`,
    `message`, and an optional `fix` command.
    """
    return _invoke(
        cli.cmd_doctor,
        file=csv_file(file),
    )


# ---------------------------------------------------------------------------
# Configuration tools (write side)
# ---------------------------------------------------------------------------
def tunnel_add(
    target: str, local_port: int, remote: str, shared: bool = False, file: str | None = None
) -> dict:
    """Add a tunnel row. Writes the per-user overlay by default, or the shared
    CSV when shared=True.

    Args:
        target: GROUP/SERVICE (e.g. DEV/kibana).
        local_port: Local port to bind.
        remote: Remote endpoint as IP:PORT (e.g. 192.0.2.1:5601).
        shared: Write to the shared CSV instead of the per-user overlay.
    """
    return mcp_config.change_row("add", target, shared, file, local_port, remote)


def tunnel_remove(target: str, shared: bool = False, file: str | None = None) -> dict:
    """Remove a tunnel row from the per-user overlay (default) or the shared
    CSV (shared=True). No-op if the row is absent."""
    return mcp_config.change_row("remove", target, shared, file)


def tunnels_pull(url: str | None = None, file: str | None = None) -> dict:
    """Sync the shared CSV from a URL (or shared_csv_url in app_config).

    Validates and backs up before replacing; a network or parse failure leaves
    the existing CSV untouched.
    """
    return mcp_config.pull(url, file)


# ---------------------------------------------------------------------------
# apex config validator (CLI-only until now — this is the LLM-shaped one)
# ---------------------------------------------------------------------------
def apex_lint(files: list[str], file_type: str | None = None, cross: bool = True) -> dict:
    """Statically validate apex config JSONs (network / commercial offer /
    technical parameters / action list) offline — no VM, no MinIO, no publish.

    Catches the same class of errors apex rejects at load: orphan pattern
    stops (the getStopIdInLine bug), unknown/duplicate stops, zone and channel
    references, and operator/cardType/version cross-file mismatches.

    Args:
        files: One or more JSON file paths (netw/comm/tech/list).
        file_type: Force a type when the filename doesn't imply it
            (network / commercial_offer / technical_parameters / list_actions).
        cross: Run cross-file checks when 2+ of netw/comm/tech are given.

    The `_exit_code` is 1 when any file (or the cross-file report) has errors.
    """
    from tnlx import apex_lint as _al

    if len(files) == 1 and cross:
        report = _al.lint_file(files[0], file_type=file_type)
        errors = report["summary"].get("errors", 0)
        return {"_exit_code": 1 if errors else 0, "result": report}
    bundle = _al.lint_files(files, cross=cross)
    errors = sum(r["summary"].get("errors", 0) for r in bundle["individual"])
    if bundle["cross"]:
        errors += bundle["cross"]["summary"].get("errors", 0)
    return {"_exit_code": 1 if errors else 0, "result": bundle}


# Public registry — keeps the test suite honest about which tools are exposed.
TOOL_FUNCTIONS = [
    *CONFIG_TOOLS,
    tunnels_list,
    tunnels_status,
    tunnel_which,
    tunnel_check,
    tunnel_up,
    tunnel_down,
    tunnels_doctor,
    tunnel_add,
    tunnel_remove,
    tunnels_pull,
    apex_lint,
]


def main() -> None:
    """Stdio entrypoint for the `tnlx-mcp` console script."""
    if profile := os.getenv("TNLX_MCP_PROFILE"):
        app_config.CONFIG_PATH = Path(profile).expanduser().resolve() / "app_config.json"
    create_server().run()


if __name__ == "__main__":
    main()
