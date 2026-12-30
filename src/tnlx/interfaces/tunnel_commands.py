"""Shared profile and command contracts for the terminal and MCP adapters."""

from dataclasses import dataclass
from pathlib import Path

from tnlx.infrastructure.profile_store import load_app_config
from tnlx.application.tunnels import inspect_forwards, start_batch, stop_batch
from tnlx.constants import SSH_HOST_DEFAULT
from tnlx.infrastructure.csv_catalog import default_local_overlay_path, load_tunnels_from_csv, load_tunnels_layered
from tnlx.infrastructure.openssh import Tunnel
from tnlx.state import parse_target

EXIT_OK = 0
EXIT_NOT_FOUND = 2  # also used for "not implemented" stubs until full impl lands
EXIT_SSH_FAIL = 3
EXIT_PORT_BUSY = 4
EXIT_CONFIG = 5


class TunnelManager:
    def __init__(
        self,
        csv_path: str,
        local_csv_path: str | None = None,
    ):
        self.csv_path = Path(csv_path)
        # Per-user overlay discovery: explicit arg > sibling tuneis.local.csv > none.
        if local_csv_path:
            self.local_csv_path: Path | None = Path(local_csv_path)
        else:
            candidate = default_local_overlay_path(str(self.csv_path))
            self.local_csv_path = candidate if candidate.exists() else None

        cfg = self.config = load_app_config()
        self.ssh_host = cfg.get("ssh_host") or SSH_HOST_DEFAULT
        self.ssh_identity_file = (cfg.get("ssh_identity_file") or "").strip() or None
        self.tunnels: list[Tunnel] = []

    def load_tunnels(self, group: str | None = None, service: str | None = None) -> list[Tunnel]:
        tunnels, error = self._read_tunnels(group, service)
        if error:
            print(f"Error: {error}")
        return tunnels

    def _read_tunnels(self, group, service):
        if self.local_csv_path is not None:
            tunnels, err = load_tunnels_layered(
                str(self.csv_path),
                str(self.local_csv_path),
                self.ssh_host,
                self.ssh_identity_file,
            )
        else:
            tunnels, err = load_tunnels_from_csv(
                str(self.csv_path),
                self.ssh_host,
                self.ssh_identity_file,
            )
        if err:
            return [], err

        out: list[Tunnel] = []
        for t in tunnels:
            if group and t.group != group:
                continue
            if service and t.service != service:
                continue
            out.append(t)
        return out, None

    def list_tunnels(self, group: str | None = None, service: str | None = None):
        tunnels = self.load_tunnels(group, service)
        if not tunnels:
            print("No tunnels found.")
            return

        print("\nAvailable tunnels:")
        print("-" * 80)
        current_group = None
        for tunnel in tunnels:
            if current_group != tunnel.group:
                current_group = tunnel.group
                print(f"\n[{current_group}]")
            print(
                f"  {tunnel.service:12} : localhost:{tunnel.local_port:6} -> "
                f"{tunnel.remote_ip}:{tunnel.remote_port}"
            )
        print()

    def list_tunnels_json(self, group: str | None = None, service: str | None = None) -> list[dict]:
        """Return tunnels as a JSON-serialisable list (LLM-friendly output)."""
        return self._rows(self.load_tunnels(group, service))

    def read_selection(self, group=None, service=None):
        tunnels, error = self._read_tunnels(group, service)
        return self._rows(tunnels), error

    @staticmethod
    def _rows(tunnels):
        return [
            {
                "group": t.group,
                "service": t.service,
                "local_port": int(t.local_port),
                "remote_ip": t.remote_ip,
                "remote_port": int(t.remote_port),
            }
            for t in tunnels
        ]

    def start_tunnels(self, group: str | None = None, service: str | None = None) -> bool:
        tunnels = self.load_tunnels(group, service)
        if not tunnels:
            print("No tunnels found matching the criteria.")
            return False

        print(f"\nStarting {len(tunnels)} tunnel(s)...")
        for tunnel in tunnels:
            print(f"  - {tunnel}")
            ok, msg = tunnel.start()
            if ok:
                self.tunnels.append(tunnel)
            else:
                print(f"    Failed to start: {msg}")

        if self.tunnels:
            print(f"\n{len(self.tunnels)} tunnel(s) active.")
            return True
        return False

    def stop_all(self):
        for tunnel in self.tunnels:
            tunnel.stop()
        self.tunnels.clear()
        print("\nAll tunnels stopped.")


@dataclass(frozen=True)
class CommandResult:
    payload: list[dict] | dict
    exit_code: int = EXIT_OK
    diagnostic: str | None = None


def status(file, group=None, service=None):
    rows, diagnostic = TunnelManager(file).read_selection(group, service)
    return CommandResult(inspect_forwards(rows), diagnostic=diagnostic)


def _blocked(target, group, operation):
    action = "start" if operation == "up" else "stop"
    return CommandResult(
        {
            "error": "group_blocked",
            "target": target,
            "message": f"{group} is in TNLX_MCP_BLOCK_GROUPS; refusing to {action} via MCP",
        },
        EXIT_CONFIG,
    )


def lifecycle(operation, file, target, *, denied_groups=(), approve=None):
    if operation not in ("up", "down"):
        raise ValueError("Invalid tunnel operation")
    requested_group = target.split("/", 1)[0]
    if requested_group.strip().upper() in denied_groups:
        return _blocked(target, requested_group, operation)
    try:
        group, service = parse_target(target)
    except ValueError as exc:
        return CommandResult({"error": "invalid_target", "message": str(exc)}, EXIT_CONFIG)

    manager = TunnelManager(file)
    rows, diagnostic = manager.read_selection(group, service)
    # Check the resolved selection before making any change, including for a group batch.
    for row in rows:
        if row["group"].strip().upper() in denied_groups:
            return _blocked(target, row["group"], operation)
    if not rows:
        return CommandResult(
            {"error": "target_not_found", "target": target}, EXIT_NOT_FOUND, diagnostic
        )
    if approve is not None and not approve(rows):
        return CommandResult({"error": "approval_denied", "target": target}, EXIT_CONFIG)
    if operation == "down":
        results = stop_batch(rows, source=manager.csv_path)
        return CommandResult(results, diagnostic=diagnostic)
    results = start_batch(rows, source=manager.csv_path, config=manager.config)
    if any(item.get("error") == "port_in_use" and "holder_pid" in item for item in results):
        exit_code = EXIT_PORT_BUSY
    elif any(item.get("action") == "failed" for item in results):
        exit_code = EXIT_SSH_FAIL
    else:
        exit_code = EXIT_OK
    return CommandResult(results, exit_code, diagnostic)
