"""MCP server wrapping the tnlx CLI subcommands.

Run with:
    tnlx-mcp           # stdio transport, what Claude Code / agents will use

CLI adapters and staged configuration tools share the active TN-LX profile.
"""

from __future__ import annotations

import argparse
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from tnlx import app_config, cli, mcp_config
from tnlx.mcp_config import (
    config_apply,
    config_cancel,
    config_get,
    config_prepare,
    csv_file,
    setup_status,
    tunnels_prepare,
)

mcp = FastMCP(
    "tnlx",
    instructions=(
        "Start with setup_status. For missing SSH ask for an authorized OpenSSH alias or user@host. "
        "Only list aliases with user permission. Use config_get for details when needed. "
        "Prefer config_prepare or tunnels_prepare, show the "
        "preview and ask the user before config_apply. Never ask for private key contents or "
        "passwords. Use group names from config_get (TST for STG, PP for PRE, PRD for PROD "
        "when those are the stored names). Run tunnels_doctor to verify. Starting and stopping "
        "require separate permission."
    ),
)
CONFIG_TOOLS = [setup_status, config_get, config_prepare, tunnels_prepare, config_apply, config_cancel]
for tool in CONFIG_TOOLS:
    mcp.tool()(tool)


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


# ---------------------------------------------------------------------------
# Optional guard rails: set TNLX_MCP_BLOCK_GROUPS=PRD,PP so an agent can't
# start/stop tunnels in sensitive environments through the MCP server.
# ---------------------------------------------------------------------------
def _is_group_blocked(target: str) -> bool:
    return target.split("/", 1)[0].strip().upper() in mcp_config.blocked_groups()


def _blocked_result(target: str, action: str) -> dict:
    group = target.split("/", 1)[0]
    return {
        "_exit_code": 5,
        "result": {
            "error": "group_blocked",
            "target": target,
            "message": (f"{group} is in TNLX_MCP_BLOCK_GROUPS; refusing to {action} via MCP"),
        },
    }


# ---------------------------------------------------------------------------
# Inspection tools
# ---------------------------------------------------------------------------
@mcp.tool()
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


@mcp.tool()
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
    return _invoke(
        cli.cmd_status,
        file=csv_file(file),
        group=group,
        name=service,
    )


@mcp.tool()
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


@mcp.tool()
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
@mcp.tool()
def tunnel_up(target: str, file: str | None = None) -> dict:
    """Start a tunnel (idempotent). Returns the action per matched tunnel.

    `action` is one of `started`, `noop` (already up), or `failed`. If a
    local port is held by a non-matching process, the entry has
    `error: port_in_use` and the call exits with code 4.
    """
    if _is_group_blocked(target):
        return _blocked_result(target, "start")
    return _invoke(
        cli.cmd_up,
        file=csv_file(file),
        target=target,
    )


@mcp.tool()
def tunnel_down(target: str, file: str | None = None) -> dict:
    """Stop a tunnel (terminate, then kill on timeout). Idempotent."""
    if _is_group_blocked(target):
        return _blocked_result(target, "stop")
    return _invoke(
        cli.cmd_down,
        file=csv_file(file),
        target=target,
    )


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------
@mcp.tool()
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
@mcp.tool()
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


@mcp.tool()
def tunnel_remove(target: str, shared: bool = False, file: str | None = None) -> dict:
    """Remove a tunnel row from the per-user overlay (default) or the shared
    CSV (shared=True). No-op if the row is absent."""
    return mcp_config.change_row("remove", target, shared, file)


@mcp.tool()
def tunnels_pull(url: str | None = None, file: str | None = None) -> dict:
    """Sync the shared CSV from a URL (or shared_csv_url in app_config).

    Validates and backs up before replacing; a network or parse failure leaves
    the existing CSV untouched.
    """
    return mcp_config.pull(url, file)


# ---------------------------------------------------------------------------
# apex config validator (CLI-only until now — this is the LLM-shaped one)
# ---------------------------------------------------------------------------
@mcp.tool()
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
    mcp.run()


if __name__ == "__main__":
    main()
