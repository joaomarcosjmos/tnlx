#!/usr/bin/env python3
"""TN-LX command line interface and legacy entry points.

    tnlx list [--json] [-g GROUP] [-n NAME]
    tnlx status [--json] [-g GROUP] [-n NAME]
    tnlx up <GROUP[/SERVICE]> [--json]
    tnlx down <GROUP[/SERVICE]> [--json]
    tnlx which <PORT> [--json]
    tnlx check <GROUP/SERVICE> [--json]
    tnlx doctor [--json]
    tnlx pull [<URL>] [--json]
    tnlx add <GROUP/SERVICE> --local-port N --remote IP:PORT [--shared]
    tnlx remove <GROUP/SERVICE> [--shared]
    tnlx export-skill [-o PATH]
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import List, Optional

from tnlx import state
from tnlx.constants import CSV_DEFAULT
from tnlx.domain.errors import RequestError
from tnlx.infrastructure import profile_store, vault
from tnlx.infrastructure.csv_catalog import (
    default_local_overlay_path,
    load_document_rows,
    save_document_rows,
    validate_tunnel_row,
)
from tnlx.infrastructure.https_io import valid_https_url
from tnlx.infrastructure.profile_store import load_app_config
from tnlx.interfaces import tunnel_commands
from tnlx.interfaces.tunnel_commands import EXIT_CONFIG as EXIT_CONFIG
from tnlx.interfaces.tunnel_commands import EXIT_NOT_FOUND as EXIT_NOT_FOUND
from tnlx.interfaces.tunnel_commands import EXIT_OK as EXIT_OK
from tnlx.interfaces.tunnel_commands import EXIT_PORT_BUSY as EXIT_PORT_BUSY
from tnlx.interfaces.tunnel_commands import EXIT_SSH_FAIL as EXIT_SSH_FAIL
from tnlx.interfaces.tunnel_commands import TunnelManager as TunnelManager


# urlopen wrapped in a module-level alias so tests can monkeypatch it.
def _urlopen(url: str, timeout: float = 10.0):
    from tnlx.infrastructure.https_io import open_https as _real_urlopen
    return _real_urlopen(url, timeout=timeout)


SUBCOMMANDS = {
    "list", "status", "up", "down", "which", "check", "doctor",
    "protect", "pull", "add", "remove", "export-skill", "wizard", "watch", "web",
    "apex-lint",
}


def signal_handler(signum, frame):
    print("\n\nShutting down tunnels...")
    sys.exit(0)


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------
def _not_implemented(name: str) -> None:
    sys.stderr.write(
        json.dumps({"error": "not_implemented", "subcommand": name}) + "\n"
    )
    sys.exit(EXIT_NOT_FOUND)


def cmd_list(args: argparse.Namespace) -> None:
    manager = TunnelManager(args.file)
    if args.json_output:
        json.dump(manager.list_tunnels_json(args.group, args.name), sys.stdout)
    else:
        manager.list_tunnels(args.group, args.name)


def cmd_status(args: argparse.Namespace) -> None:
    result = tunnel_commands.status(args.file, args.group, args.name)
    if result.diagnostic:
        print(f"Error: {result.diagnostic}")
    joined = result.payload

    if args.json_output:
        json.dump(joined, sys.stdout)
        return

    if not joined:
        print("No tunnels configured.")
        return

    print("\nTunnel status:")
    print("-" * 80)
    current_group = None
    for item in joined:
        if current_group != item["group"]:
            current_group = item["group"]
            print(f"\n[{current_group}]")
        marker = {
            "up": "[UP]      ",
            "down": "[DOWN]    ",
            "conflict": "[CONFLICT]",
        }[item["state"]]
        pid_part = f" pid={item['pid']}" if item["pid"] else ""
        print(
            f"  {marker} {item['service']:14} localhost:{item['local_port']:<6} -> "
            f"{item['remote_ip']}:{item['remote_port']}{pid_part}"
        )
    print()


def _resolve_target_tunnels(manager: "TunnelManager", target: str) -> List[dict]:
    """Resolve a target string (GROUP or GROUP/SERVICE) into configured tunnels."""
    group, service = state.parse_target(target)
    return manager.list_tunnels_json(group, service)


def _emit_json_and_exit(payload, exit_code: int = EXIT_OK) -> None:
    json.dump(payload, sys.stdout)
    if exit_code != EXIT_OK:
        sys.exit(exit_code)


def _print_lifecycle(args, operation):
    result = tunnel_commands.lifecycle(operation, args.file, args.target)
    if result.diagnostic:
        print(f"Error: {result.diagnostic}")
    if args.json_output:
        json.dump(result.payload, sys.stdout)
    elif isinstance(result.payload, dict):
        if result.payload["error"] == "invalid_target":
            print(f"Invalid target: {result.payload['message']}", file=sys.stderr)
        else:
            print(f"Target not found: {args.target}", file=sys.stderr)
    else:
        for row in result.payload:
            tag = row.get("action") or row.get("error")
            if operation == "up":
                print(f"  {row['group']}/{row['service']:14} -> {tag} (pid={row.get('pid','-')})")
            else:
                if row.get("reason"):
                    tag += " (" + row["reason"] + ")"
                pid = f" (pid={row['pid']})" if row.get("pid") else ""
                print(f"  {row['group']}/{row['service']:14} -> {tag}{pid}")
    if result.exit_code != EXIT_OK:
        sys.exit(result.exit_code)


def cmd_up(args: argparse.Namespace) -> None:
    _print_lifecycle(args, "up")


def cmd_down(args: argparse.Namespace) -> None:
    _print_lifecycle(args, "down")


def cmd_which(args: argparse.Namespace) -> None:
    """Reverse lookup: given a local port, which configured tunnel uses it.

    Joins the result with current process state so the caller sees up/down/pid.
    """
    manager = TunnelManager(args.file)
    configured = manager.list_tunnels_json()
    matches = [c for c in configured if int(c["local_port"]) == int(args.port)]
    if not matches:
        payload = {"error": "port_not_mapped", "port": int(args.port)}
        if args.json_output:
            json.dump(payload, sys.stdout)
        else:
            print(f"Port {args.port} is not mapped in {args.file}", file=sys.stderr)
        sys.exit(EXIT_NOT_FOUND)

    running = state.list_running_tunnels()
    joined = state.match_against_config(matches, running)

    # One match: emit a single object (LLM-friendly for the common case).
    # Multiple matches (port reused across groups): emit array.
    payload = joined[0] if len(joined) == 1 else joined
    if args.json_output:
        json.dump(payload, sys.stdout)
    else:
        for item in joined:
            tag = item["state"].upper()
            pid_str = f" pid={item['pid']}" if item["pid"] else ""
            print(
                f"  [{tag}] {item['group']}/{item['service']} :: "
                f"localhost:{item['local_port']} -> "
                f"{item['remote_ip']}:{item['remote_port']}{pid_str}"
            )


def _probe_tcp(host: str, port: int, timeout: float = 2.0) -> dict:
    """Open a TCP connection just long enough to confirm the listener.

    Returns one of:
      {"state": "reachable", "latency_ms": float}
      {"state": "refused"}
      {"state": "timeout"}
      {"state": "error", "detail": str}
    """
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return {"state": "reachable", "latency_ms": round(elapsed_ms, 2)}
    except ConnectionRefusedError:
        return {"state": "refused"}
    except socket.timeout:
        return {"state": "timeout"}
    except OSError as exc:
        # WinError 10061 (refused) sometimes surfaces as OSError on Windows.
        if getattr(exc, "winerror", None) == 10061 or "refused" in str(exc).lower():
            return {"state": "refused"}
        return {"state": "error", "detail": str(exc)}


def cmd_check(args: argparse.Namespace) -> None:
    """Probe the local port of one or more configured tunnels via a TCP connect."""
    manager = TunnelManager(args.file)
    try:
        configured = _resolve_target_tunnels(manager, args.target)
    except ValueError as exc:
        if args.json_output:
            json.dump({"error": "invalid_target", "message": str(exc)}, sys.stdout)
        else:
            print(f"Invalid target: {exc}", file=sys.stderr)
        sys.exit(EXIT_CONFIG)

    if not configured:
        payload = {"error": "target_not_found", "target": args.target}
        if args.json_output:
            json.dump(payload, sys.stdout)
        else:
            print(f"Target not found: {args.target}", file=sys.stderr)
        sys.exit(EXIT_NOT_FOUND)

    results: List[dict] = []
    for cfg in configured:
        probe = _probe_tcp("127.0.0.1", int(cfg["local_port"]))
        results.append({
            "group": cfg["group"],
            "service": cfg["service"],
            "local_port": int(cfg["local_port"]),
            **probe,
        })

    payload = results[0] if len(results) == 1 else results
    if args.json_output:
        json.dump(payload, sys.stdout)
    else:
        for r in results:
            extra = (
                f" ({r['latency_ms']}ms)" if r.get("latency_ms") is not None
                else f" ({r.get('detail', '')})" if r.get("detail")
                else ""
            )
            print(
                f"  {r['group']}/{r['service']:14} localhost:{r['local_port']:<6} "
                f"-> {r['state']}{extra}"
            )


def cmd_doctor(args: argparse.Namespace) -> None:
    from tnlx import doctor

    findings = doctor.run_checks(args.file, verify_host=getattr(args, 'verify_host', False))

    if args.json_output:
        json.dump(findings, sys.stdout)
    else:
        print("\nDiagnostics:")
        print("-" * 80)
        for f in findings:
            tag = f["severity"].upper().ljust(5)
            print(f"  [{tag}] ({f['category']}) {f['message']}")
            if f.get("fix"):
                print(f"          fix: {f['fix']}")
        print()

    if any(f["severity"] == "error" for f in findings):
        sys.exit(1)


# ---------------------------------------------------------------------------
# T2.2 — pull
# ---------------------------------------------------------------------------
def _saved_url(args, field):
    try:
        return vault.resolve(load_app_config(), field)
    except RequestError:
        _emit_error(args, {"error": "vault", "message": "Unlock the system keychain or replace the saved URL."}, EXIT_CONFIG)


def cmd_protect(args):
    """Move saved sync and webhook URLs to the system vault, preserving other fields."""
    try:
        vault.migrate(profile_store.CONFIG_PATH)
    except (RequestError, ValueError, OSError):
        _emit_error(args, {"error": "vault", "message": "Cannot protect URLs. Check the profile and system keychain."}, EXIT_CONFIG)
    print('{"protected": true}' if args.json_output else "URL protection enabled for this profile.")


def cmd_pull(args: argparse.Namespace) -> None:
    """Fetch a CSV from a URL into the shared path, with backup."""
    url = args.url or _saved_url(args, "shared_csv_url")
    if not url:
        payload = {"error": "no_url",
                   "message": "Pass a URL or set shared_csv_url in app_config.json"}
        if args.json_output:
            json.dump(payload, sys.stdout)
        else:
            print(payload["message"], file=sys.stderr)
        sys.exit(EXIT_CONFIG)

    from tnlx.infrastructure.local_files import MAX, atomic

    if not valid_https_url(url):
        _emit_error(args, {"error": "url", "message": "Source must use HTTPS."}, EXIT_CONFIG)
        return
    shared = Path(args.file or CSV_DEFAULT)
    try:
        with _urlopen(url, timeout=10.0) as resp:
            body = resp.read(MAX + 1)
    except OSError:
        _emit_error(args, {"error": "network", "message": "Could not download CSV."}, EXIT_SSH_FAIL)
        return
    if len(body) > MAX:
        _emit_error(args, {"error": "limit", "message": "CSV exceeds the size limit."}, EXIT_CONFIG)
        return
    if shared.is_symlink() or shared.with_suffix(shared.suffix + ".bak").is_symlink():
        _emit_error(args, {"error": "write", "message": "Source must be a local file."}, EXIT_CONFIG)
        return

    # Sanity-check the body by writing to a temp file and parsing it.
    import tempfile
    with tempfile.NamedTemporaryFile(
        delete=False, suffix=".csv", dir=str(shared.parent)
    ) as tmp:
        tmp_path = Path(tmp.name)
        tmp.write(body)
    rows, parse_err = load_document_rows(str(tmp_path))
    valid_rows = [r for r in rows if not r.get("_separator")]
    row_validation_err = next(
        (validate_tunnel_row(r) for r in valid_rows if validate_tunnel_row(r)),
        None,
    )
    if parse_err or not valid_rows or row_validation_err:
        tmp_path.unlink(missing_ok=True)
        payload = {
            "error": "invalid_csv",
            "message": (
                parse_err
                or row_validation_err
                or "no valid tunnel rows in response"
            ),
        }
        if args.json_output:
            json.dump(payload, sys.stdout)
        else:
            print(payload["message"], file=sys.stderr)
        sys.exit(EXIT_CONFIG)

    # All good — promote: back up the existing file, then swap in the new one.
    backup_path: Optional[Path] = None
    try:
        if shared.exists():
            backup_path = shared.with_suffix(shared.suffix + ".bak")
            atomic(backup_path, shared.read_bytes())
        atomic(shared, body)
    except (OSError, RequestError):
        _emit_error(args, {"error": "write", "message": "Could not update CSV."}, EXIT_CONFIG)
        return
    finally:
        tmp_path.unlink(missing_ok=True)

    payload = {
        "action": "pulled",
        "from": "https",
        "rows": len([r for r in rows if not r.get("_separator")]),
        "file": str(shared),
    }
    if backup_path is not None:
        payload["backup"] = str(backup_path)

    if args.json_output:
        json.dump(payload, sys.stdout)
    else:
        print(f"Pulled {payload['rows']} tunnel(s) via HTTPS -> {shared}")
        if backup_path is not None:
            print(f"  previous file backed up to {backup_path}")


# ---------------------------------------------------------------------------
# T2.3 / T2.4 — add / remove (shared helpers)
# ---------------------------------------------------------------------------
def _parse_remote_endpoint(remote: str) -> tuple[str, str]:
    """Split 'host:port' (host may be IP or hostname). Raise ValueError on bad input."""
    if ":" not in remote:
        raise ValueError(f"remote must be host:port, got {remote!r}")
    host, _, port = remote.rpartition(":")
    if not host or not port.isdigit() or not (1 <= int(port) <= 65535):
        raise ValueError(f"invalid remote endpoint {remote!r}")
    return host, port


def _emit_error(args, payload: dict, exit_code: int) -> None:
    if args.json_output:
        json.dump(payload, sys.stdout)
    else:
        print(payload.get("message") or payload.get("error", ""), file=sys.stderr)
    sys.exit(exit_code)


def cmd_add(args: argparse.Namespace) -> None:
    try:
        group, service = state.parse_target(args.target)
        if service is None:
            raise ValueError("add target must be GROUP/SERVICE")
    except ValueError as exc:
        _emit_error(
            args,
            {"error": "invalid_target", "message": str(exc)},
            EXIT_CONFIG,
        )

    try:
        remote_ip, remote_port = _parse_remote_endpoint(args.remote)
    except ValueError as exc:
        _emit_error(
            args,
            {"error": "invalid_remote", "message": str(exc)},
            EXIT_CONFIG,
        )

    row = {
        "grupo": group,
        "servico": service,
        "porta_local": str(args.local_port),
        "ip_remoto": remote_ip,
        "porta_remota": remote_port,
    }
    err = validate_tunnel_row(row)
    if err:
        _emit_error(
            args,
            {"error": "invalid_row", "message": err},
            EXIT_CONFIG,
        )

    shared_path = Path(args.file or CSV_DEFAULT)
    target_path = (
        shared_path if args.shared else default_local_overlay_path(str(shared_path))
    )

    # Duplicate detection considers shared + local combined view.
    manager = TunnelManager(str(shared_path))
    for t in manager.list_tunnels_json():
        if t["group"] == group and t["service"] == service:
            _emit_error(
                args,
                {
                    "error": "duplicate",
                    "group": group,
                    "service": service,
                    "message": f"{group}/{service} already exists",
                },
                EXIT_CONFIG,
            )

    existing, load_err = load_document_rows(str(target_path)) if target_path.exists() else ([], None)
    if load_err:
        _emit_error(
            args,
            {"error": "config", "message": load_err},
            EXIT_CONFIG,
        )
    new_rows = [r for r in existing if not r.get("_separator")] + [row]
    write_err = save_document_rows(str(target_path), new_rows)
    if write_err:
        _emit_error(
            args,
            {"error": "write_failed", "message": write_err},
            EXIT_CONFIG,
        )

    payload = {
        "action": "added",
        "group": group,
        "service": service,
        "local_port": int(args.local_port),
        "remote_ip": remote_ip,
        "remote_port": int(remote_port),
        "file": str(target_path),
    }
    if args.json_output:
        json.dump(payload, sys.stdout)
    else:
        print(
            f"Added {group}/{service} (localhost:{args.local_port} -> "
            f"{remote_ip}:{remote_port}) to {target_path}"
        )


def cmd_remove(args: argparse.Namespace) -> None:
    try:
        group, service = state.parse_target(args.target)
        if service is None:
            raise ValueError("remove target must be GROUP/SERVICE")
    except ValueError as exc:
        _emit_error(
            args,
            {"error": "invalid_target", "message": str(exc)},
            EXIT_CONFIG,
        )

    shared_path = Path(args.file or CSV_DEFAULT)
    target_path = (
        shared_path if args.shared else default_local_overlay_path(str(shared_path))
    )

    if not target_path.exists():
        payload = {
            "action": "noop",
            "reason": "not_found",
            "group": group,
            "service": service,
            "file": str(target_path),
        }
        if args.json_output:
            json.dump(payload, sys.stdout)
        else:
            print(f"{group}/{service} not present in {target_path}")
        return

    rows, load_err = load_document_rows(str(target_path))
    if load_err:
        _emit_error(
            args,
            {"error": "config", "message": load_err},
            EXIT_CONFIG,
        )

    before = [r for r in rows if not r.get("_separator")]
    after = [
        r for r in before
        if not (
            (r.get("grupo") or "").strip() == group
            and (r.get("servico") or "").strip() == service
        )
    ]
    if len(after) == len(before):
        payload = {
            "action": "noop", "reason": "not_found",
            "group": group, "service": service,
            "file": str(target_path),
        }
        if args.json_output:
            json.dump(payload, sys.stdout)
        else:
            print(f"{group}/{service} not present in {target_path}")
        return

    write_err = save_document_rows(str(target_path), after)
    if write_err:
        _emit_error(
            args,
            {"error": "write_failed", "message": write_err},
            EXIT_CONFIG,
        )

    payload = {
        "action": "removed",
        "group": group,
        "service": service,
        "file": str(target_path),
    }
    if args.json_output:
        json.dump(payload, sys.stdout)
    else:
        print(f"Removed {group}/{service} from {target_path}")


# ---------------------------------------------------------------------------
# T3.1 — export-skill
# ---------------------------------------------------------------------------
def _render_skill_markdown(tunnels: List[dict]) -> str:
    """Produce the SKILL.md body from the merged tunnel list. Deterministic."""
    lines: List[str] = [
        "---",
        "name: ssh-tunnels",
        "description: Local-port mapping for SSH tunnels managed by tnlx. Use when a localhost:PORT is unreachable or you need to look up which environment owns a port. Generated by `tnlx export-skill` — do not edit by hand.",
        "---",
        "",
        "# SSH tunnels (auto-generated)",
        "",
        "Local port mapping by environment. Regenerate with `tnlx export-skill` "
        "after editing `data/tuneis.csv` or `data/tuneis.local.csv`.",
        "",
    ]

    # Group tunnels by group, preserving the input order within each group.
    groups: dict[str, List[dict]] = {}
    for t in tunnels:
        groups.setdefault(t["group"], []).append(t)

    for group_name, items in groups.items():
        lines.append(f"## {group_name}")
        lines.append("")
        lines.append("| Service | Local | Remote |")
        lines.append("|---|---|---|")
        for t in items:
            lines.append(
                f"| `{t['service']}` | "
                f"`localhost:{t['local_port']}` | "
                f"`{t['remote_ip']}:{t['remote_port']}` |"
            )
        lines.append("")

    lines.extend([
        "## How to use",
        "",
        "When something on a local port doesn't respond, follow this sequence:",
        "",
        "1. `tnlx which <port> --json` — confirm which service is mapped to that port.",
        "2. `tnlx status -g <group> --json` — see if the tunnel is already up.",
        "3. `tnlx up <group>/<service> --json` — start it (idempotent).",
        "4. `tnlx check <group>/<service> --json` — verify reachability + latency.",
        "5. If anything fails, `tnlx doctor --json` returns a structured diagnosis.",
        "",
        "Exit codes are documented in `docs/llm-usage.md`. JSON output is the "
        "stable contract.",
        ""
    ])
    return "\n".join(lines)


def cmd_export_skill(args: argparse.Namespace) -> None:
    manager = TunnelManager(args.file or CSV_DEFAULT)
    tunnels = manager.list_tunnels_json()

    output_path = (
        Path(args.output) if args.output
        else Path.cwd() / ".claude" / "skills" / "ssh-tunnels" / "SKILL.md"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    body = _render_skill_markdown(tunnels)
    output_path.write_text(body, encoding="utf-8")

    payload = {
        "action": "exported",
        "path": str(output_path),
        "tunnels": len(tunnels),
    }
    if args.json_output:
        json.dump(payload, sys.stdout)
    else:
        print(f"Exported skill with {len(tunnels)} tunnels -> {output_path}")


# ---------------------------------------------------------------------------
# apex-lint — static validator for the 4 apex config JSONs
# ---------------------------------------------------------------------------
def cmd_apex_lint(args: argparse.Namespace) -> None:
    from tnlx import apex_lint, apex_report

    # Single file keeps the legacy single-report shape; multi-file includes the
    # cross-check unless --no-cross is set. Both normalise to (individual, cross)
    # so the HTML report and exit code share one code path.
    if len(args.files) == 1 and not args.no_cross:
        report = apex_lint.lint_file(args.files[0], file_type=args.type)
        individual, cross, payload = [report], None, report
        text = apex_lint.format_text(report)
    else:
        bundle = apex_lint.lint_files(args.files, cross=not args.no_cross)
        individual, cross, payload = bundle["individual"], bundle["cross"], bundle
        text = apex_lint.format_text_cross(bundle)

    if args.json_output:
        json.dump(payload, sys.stdout)
    else:
        print(text)

    errors, _ = apex_report.summarize_counts(individual, cross)

    # HTML report: written when --html is given or an open was requested. The
    # browser only opens when there are errors (that is the whole point).
    open_browser = apex_report.open_requested(
        args.open_report, os.environ.get("TNLX_APEX_OPEN"))
    if args.html is not None or open_browser:
        result = apex_report.emit_report(
            individual, cross, path=args.html, open_browser=open_browser,
            generated_label=time.strftime("Generated %Y-%m-%d %H:%M:%S"))
        if not args.json_output:
            msg = f"HTML report: {result['path']}"
            if result["opened"]:
                msg += " (opened in browser)"
            print(msg, file=sys.stderr)

    if errors > 0:
        sys.exit(1)


# ---------------------------------------------------------------------------
# T4.3 — web
# ---------------------------------------------------------------------------
def cmd_web(args: argparse.Namespace) -> None:
    """Serve the local web UI via uvicorn."""
    host = args.host
    if host not in ("127.0.0.1", "localhost", "::1"):
        msg = f"refusing to bind the web UI to non-loopback host {host!r}"
        if args.json_output:
            json.dump({"error": "bind_refused", "host": host, "message": msg},
                      sys.stdout)
        else:
            print(msg, file=sys.stderr)
        sys.exit(EXIT_CONFIG)
    try:
        import uvicorn

        from tnlx.web import create_app
    except ImportError as exc:
        msg = (
            f"web UI requires the optional 'web' extra: pip install 'tnlx[web]'  "
            f"(missing module: {exc.name})"
        )
        if args.json_output:
            json.dump({"error": "missing_dependency", "message": msg}, sys.stdout)
        else:
            print(msg, file=sys.stderr)
        sys.exit(EXIT_CONFIG)

    app = create_app(csv_path=args.file or CSV_DEFAULT)
    if args.json_output:
        json.dump({
            "action": "serving",
            "url": f"http://{args.host}:{args.port}/",
            "csv_path": args.file or CSV_DEFAULT,
        }, sys.stdout)
        sys.stdout.write("\n")
        sys.stdout.flush()
    else:
        print(f"tnlx web -> http://{args.host}:{args.port}/")
    bind_host = "127.0.0.1" if host == "localhost" else host
    uvicorn.run(app, host=bind_host, port=args.port, log_level="warning", proxy_headers=False)


# ---------------------------------------------------------------------------
# T4.2 — watch
# ---------------------------------------------------------------------------
def cmd_watch(args: argparse.Namespace) -> None:
    """Periodically snapshot tunnel state, emit JSONL events and call webhook."""
    from tnlx import watcher

    webhook = args.webhook or _saved_url(args, "webhook_url")

    def _emit(event: dict) -> None:
        sys.stdout.write(json.dumps(event) + "\n")
        sys.stdout.flush()

    watcher.run_watch(
        csv_path=args.file or CSV_DEFAULT,
        interval=int(args.interval),
        webhook=webhook,
        once=bool(args.once),
        iterations=args.iterations if args.iterations else None,
        group=args.group,
        on_event=_emit,
    )


# ---------------------------------------------------------------------------
# T4.1 — wizard
# ---------------------------------------------------------------------------
def cmd_wizard(args: argparse.Namespace) -> None:
    """Interactive Q&A — humans only. LLM agents use `add`/`pull` instead."""
    from tnlx import wizard

    try:
        summary = wizard.run(
            csv_path=args.file or CSV_DEFAULT,
            dry_run=bool(getattr(args, "dry_run", False)),
        )
    except (RequestError, ValueError, OSError):
        _emit_error(args, {"error": "profile", "message": "Setup failed. Check the profile and system keychain."}, EXIT_CONFIG)
    if args.json_output:
        json.dump(summary, sys.stdout)
    else:
        print(
            f"\nSetup complete. ssh_host={summary['ssh_host']!r}, "
            f"tunnels added: {summary['tunnels_added']}"
        )


# ---------------------------------------------------------------------------
# Parser builders
# ---------------------------------------------------------------------------
def _add_common_args(
    parser: argparse.ArgumentParser,
    *,
    with_filters: bool = True,
) -> None:
    parser.add_argument(
        "-f",
        "--file",
        default=CSV_DEFAULT,
        help="CSV file with tunnel configuration (default: data/tuneis.csv)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON on stdout (LLM-friendly).",
    )
    if with_filters:
        parser.add_argument(
            "-g",
            "--group",
            help="Filter by group (e.g., DEV, TST, PP, PRD)",
        )
        parser.add_argument(
            "-n",
            "--name",
            help="Filter by service name",
        )


def build_modern_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tnlx",
        description="SSH Tunnel Manager — LLM-friendly CLI for port-forwarding.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Inspection:
  list     List configured tunnels (shared + per-user overlay merged)
  status   Show which configured tunnels are actually running
  which    Reverse lookup: which service uses a given local port
  check    TCP-probe a tunnel's local port, report latency

Lifecycle:
  up       Start a tunnel (idempotent — no-op if already up)
  down     Stop a tunnel (terminate, then kill on timeout)

Configuration:
  add      Add a tunnel to the local overlay (or --shared CSV)
  remove   Remove a tunnel from the local overlay (or --shared CSV)
  pull     Sync the shared CSV from a remote URL (with backup)
  doctor   Run diagnostic checks (ssh, key, csv, port conflicts)
  export-skill   Render the current config as a Claude Code skill

Common flags: --json (LLM-friendly output), -f FILE (CSV path)
""",
    )

    sub = parser.add_subparsers(dest="cmd", metavar="<command>")

    protect = sub.add_parser("protect", help="Protect saved URLs in the system keychain")
    protect.add_argument("--json", action="store_true", dest="json_output")
    protect.set_defaults(func=cmd_protect)

    p_list = sub.add_parser("list", help="List configured tunnels")
    _add_common_args(p_list)
    p_list.set_defaults(func=cmd_list)

    p_status = sub.add_parser("status", help="Show running tunnel state")
    _add_common_args(p_status)
    p_status.set_defaults(func=cmd_status)

    p_up = sub.add_parser("up", help="Start a tunnel (idempotent)")
    _add_common_args(p_up, with_filters=False)
    p_up.add_argument("target", help="GROUP or GROUP/SERVICE")
    p_up.set_defaults(func=cmd_up)

    p_down = sub.add_parser("down", help="Stop a tunnel")
    _add_common_args(p_down, with_filters=False)
    p_down.add_argument("target", help="GROUP or GROUP/SERVICE")
    p_down.set_defaults(func=cmd_down)

    p_which = sub.add_parser(
        "which", help="Reverse lookup: which service uses a port"
    )
    _add_common_args(p_which, with_filters=False)
    p_which.add_argument("port", type=int, help="Local port number")
    p_which.set_defaults(func=cmd_which)

    p_check = sub.add_parser("check", help="Test reachability of a tunnel")
    _add_common_args(p_check, with_filters=False)
    p_check.add_argument("target", help="GROUP/SERVICE")
    p_check.set_defaults(func=cmd_check)

    p_doctor = sub.add_parser("doctor", help="Run diagnostic checks")
    _add_common_args(p_doctor, with_filters=False)
    p_doctor.add_argument("--verify-host", action="store_true", help="Test SSH authentication to the configured host")
    p_doctor.set_defaults(func=cmd_doctor)

    p_pull = sub.add_parser(
        "pull", help="Sync the shared CSV from a remote URL (with backup)"
    )
    _add_common_args(p_pull, with_filters=False)
    p_pull.add_argument(
        "url",
        nargs="?",
        help="URL to fetch (defaults to shared_csv_url in app_config.json)",
    )
    p_pull.set_defaults(func=cmd_pull)

    p_add = sub.add_parser(
        "add", help="Add a tunnel row to the local overlay (or --shared CSV)"
    )
    _add_common_args(p_add, with_filters=False)
    p_add.add_argument("target", help="GROUP/SERVICE")
    p_add.add_argument(
        "--local-port", type=int, required=True, dest="local_port",
        help="Local port (1-65535)",
    )
    p_add.add_argument(
        "--remote", required=True,
        help="Remote endpoint host:port (e.g. 192.0.2.1:5601)",
    )
    p_add.add_argument(
        "--shared", action="store_true",
        help="Write to the shared CSV instead of the local overlay",
    )
    p_add.set_defaults(func=cmd_add)

    p_remove = sub.add_parser(
        "remove",
        help="Remove a tunnel row from the local overlay (or --shared CSV)",
    )
    _add_common_args(p_remove, with_filters=False)
    p_remove.add_argument("target", help="GROUP/SERVICE")
    p_remove.add_argument(
        "--shared", action="store_true",
        help="Remove from the shared CSV instead of the local overlay",
    )
    p_remove.set_defaults(func=cmd_remove)

    p_export = sub.add_parser(
        "export-skill",
        help="Render the current tunnel config as a Claude Code skill",
    )
    _add_common_args(p_export, with_filters=False)
    p_export.add_argument(
        "-o", "--output",
        help="Path to write SKILL.md (default: .claude/skills/ssh-tunnels/SKILL.md)",
    )
    p_export.set_defaults(func=cmd_export_skill)

    p_wizard = sub.add_parser(
        "wizard", help="Interactive setup for ssh_host, identity, and tunnels"
    )
    _add_common_args(p_wizard, with_filters=False)
    p_wizard.add_argument(
        "--dry-run", action="store_true", dest="dry_run",
        help="Walk through prompts but write nothing",
    )
    p_wizard.set_defaults(func=cmd_wizard)

    p_watch = sub.add_parser(
        "watch", help="Periodically check tunnel state; POST changes to a webhook"
    )
    _add_common_args(p_watch, with_filters=False)
    p_watch.add_argument(
        "--interval", type=int, default=60,
        help="Seconds between snapshots (default: 60)",
    )
    p_watch.add_argument(
        "--webhook",
        help="URL to POST each state_change event (defaults to webhook_url in app_config)",
    )
    p_watch.add_argument("-g", "--group", help="Limit to one group")
    p_watch.add_argument(
        "--once", action="store_true",
        help="Take a single snapshot and exit",
    )
    p_watch.add_argument(
        "--iterations", type=int, default=0,
        help="Stop after N iterations (0 = run until Ctrl+C)",
    )
    p_watch.set_defaults(func=cmd_watch)

    p_web = sub.add_parser(
        "web", help="Serve the local web UI (HTMX + Tailwind)"
    )
    _add_common_args(p_web, with_filters=False)
    p_web.add_argument("--host", default="127.0.0.1")
    p_web.add_argument("--port", type=int, default=18080)
    p_web.add_argument(
        "--allow-remote", action="store_true",
        help=argparse.SUPPRESS)
    p_web.set_defaults(func=cmd_web)

    p_apexlint = sub.add_parser(
        "apex-lint",
        help="Static validator for apex config JSONs — catches the same bugs apex rejects",
    )
    p_apexlint.add_argument(
        "files", nargs="+",
        help="One or more JSON files (netw/comm/tech/list)",
    )
    p_apexlint.add_argument(
        "--type",
        choices=["network", "commercial_offer", "technical_parameters", "list_actions"],
        help="Force a file type (otherwise auto-detected from filename)",
    )
    p_apexlint.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Emit machine-readable JSON",
    )
    p_apexlint.add_argument(
        "--no-cross", action="store_true",
        help="Skip cross-file validation (always per-file only)",
    )
    p_apexlint.add_argument(
        "--html", metavar="PATH", default=None,
        help="Write a standalone HTML report to PATH",
    )
    p_apexlint.add_argument(
        "--open", action="store_true", dest="open_report",
        help="Open the HTML report in the browser when there are errors "
             "(temp file unless --html PATH is given; also TNLX_APEX_OPEN=1)",
    )
    p_apexlint.set_defaults(func=cmd_apex_lint)

    return parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    parser = build_modern_parser()
    args = parser.parse_args(argv)

    if not getattr(args, "cmd", None):
        parser.print_help()
        return EXIT_OK

    args.func(args)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
