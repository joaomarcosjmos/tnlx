import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip("mcp")

from tnlx import mcp_server
from tnlx.infrastructure.openssh import Tunnel


def test_default_mcp_has_only_diagnostic_tools(monkeypatch):
    monkeypatch.delenv("TNLX_MCP_MODE", raising=False)
    assert set(mcp_server.registered_tools()) == {
        "setup_status", "config_get", "ssh_diagnose_local", "tunnels_status",
        "app_version", "app_check_update",
    }


def test_operations_require_explicit_groups(monkeypatch):
    monkeypatch.setenv("TNLX_MCP_MODE", "interactive")
    monkeypatch.delenv("TNLX_MCP_ALLOWED_GROUPS", raising=False)
    assert "tunnel_up" not in mcp_server.registered_tools()
    monkeypatch.setenv("TNLX_MCP_ALLOWED_GROUPS", "LAB")
    assert "tunnel_up" in mcp_server.registered_tools()
    assert "tunnel_add" not in mcp_server.registered_tools()
    assert "tunnels_pull" not in mcp_server.registered_tools()


def test_interactive_stdio_lists_only_the_allowed_services(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    (tmp_path / "tuneis.csv").write_text(
        "LAB;test;32123;fixture.invalid;443\nQA;restricted;32124;private.invalid;443\n"
    )
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "tnlx.mcp_server"],
        env={
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
            "TNLX_MCP_PROFILE": str(tmp_path),
            "TNLX_MCP_MODE": "interactive",
            "TNLX_MCP_ALLOWED_GROUPS": "LAB",
            "TNLX_MCP_BLOCK_GROUPS": "",
        },
    )

    async def run():
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(name, arguments):
                response = await client.call_tool(name, arguments)
                assert not response.isError, response
                return (response.structuredContent or json.loads(response.content[0].text))["result"]

            tunnel, = (await call("tunnels_list", {}))["tunnels"]
            assert (tunnel["group"], tunnel["service"]) == ("LAB", "test")
            assert tunnel["state"] in {"up", "down", "conflict"}
            for target in ("QA/restricted", "QA/absent"):
                assert await call("tunnel_up", {"target": target}) == {"error": "group_blocked"}

    asyncio.run(asyncio.wait_for(run(), timeout=20))


def test_ssh_forward_is_pinned_to_loopback_and_known_hosts():
    argv, _ = Tunnel("LAB", "api", "1234", "fixture.invalid", "443", "bastion")._build_ssh_cmd()
    assert argv[argv.index("-L") + 1] == "127.0.0.1:1234:fixture.invalid:443"
    assert "GatewayPorts=no" in argv and "StrictHostKeyChecking=yes" in argv
    assert "ForwardAgent=no" in argv


def test_lifecycle_does_not_change_state_when_local_approval_is_denied(tmp_path, monkeypatch):
    from tnlx.interfaces import tunnel_commands

    catalog = tmp_path / "tuneis.csv"
    catalog.write_text("LAB;test;32123;fixture.invalid;443\n")
    start = Mock()
    monkeypatch.setattr(tunnel_commands, "start_batch", start)
    operation = tunnel_commands.lifecycle("up", str(catalog), "LAB/test", approve=lambda rows: False)
    assert operation.exit_code == 5
    assert operation.payload["error"] == "approval_denied"
    start.assert_not_called()


def test_http_webhook_does_not_make_a_request(monkeypatch):
    from tnlx import watcher

    request = Mock()
    monkeypatch.setattr(watcher, "_urlopen", request)
    assert watcher.post_to_webhook("http://fixture.invalid/hooks", {"event": "change"}) is False
    request.assert_not_called()


def test_legacy_web_refuses_external_bind_even_with_legacy_flag():
    from tnlx import cli

    with pytest.raises(SystemExit) as stopped:
        cli.main(["web", "--host", "0.0.0.0", "--allow-remote", "--json"])
    assert stopped.value.code == cli.EXIT_CONFIG


