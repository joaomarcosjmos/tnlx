"""Tests for the introspection subcommands (Tier 1 — T1.6 `which`, T1.7 `check`)."""

from __future__ import annotations

import argparse
import json
import socket
from pathlib import Path

import pytest

from tnlx import cli, state

REPO_ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = None  # Set by the isolated test profile.


# ---------------------------------------------------------------------------
# which <port>
# ---------------------------------------------------------------------------
def _args_which(port, **overrides):
    base = dict(file=str(CSV_PATH), json_output=True, port=port)
    base.update(overrides)
    return argparse.Namespace(**base)


class TestCmdWhich:
    def test_port_mapped_and_up(self, capsys, monkeypatch):
        # 17017 = DEV/mongo in the test CSV
        monkeypatch.setattr(
            state, "list_running_tunnels",
            lambda: [
                {"pid": 5555, "local_port": 17017,
                 "remote_ip": "192.0.2.2", "remote_port": 27017}
            ],
        )
        cli.cmd_which(_args_which(17017))
        payload = json.loads(capsys.readouterr().out)
        # Could be single dict or list-of-one; we accept both shapes for now.
        if isinstance(payload, list):
            assert len(payload) == 1
            payload = payload[0]
        assert payload["service"] == "mongo"
        assert payload["group"] == "DEV"
        assert payload["state"] == "up"
        assert payload["pid"] == 5555

    def test_port_mapped_but_down(self, capsys, monkeypatch):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        cli.cmd_which(_args_which(17017))
        payload = json.loads(capsys.readouterr().out)
        if isinstance(payload, list):
            payload = payload[0]
        assert payload["service"] == "mongo"
        assert payload["state"] == "down"
        assert payload["pid"] is None

    def test_port_not_in_config_exits_not_found(self, capsys, monkeypatch):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        with pytest.raises(SystemExit) as exc:
            cli.cmd_which(_args_which(63999))
        assert exc.value.code == cli.EXIT_NOT_FOUND
        payload = json.loads(capsys.readouterr().out)
        assert payload["error"] == "port_not_mapped"
        assert payload["port"] == 63999

    def test_port_shared_returns_list(self, capsys, monkeypatch, tmp_path):
        """Two configured services on a port must yield an array."""
        shared = tmp_path / "shared.csv"
        shared.write_text("LAB;ci;18080;ci.test;80\nLAB;admin;18080;admin.test;81\n")
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        cli.cmd_which(_args_which(18080, file=str(shared)))
        payload = json.loads(capsys.readouterr().out)
        assert isinstance(payload, list)
        assert {item["service"] for item in payload} == {"ci", "admin"}


# ---------------------------------------------------------------------------
# check <target>
# ---------------------------------------------------------------------------
def _args_check(target, **overrides):
    base = dict(file=str(CSV_PATH), json_output=True, target=target)
    base.update(overrides)
    return argparse.Namespace(**base)


class TestCmdCheck:
    def test_reachable_returns_latency(self, capsys, monkeypatch):
        # Bind a real listener so create_connection succeeds. We'll route the
        # check at our chosen port by monkeypatching the target's local_port.
        with socket.socket() as srv:
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            port = srv.getsockname()[1]

            # Tell the check command to use our live port for DEV/mongo.
            real_list = cli.TunnelManager.list_tunnels_json

            def patched_list(self, group=None, service=None):
                items = real_list(self, group, service)
                for it in items:
                    it["local_port"] = port
                return items

            monkeypatch.setattr(cli.TunnelManager, "list_tunnels_json", patched_list)
            monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

            cli.cmd_check(_args_check("DEV/mongo"))
            payload = json.loads(capsys.readouterr().out)
            if isinstance(payload, list):
                payload = payload[0]
            assert payload["state"] == "reachable"
            assert "latency_ms" in payload
            assert isinstance(payload["latency_ms"], (int, float))

    def test_refused_when_nothing_listening(self, capsys, monkeypatch):
        # Grab a free port then close — kernel will refuse subsequent connects.
        with socket.socket() as srv:
            srv.bind(("127.0.0.1", 0))
            port = srv.getsockname()[1]
        # srv is now closed, port is free.

        real_list = cli.TunnelManager.list_tunnels_json

        def patched_list(self, group=None, service=None):
            items = real_list(self, group, service)
            for it in items:
                it["local_port"] = port
            return items

        monkeypatch.setattr(cli.TunnelManager, "list_tunnels_json", patched_list)
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        cli.cmd_check(_args_check("DEV/mongo"))
        payload = json.loads(capsys.readouterr().out)
        if isinstance(payload, list):
            payload = payload[0]
        # Windows may surface this as refused OR timeout depending on the
        # firewall and the TCP/IP stack; either is a valid "not reachable".
        assert payload["state"] in ("refused", "timeout", "down", "error")

    def test_target_not_found_exits_not_found(self, capsys, monkeypatch):
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        with pytest.raises(SystemExit) as exc:
            cli.cmd_check(_args_check("DEV/nonexistent"))
        assert exc.value.code == cli.EXIT_NOT_FOUND
        payload = json.loads(capsys.readouterr().out)
        assert payload["error"] == "target_not_found"
