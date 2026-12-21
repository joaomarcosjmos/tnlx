"""Tests for the up/down lifecycle subcommands (Tier 1 — T1.4 and T1.5)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from tnlx import cli, state
from tnlx.application import tunnels
from tnlx.state import parse_target

REPO_ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = None  # Set by the isolated test profile.


# ---------------------------------------------------------------------------
# parse_target
# ---------------------------------------------------------------------------
class TestParseTarget:
    def test_group_only(self):
        assert parse_target("DEV") == ("DEV", None)

    def test_group_and_service(self):
        assert parse_target("DEV/mongo") == ("DEV", "mongo")

    def test_strips_whitespace(self):
        assert parse_target("  DEV / mongo  ") == ("DEV", "mongo")

    def test_rejects_empty(self):
        with pytest.raises(ValueError):
            parse_target("")

    def test_rejects_double_slash(self):
        with pytest.raises(ValueError):
            parse_target("DEV/mongo/extra")


# ---------------------------------------------------------------------------
# cmd_up
# ---------------------------------------------------------------------------
class FakeTunnel:
    """Substitutes Tunnel.start_detached during tests."""
    def __init__(self, *, should_succeed=True, pid=9999, err=""):
        self.should_succeed = should_succeed
        self.pid = pid
        self.err = err
        self.start_calls = 0

    def __call__(self, *args, **kwargs):
        # Returned object exposes .start_detached()
        self.start_calls += 1
        return _FakeTunnelInstance(self)


class _FakeTunnelInstance:
    def __init__(self, parent: FakeTunnel):
        self.parent = parent

    def start_detached(self):
        if self.parent.should_succeed:
            return True, "", self.parent.pid
        return False, self.parent.err, None


def _args_up(target, **overrides):
    base = dict(file=str(CSV_PATH), json_output=True, target=target)
    base.update(overrides)
    return argparse.Namespace(**base)


class TestCmdUpIdempotent:
    def test_starts_tunnel_when_down(self, capsys, monkeypatch):
        monkeypatch.setattr("tnlx.sessions.port_busy", lambda port: False)
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        fake = FakeTunnel(pid=4242)
        monkeypatch.setattr(tunnels, "Tunnel", fake)

        cli.cmd_up(_args_up("DEV/mongo"))
        payload = json.loads(capsys.readouterr().out)
        assert isinstance(payload, list)
        assert len(payload) == 1
        item = payload[0]
        assert item["service"] == "mongo"
        assert item["action"] == "started"
        assert item["pid"] == 4242
        assert fake.start_calls == 1

    def test_noop_when_already_up(self, capsys, monkeypatch):
        # Pretend DEV/mongo is already running with matching remote.
        monkeypatch.setattr(
            state, "list_running_tunnels",
            lambda: [
                {"pid": 1234, "local_port": 17017,
                 "remote_ip": "192.0.2.2", "remote_port": 27017}
            ],
        )
        fake = FakeTunnel()
        monkeypatch.setattr(tunnels, "Tunnel", fake)

        cli.cmd_up(_args_up("DEV/mongo"))
        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["action"] == "noop"
        assert payload[0]["reason"] == "already_up"
        assert payload[0]["pid"] == 1234
        assert fake.start_calls == 0

    def test_conflict_reports_port_in_use(self, capsys, monkeypatch):
        # Different remote on the same local port → conflict.
        monkeypatch.setattr(
            state, "list_running_tunnels",
            lambda: [
                {"pid": 999, "local_port": 17017,
                 "remote_ip": "192.0.2.10", "remote_port": 22}
            ],
        )
        fake = FakeTunnel()
        monkeypatch.setattr(tunnels, "Tunnel", fake)

        with pytest.raises(SystemExit) as exc:
            cli.cmd_up(_args_up("DEV/mongo"))
        assert exc.value.code == cli.EXIT_PORT_BUSY

        payload = json.loads(capsys.readouterr().out)
        # Single result on the array, but exit was non-zero so consumers know to inspect.
        assert payload[0]["error"] == "port_in_use"
        assert payload[0]["port"] == 17017
        assert payload[0]["holder_pid"] == 999
        assert fake.start_calls == 0

    def test_group_target_starts_all_group_members(
        self, capsys, monkeypatch
    ):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        monkeypatch.setattr("tnlx.sessions.port_busy", lambda port: False)
        fake = FakeTunnel(pid=5000)
        monkeypatch.setattr(tunnels, "Tunnel", fake)

        cli.cmd_up(_args_up("DEVOPS"))  # DEVOPS group has 2 tunnels in the CSV
        payload = json.loads(capsys.readouterr().out)
        assert len(payload) >= 2
        assert all(item["action"] in ("started", "noop") for item in payload)
        assert fake.start_calls >= 2

    def test_missing_target_returns_not_found(self, capsys, monkeypatch):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        monkeypatch.setattr(tunnels, "Tunnel", FakeTunnel())

        with pytest.raises(SystemExit) as exc:
            cli.cmd_up(_args_up("DEV/nonexistent"))
        assert exc.value.code == cli.EXIT_NOT_FOUND
        payload = json.loads(capsys.readouterr().out)
        assert payload["error"] == "target_not_found"

    def test_failed_start_returns_ssh_fail(self, capsys, monkeypatch):
        monkeypatch.setattr("tnlx.sessions.port_busy", lambda port: False)
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        fake = FakeTunnel(should_succeed=False, err="Connection refused")
        monkeypatch.setattr(tunnels, "Tunnel", fake)

        with pytest.raises(SystemExit) as exc:
            cli.cmd_up(_args_up("DEV/mongo"))
        assert exc.value.code == cli.EXIT_SSH_FAIL
        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["action"] == "failed"
        assert "Connection refused" in payload[0]["error"]


# ---------------------------------------------------------------------------
# cmd_down
# ---------------------------------------------------------------------------
def _args_down(target, **overrides):
    base = dict(file=str(CSV_PATH), json_output=True, target=target)
    base.update(overrides)
    return argparse.Namespace(**base)


class TestCmdDown:
    def test_stops_running_tunnel(self, capsys, monkeypatch):
        monkeypatch.setattr(
            state, "list_running_tunnels",
            lambda: [
                {"pid": 4242, "local_port": 17017,
                 "remote_ip": "192.0.2.2", "remote_port": 27017}
            ],
        )
        killed = []
        monkeypatch.setattr(
            "tnlx.sessions.stop",
            lambda source, row: (killed.append(row["pid"]) or ("stopped", None)) if row["pid"] else ("noop", "already_down"),
        )

        cli.cmd_down(_args_down("DEV/mongo"))
        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["action"] == "stopped"
        assert payload[0]["pid"] == 4242
        assert killed == [4242]

    def test_noop_when_already_down(self, capsys, monkeypatch):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        called = []
        monkeypatch.setattr(
            state, "stop_tunnel_by_pid",
            lambda pid: called.append(pid) or True,
        )

        cli.cmd_down(_args_down("DEV/mongo"))
        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["action"] == "noop"
        assert payload[0]["reason"] == "already_down"
        assert called == []

    def test_group_target_stops_all_running(self, capsys, monkeypatch):
        monkeypatch.setattr(
            state, "list_running_tunnels",
            lambda: [
                {"pid": 100, "local_port": 1337,
                 "remote_ip": "192.0.2.8", "remote_port": 1337},
                {"pid": 101, "local_port": 17017,
                 "remote_ip": "192.0.2.2", "remote_port": 27017},
            ],
        )
        killed = []
        monkeypatch.setattr(
            "tnlx.sessions.stop",
            lambda source, row: (killed.append(row["pid"]) or ("stopped", None)) if row["pid"] else ("noop", "already_down"),
        )

        cli.cmd_down(_args_down("DEV"))
        payload = json.loads(capsys.readouterr().out)
        # DEV has many tunnels; only the two we marked running should be stopped.
        stopped = [p for p in payload if p["action"] == "stopped"]
        assert len(stopped) == 2
        assert set(killed) == {100, 101}

    def test_missing_target_returns_not_found(self, capsys, monkeypatch):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        monkeypatch.setattr(state, "stop_tunnel_by_pid", lambda pid: True)

        with pytest.raises(SystemExit) as exc:
            cli.cmd_down(_args_down("DEV/nonexistent"))
        assert exc.value.code == cli.EXIT_NOT_FOUND
        payload = json.loads(capsys.readouterr().out)
        assert payload["error"] == "target_not_found"