def test_loopback_web_rejects_foreign_origin_and_host(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from tnlx.web import create_app

    client = TestClient(create_app(str(tmp_path / "tuneis.csv")),
                        base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
    assert client.get("/", headers={"Host": "fixture.invalid"}).status_code == 403
    assert client.post("/api/down-all", headers={"Origin": "https://fixture.invalid"}).status_code == 403


def test_mcp_ssh_diagnose_uses_metadata_only_and_redacts_paths(tmp_path, monkeypatch):
    from tnlx.interfaces import mcp_policy

    config = tmp_path / "app_config.json"
    private = tmp_path / "identity-fixture"
    private.write_bytes(b"fixture that should not be read")
    config.write_text(json.dumps({
        "ssh_host": "private-bastion.invalid", "ssh_identity_file": str(private), "ssh_agent": True,
    }))
    monkeypatch.setattr(mcp_policy.store, "CONFIG_PATH", config)
    monkeypatch.setattr(mcp_policy.ssh_auth, "agent_status", lambda: "empty")
    monkeypatch.setattr(mcp_policy.doctor, "check_ssh_host", Mock(side_effect=AssertionError))
    native_open = Path.open

    def checked_open(path, *args, **kwargs):
        assert path != private
        return native_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", checked_open)
    data = mcp_policy.ssh_diagnose_local()
    assert data["_exit_code"] == 0
    assert data["result"]["agent"] == "empty"
    assert not data["result"]["authentication_tested"]
    assert str(private) not in str(data) and "private-bastion" not in str(data)


def test_mcp_config_boolean_cannot_replace_user_approval(tmp_path, monkeypatch):
    from tnlx.interfaces import mcp_policy

    profile = tmp_path / "app_config.json"
    monkeypatch.setattr(mcp_policy.store, "CONFIG_PATH", profile)
    monkeypatch.setenv("TNLX_MCP_MODE", "interactive")
    monkeypatch.setenv("TNLX_MCP_ALLOWED_GROUPS", "LAB")
    approval = Mock(return_value=False)
    monkeypatch.setattr(mcp_policy.local_approval, "confirm", approval)
    patch = mcp_policy.SshSettingsPatch(ssh_host="fixture.invalid")
    preview = mcp_policy.config_prepare(patch)["result"]
    assert preview["change_count"] == 1
    assert "fixture.invalid" not in str(preview)
    result = mcp_policy.config_apply(preview["token"], confirm=True)
    assert result["result"]["error"] == "approval_denied"
    assert "fixture.invalid" in approval.call_args.args[0]
    assert not profile.exists()

    approval.return_value = True
    replay = mcp_policy.config_apply(preview["token"], confirm=True)
    assert replay["result"]["error"] == "stale"
    preview = mcp_policy.config_prepare(patch)["result"]
    result = mcp_policy.config_apply(preview["token"], confirm=True)
    assert result["result"]["action"] == "applied"
    assert result["result"]["change_count"] == 1
    assert "fixture.invalid" not in str(result)
    assert "fixture.invalid" in profile.read_text()


def test_https_redirect_rejects_downgrade_and_webhook_redirect():
    from urllib.error import URLError
    from urllib.request import Request

    from tnlx.infrastructure.https_io import _HttpsRedirect

    redirect = _HttpsRedirect()
    with pytest.raises(URLError):
        redirect.redirect_request(Request("https://fixture.invalid"), None, 302, "", {},
                                  "http://fixture.invalid")
    with pytest.raises(URLError):
        redirect.redirect_request(Request("https://fixture.invalid", data=b"fixture"), None,
                                  302, "", {}, "https://other.invalid")

def test_interactive_mcp_settings_do_not_accept_unrelated_fields():
    from pydantic import ValidationError

    from tnlx.interfaces import mcp_policy

    with pytest.raises(ValidationError):
        mcp_policy.SshSettingsPatch(webhook_url="https://fixture.invalid")


@pytest.mark.parametrize("platform, result, allowed", [
    ("win32", "true", True),
    ("win32", "false", False),
    ("darwin", "true", True),
    ("darwin", "false", False),
])
def test_native_approval_requires_explicit_platform_response(platform, result, allowed, monkeypatch):
    from tnlx.infrastructure import local_approval

    run = Mock(return_value=Mock(returncode=0, stdout=result + "\n"))
    monkeypatch.setattr(local_approval.sys, "platform", platform)
    monkeypatch.setattr(local_approval.subprocess, "run", run)
    assert local_approval.confirm("LAB/test") is allowed
    args = run.call_args.args[0]
    assert args[-1] == "LAB/test"
    if platform == "win32":
        assert "MessageBoxW" in args[-2]
    else:
        assert args[0] == "/usr/bin/osascript"


def test_environment_levels_and_live_revocation(tmp_path, monkeypatch):
    from tnlx.interfaces import mcp_policy as policy

    path = tmp_path / "app_config.json"
    monkeypatch.setattr(policy.store, "CONFIG_PATH", path)
    for name in ("MODE", "ALLOWED_GROUPS", "BLOCK_GROUPS"):
        monkeypatch.delenv("TNLX_MCP_" + name, raising=False)
    (tmp_path / "tuneis.csv").write_text(
        "LAB;api;34110;example.test;80\nQA;db;34111;example.test;81\nPRD;hidden;34112;example.test;82\n"
    )

    def save(level):
        path.write_text(json.dumps({"mcp_access": {"LAB": level, "QA": "read", "PRD": "off"}}))

    save("manage")
    tools = mcp_server.registered_tools()
    assert "config_apply" in tools
    assert tools["setup_status"]()["result"]["tunnel_count"] == 2
    assert tools["tunnel_up"]("QA/db")["result"]["error"] == "group_blocked"
    assert tools["config_prepare"](policy.SshSettingsPatch(ssh_agent=True))["_exit_code"] != 0
    save("operate")
    assert "config_apply" not in mcp_server.registered_tools()
    start = Mock()
    monkeypatch.setattr(policy.tunnel_commands, "start_batch", start)

    def revoke(message):
        save("diagnostic")
        return True

    monkeypatch.setattr(policy.local_approval, "confirm", revoke)
    assert tools["tunnel_up"]("LAB/api")["_exit_code"] != 0
    start.assert_not_called()
    assert "tunnel_up" not in mcp_server.registered_tools()
    assert [r["group"] for r in tools["tunnels_list"]()["result"]["tunnels"]] == ["QA"]
    path.write_text(json.dumps({"mcp_access": {"LAB": "off", "QA": "off", "PRD": "off"}}))
    assert not mcp_server.registered_tools()
    assert tools["setup_status"]()["_exit_code"] != 0
    save("manage")
    monkeypatch.setenv("TNLX_MCP_BLOCK_GROUPS", "LAB")
    assert "tunnel_up" not in mcp_server.registered_tools()


def test_disabled_mcp_check_is_a_valid_installation(tmp_path, monkeypatch):
    from tnlx import mcp_launcher

    (tmp_path / "app_config.json").write_text(json.dumps({"mcp_access": {"LAB": "off"}}))
    spec = {"command": sys.executable, "args": ["-m", "tnlx.mcp_server"],
            "env": {"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
                    "TNLX_MCP_PROFILE": str(tmp_path)}}
    monkeypatch.setattr(mcp_launcher, "client_config",
                        lambda kind, profile: json.dumps({"mcpServers": {"tnlx": spec}}))
    result = asyncio.run(mcp_launcher.check(tmp_path))
    assert result["tools"] == 0 and result["mode"] == "off"
    # Older portable launchers index these fields even when all tools are disabled.
    assert result["tunnel_count"] == 0 and result["ssh_required"] is False
