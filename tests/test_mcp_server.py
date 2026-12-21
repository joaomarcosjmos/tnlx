"""Tests for the tnlx MCP server (Tier 3 — T3.2).

Each MCP tool wraps a cli.cmd_X function and returns its JSON output plus the
exit code, so an LLM agent never has to parse text or pipe through bash.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# Skip the whole module if `mcp` isn't installed — keeps the suite green for
# users who don't need the MCP integration.
mcp_pkg = pytest.importorskip("mcp")

from tnlx import cli, mcp_server, state

REPO_ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = None  # Set by the isolated test profile.


def _write_csv(path: Path, rows: list[str]):
    path.write_text(
        "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
        + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------
class TestToolRegistration:
    def test_all_expected_tools_exposed(self):
        names = {t.__name__ for t in mcp_server.TOOL_FUNCTIONS}
        expected = {
            "tunnels_list", "tunnels_status",
            "tunnel_up", "tunnel_down",
            "tunnel_which", "tunnel_check",
            "tunnels_doctor",
        }
        assert expected.issubset(names), (
            f"missing tools: {expected - names}"
        )


# ---------------------------------------------------------------------------
# tunnels_list / tunnels_status / tunnel_which / tunnel_check wrappers
# ---------------------------------------------------------------------------
class TestListWrapper:
    def test_returns_array(self, tmp_path):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, [
            "DEV;mongo;17017;192.0.2.2;27017",
            "DEV;pg;15432;192.0.2.3;5432",
        ])
        result = mcp_server.tunnels_list(file=str(shared))
        assert result["_exit_code"] == 0
        assert isinstance(result["result"], list)
        assert len(result["result"]) == 2
        assert result["result"][0]["service"] == "mongo"

    def test_group_filter(self, tmp_path):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, [
            "DEV;mongo;17017;192.0.2.2;27017",
            "TST;mongo;27017;192.0.2.7;27017",
        ])
        result = mcp_server.tunnels_list(file=str(shared), group="DEV")
        assert all(r["group"] == "DEV" for r in result["result"])


class TestStatusWrapper:
    def test_returns_state_per_tunnel(self, tmp_path, monkeypatch):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        result = mcp_server.tunnels_status(file=str(shared))
        assert result["_exit_code"] == 0
        assert result["result"][0]["state"] == "down"


class TestWhichWrapper:
    def test_finds_mapped_port(self, tmp_path, monkeypatch):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;pg;15432;192.0.2.3;5432"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        result = mcp_server.tunnel_which(port=15432, file=str(shared))
        assert result["_exit_code"] == 0
        assert result["result"]["service"] == "pg"

    def test_port_not_mapped_propagates_exit_2(self, tmp_path, monkeypatch):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;pg;15432;192.0.2.3;5432"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        result = mcp_server.tunnel_which(port=63999, file=str(shared))
        assert result["_exit_code"] == cli.EXIT_NOT_FOUND
        assert result["result"]["error"] == "port_not_mapped"


# ---------------------------------------------------------------------------
# tunnel_up / tunnel_down propagate exit codes
# ---------------------------------------------------------------------------
class TestUpDownWrapper:
    def test_up_missing_target_propagates_exit_2(self, tmp_path, monkeypatch):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        result = mcp_server.tunnel_up(target="DEV/ghost", file=str(shared))
        assert result["_exit_code"] == cli.EXIT_NOT_FOUND
        assert result["result"]["error"] == "target_not_found"

    def test_down_noop_when_already_down(self, tmp_path, monkeypatch):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        result = mcp_server.tunnel_down(target="DEV/mongo", file=str(shared))
        assert result["_exit_code"] == 0
        assert result["result"][0]["action"] == "noop"


# ---------------------------------------------------------------------------
# Doctor wrapper
# ---------------------------------------------------------------------------
class TestDoctorWrapper:
    def test_doctor_returns_findings(self, tmp_path, monkeypatch):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])

        from tnlx import doctor as doctor_mod
        import subprocess as subprocess_mod
        monkeypatch.setattr(doctor_mod.shutil, "which", lambda _: "/usr/bin/ssh")
        monkeypatch.setattr(
            doctor_mod.subprocess, "run",
            lambda *a, **kw: subprocess_mod.CompletedProcess(
                args=a, returncode=0, stdout="", stderr=""
            ),
        )
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        result = mcp_server.tunnels_doctor(file=str(shared))
        assert result["_exit_code"] == 0
        assert isinstance(result["result"], list)
        assert all("severity" in f for f in result["result"])


# ---------------------------------------------------------------------------
# New tools: apex_lint, tunnel_add/remove, tunnels_pull, and PRD guard rails
# ---------------------------------------------------------------------------
class TestNewTools:
    def test_registry_includes_new_tools(self):
        names = {t.__name__ for t in mcp_server.TOOL_FUNCTIONS}
        assert {"apex_lint", "tunnel_add", "tunnel_remove",
                "tunnels_pull"}.issubset(names)

    def test_apex_lint_clean(self, tmp_path):
        p = tmp_path / "apx_netw.json"
        p.write_text('{"lines":[{"lineLongID":"1","operatorLongID":"1",'
                     '"lineName":"x","lineStops":[{"stopLongID":"A"}],'
                     '"patterns":[{"patternLongID":"1_0_1",'
                     '"patternStops":[{"stopLongID":"A"}]}]}],'
                     '"stops":[{"stopLongID":"A"}]}', encoding="utf-8")
        result = mcp_server.apex_lint(files=[str(p)])
        assert result["_exit_code"] == 0
        assert result["result"]["file_type"] == "network"

    def test_apex_lint_orphan_exit_1(self, tmp_path):
        p = tmp_path / "apx_netw.json"
        p.write_text('{"lines":[{"lineLongID":"1","operatorLongID":"1",'
                     '"lineName":"x","lineStops":[{"stopLongID":"A"}],'
                     '"patterns":[{"patternLongID":"1_0_1",'
                     '"patternStops":[{"stopLongID":"GHOST"}]}]}],'
                     '"stops":[{"stopLongID":"A"},{"stopLongID":"GHOST"}]}',
                     encoding="utf-8")
        result = mcp_server.apex_lint(files=[str(p)])
        assert result["_exit_code"] == 1
        assert any(f["rule"] == "pattern_stop_orphan"
                   for f in result["result"]["findings"])

    def test_tunnel_add_writes_overlay(self, tmp_path):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        result = mcp_server.tunnel_add(
            target="DEV/kibana", local_port=5601,
            remote="192.0.2.1:5601", file=str(shared))
        assert result["_exit_code"] == 0
        assert result["result"]["action"] == "added"

    def test_tunnel_remove(self, tmp_path):
        shared = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        _write_csv(local, ["DEV;kibana;5601;192.0.2.1;5601"])
        result = mcp_server.tunnel_remove(target="DEV/kibana", file=str(shared))
        assert result["_exit_code"] == 0
        assert result["result"]["action"] == "removed"

    def test_up_blocked_group(self, tmp_path, monkeypatch):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["PRD;cluster-demo;36437;192.0.2.9;6443"])
        monkeypatch.setenv("TNLX_MCP_BLOCK_GROUPS", "PRD")
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        result = mcp_server.tunnel_up(target="PRD/cluster-demo", file=str(shared))
        assert result["_exit_code"] != 0
        assert result["result"]["error"] == "group_blocked"

    def test_up_not_blocked_for_other_group(self, tmp_path, monkeypatch):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setenv("TNLX_MCP_BLOCK_GROUPS", "PRD")
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        result = mcp_server.tunnel_up(target="DEV/ghost", file=str(shared))
        assert result["result"].get("error") != "group_blocked"


def test_lifecycle_tools_use_structured_results_without_cli_dispatch(tmp_path, monkeypatch):
    from unittest.mock import Mock

    shared = tmp_path / "tuneis.csv"
    _write_csv(shared, ["LAB;api;3123;api.test;443"])
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    monkeypatch.delenv("TNLX_MCP_BLOCK_GROUPS", raising=False)
    dispatch = Mock(side_effect=AssertionError("lifecycle tools must not call CLI handlers"))
    monkeypatch.setattr(mcp_server, "_invoke", dispatch)

    status = mcp_server.tunnels_status(service="api", file=str(shared))
    assert status["_exit_code"] == 0
    assert status["result"][0]["state"] == "down"
    assert mcp_server.tunnel_up("LAB/missing", file=str(shared)) == {
        "_exit_code": 2,
        "result": {"error": "target_not_found", "target": "LAB/missing"},
    }
    stopped = mcp_server.tunnel_down("LAB/api", file=str(shared))
    assert stopped["_exit_code"] == 0
    assert stopped["result"][0]["action"] == "noop"
    dispatch.assert_not_called()


def test_lifecycle_tools_preserve_csv_read_error_envelope(tmp_path):
    missing = tmp_path / "missing.csv"
    status = mcp_server.tunnels_status(file=str(missing))
    assert status == {
        "_exit_code": 0,
        "_raw": f"Error: Arquivo não encontrado:\n{missing}\n[]",
    }


@pytest.mark.parametrize("operation", ["tunnel_up", "tunnel_down"])
def test_lifecycle_rejects_batch_when_resolved_rows_include_blocked_group(
    tmp_path, monkeypatch, operation
):
    from unittest.mock import Mock

    from tnlx.interfaces import tunnel_commands

    rows = [{"group": "LAB"}, {"group": "PRD"}]
    monkeypatch.setenv("TNLX_MCP_BLOCK_GROUPS", "PROD")
    monkeypatch.setattr(tunnel_commands.TunnelManager, "read_selection", lambda *args: (rows, None))
    start = Mock()
    stop = Mock()
    monkeypatch.setattr(tunnel_commands, "start_batch", start)
    monkeypatch.setattr(tunnel_commands, "stop_batch", stop)

    reply = getattr(mcp_server, operation)("LAB", file=str(tmp_path / "tuneis.csv"))
    assert reply["_exit_code"] == cli.EXIT_CONFIG
    assert reply["result"]["error"] == "group_blocked"
    start.assert_not_called()
    stop.assert_not_called()
