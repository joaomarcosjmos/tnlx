"""Tests for tunnel state inspection (Tier 1 — T1.3)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from tnlx import cli, state
from tnlx.state import (
    list_running_tunnels,
    match_against_config,
    parse_ssh_forward_args,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = None  # Set by the isolated test profile.


# ---------------------------------------------------------------------------
# Pure parser: extract -L forwards from an ssh command line
# ---------------------------------------------------------------------------
class TestParseSshForwardArgs:
    def test_extracts_single_L(self):
        cmdline = ["ssh", "-N", "-L", "17017:192.0.2.2:27017", "user@host"]
        result = parse_ssh_forward_args(cmdline)
        assert result == [
            {"local_port": 17017, "remote_ip": "192.0.2.2", "remote_port": 27017}
        ]

    def test_extracts_multiple_L(self):
        cmdline = [
            "ssh", "-N",
            "-L", "17017:192.0.2.2:27017",
            "-L", "15432:192.0.2.3:5432",
            "user@host",
        ]
        result = parse_ssh_forward_args(cmdline)
        assert len(result) == 2
        assert result[1]["local_port"] == 15432

    def test_handles_glued_L_flag(self):
        """ssh accepts both '-L 17017:...' and '-L17017:...'."""
        cmdline = ["ssh", "-L17017:192.0.2.2:27017", "user@host"]
        result = parse_ssh_forward_args(cmdline)
        assert result == [
            {"local_port": 17017, "remote_ip": "192.0.2.2", "remote_port": 27017}
        ]

    def test_ignores_non_ssh_cmdlines(self):
        assert parse_ssh_forward_args(["python", "-m", "http.server"]) == []
        assert parse_ssh_forward_args([]) == []

    def test_ignores_malformed_L_value(self):
        cmdline = ["ssh", "-L", "garbage", "host"]
        assert parse_ssh_forward_args(cmdline) == []

    def test_extracts_bind_address_forward(self):
        """ssh -L bind_addr:local:host:port must still be parsed."""
        cmdline = ["ssh", "-L", "127.0.0.1:17017:192.0.2.2:27017", "host"]
        assert parse_ssh_forward_args(cmdline) == [
            {"local_port": 17017, "remote_ip": "192.0.2.2", "remote_port": 27017}]

    def test_extracts_ipv6_remote(self):
        cmdline = ["ssh", "-L", "17017:[::1]:27017", "host"]
        assert parse_ssh_forward_args(cmdline) == [
            {"local_port": 17017, "remote_ip": "::1", "remote_port": 27017}]


# ---------------------------------------------------------------------------
# Pure joiner: configured tunnels × running ssh processes
# ---------------------------------------------------------------------------
class TestMatchAgainstConfig:
    def _cfg(self, **overrides):
        base = {
            "group": "DEV", "service": "mongo",
            "local_port": 17017, "remote_ip": "192.0.2.2", "remote_port": 27017,
        }
        base.update(overrides)
        return base

    def _run(self, **overrides):
        base = {
            "pid": 1234, "local_port": 17017,
            "remote_ip": "192.0.2.2", "remote_port": 27017,
        }
        base.update(overrides)
        return base

    def test_marks_configured_tunnel_up(self):
        result = match_against_config([self._cfg()], [self._run()])
        assert result[0]["state"] == "up"
        assert result[0]["pid"] == 1234

    def test_marks_down_when_nothing_running(self):
        result = match_against_config([self._cfg()], [])
        assert result[0]["state"] == "down"
        assert result[0]["pid"] is None

    def test_same_local_port_different_remote_is_conflict(self):
        result = match_against_config(
            [self._cfg()],
            [self._run(remote_ip="192.0.2.10", remote_port=22, pid=999)],
        )
        assert result[0]["state"] == "conflict"
        assert result[0]["pid"] == 999

    def test_preserves_config_fields(self):
        result = match_against_config([self._cfg()], [self._run()])
        assert result[0]["group"] == "DEV"
        assert result[0]["service"] == "mongo"
        assert result[0]["remote_ip"] == "192.0.2.2"


# ---------------------------------------------------------------------------
# Integration: cmd_status with monkeypatched process inspection
# ---------------------------------------------------------------------------
class TestCmdStatus:
    def _args(self, **overrides):
        base = dict(
            file=str(CSV_PATH),
            json_output=True,
            group=None,
            name=None,
        )
        base.update(overrides)
        return argparse.Namespace(**base)

    def test_status_json_all_down_when_no_ssh_processes(
        self, capsys, monkeypatch
    ):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        cli.cmd_status(self._args())
        payload = json.loads(capsys.readouterr().out)
        assert isinstance(payload, list)
        assert len(payload) > 0
        assert all(item["state"] == "down" for item in payload)
        assert all(item["pid"] is None for item in payload)

    def test_status_json_marks_one_up(self, capsys, monkeypatch):
        # Pick the DEV/mongo entry from the test CSV and pretend it's running.
        fake_running = [
            {"pid": 4242, "local_port": 17017,
             "remote_ip": "192.0.2.2", "remote_port": 27017}
        ]
        monkeypatch.setattr(state, "list_running_tunnels", lambda: fake_running)
        cli.cmd_status(self._args())
        payload = json.loads(capsys.readouterr().out)
        ups = [p for p in payload if p["state"] == "up"]
        assert len(ups) == 1
        assert ups[0]["service"] == "mongo"
        assert ups[0]["pid"] == 4242

    def test_status_respects_group_filter(self, capsys, monkeypatch):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        cli.cmd_status(self._args(group="DEV"))
        payload = json.loads(capsys.readouterr().out)
        assert all(p["group"] == "DEV" for p in payload)

    def test_status_text_mode_renders_human_summary(
        self, capsys, monkeypatch
    ):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        cli.cmd_status(self._args(json_output=False))
        out = capsys.readouterr().out
        # Loose check: human output mentions at least one known group.
        assert "DEV" in out


# ---------------------------------------------------------------------------
# Sanity check on the real psutil-backed listing — must not crash.
# (No assertion about contents — they depend on host state.)
# ---------------------------------------------------------------------------
class TestListRunningTunnelsSmoke:
    def test_runs_without_error_and_returns_list(self):
        result = list_running_tunnels()
        assert isinstance(result, list)
        for item in result:
            assert {"pid", "local_port", "remote_ip", "remote_port"}.issubset(item)


# ---------------------------------------------------------------------------
# stop_tunnel_by_pid must not kill a recycled/foreign pid that is not ssh
# ---------------------------------------------------------------------------
class TestStopTunnelByPid:
    def test_refuses_non_ssh_process(self, monkeypatch):
        class FakeProc:
            def __init__(self, pid):
                self.pid = pid

            def name(self):
                return "notepad.exe"

            def cmdline(self):
                return ["notepad.exe"]

            def terminate(self):
                raise AssertionError("must not terminate a non-ssh process")

        monkeypatch.setattr(state.psutil, "Process", lambda pid: FakeProc(pid))
        assert state.stop_tunnel_by_pid(4321) is False

    def test_kills_ssh_process(self, monkeypatch):
        events = []

        class FakeProc:
            def __init__(self, pid):
                self.pid = pid

            def name(self):
                return "ssh.exe"

            def cmdline(self):
                return ["ssh", "-L", "1:x:2", "host"]

            def terminate(self):
                events.append("term")

            def wait(self, timeout=None):
                return 0

            def kill(self):
                events.append("kill")

        monkeypatch.setattr(state.psutil, "Process", lambda pid: FakeProc(pid))
        assert state.stop_tunnel_by_pid(4321) is True
        assert "term" in events

    def test_missing_pid_returns_false(self, monkeypatch):
        def raise_nsp(pid):
            raise state.psutil.NoSuchProcess(pid)

        monkeypatch.setattr(state.psutil, "Process", raise_nsp)
        assert state.stop_tunnel_by_pid(4321) is False


# ---------------------------------------------------------------------------
# cmd_down must never kill a foreign ssh tunnel that merely collides on port
# ---------------------------------------------------------------------------
class TestCmdDownSafety:
    def _args(self, target, **ov):
        base = dict(file=str(CSV_PATH), json_output=True, target=target)
        base.update(ov)
        return argparse.Namespace(**base)

    def test_down_skips_conflicting_foreign_tunnel(self, capsys, monkeypatch):
        # DEV/mongo is 17017 -> 192.0.2.2:27017; a foreign ssh holds 17017
        # forwarding elsewhere (conflict). down must NOT kill it.
        fake_running = [{"pid": 777, "local_port": 17017,
                         "remote_ip": "192.0.2.10", "remote_port": 22}]
        monkeypatch.setattr(state, "list_running_tunnels", lambda: fake_running)
        killed = []
        monkeypatch.setattr(state, "stop_tunnel_by_pid",
                            lambda pid, **k: killed.append(pid) or True)
        cli.cmd_down(self._args("DEV/mongo"))
        payload = json.loads(capsys.readouterr().out)
        assert killed == []
        assert payload[0].get("reason") == "conflict"

    def test_down_preserves_unregistered_matching_tunnel(self, capsys, monkeypatch):
        fake_running = [{"pid": 4242, "local_port": 17017,
                         "remote_ip": "192.0.2.2", "remote_port": 27017}]
        monkeypatch.setattr(state, "list_running_tunnels", lambda: fake_running)
        killed = []
        monkeypatch.setattr(state, "stop_tunnel_by_pid",
                            lambda pid, **k: killed.append(pid) or True)
        cli.cmd_down(self._args("DEV/mongo"))
        payload = json.loads(capsys.readouterr().out)
        assert killed == []
        assert payload[0]["reason"] == "unsafe"
