"""Exercise the MCP configuration flow with synthetic profiles only."""

import asyncio
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")
from tnlx import app_config, desktop_management, state
from tnlx import mcp_server as server
from tnlx.constants import CSV_HEADER_LINE

ROW = dict(group="DEV", service="db", local_port=15432, remote_ip="localhost", remote_port=5432)
CSV = CSV_HEADER_LINE + "DEV;db;15432;localhost;5432\n"


@pytest.fixture(autouse=True)
def profile(tmp_path, monkeypatch):
    path = tmp_path / "app_config.json"
    monkeypatch.setattr(app_config, "CONFIG_PATH", path)
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    monkeypatch.delenv("TNLX_MCP_BLOCK_GROUPS", raising=False)
    return path


def ok(reply):
    assert reply["_exit_code"] == 0, reply
    return reply["result"]


def apply(reply):
    return ok(server.config_apply(ok(reply)["token"], confirm=True))


def test_first_run_preview_explicit_commit_and_restart(tmp_path):
    csv = tmp_path / "tuneis.csv"
    assert not ok(server.config_get())["initialized"]
    preview = server.tunnels_prepare("initialize")
    token = ok(preview)["token"]
    assert server.config_apply(token, confirm=False)["result"]["error"] == "confirmation_required"
    assert not csv.exists()
    apply(preview)
    assert csv.read_text() == CSV_HEADER_LINE
    assert server.config_apply(token, confirm=True)["_exit_code"]
    assert server.tunnels_prepare("initialize")["_exit_code"]
    assert ok(server.config_get())["initialized"]


def test_full_patch_shared_with_cli_and_no_secret_echo(profile, tmp_path):
    other = tmp_path / "team.csv"
    other.write_text(CSV)
    identity = tmp_path / "id_ed25519"
    identity.write_text("FAKE_KEY_MATERIAL")
    profile.write_text('{"custom":"keep","jump_hosts":{"QA":"qa"}}')
    original = profile.read_bytes()
    patch = dict(
        ssh_host="joao@gateway",
        ssh_agent=True,
        jump_hosts={"DEV": "dev"},
        ssh_identity_file=str(identity),
        csv_path=str(other),
        default_group="DEV",
        shared_csv_url="https://example.test/team?token=SECRET",
        gui_auto_reconnect=False,
        gui_active_tunnels_height_px=110,
        dark_mode=True,
        refresh_interval=12,
        pause_on_blur=False,
        autoreload=True,
        show_latency=True,
        auto_check=True,
        confirm_delete=True,
        ssh_user="joao",
        webhook_url="https://example.test/SECRET",
    )
    preview = server.config_prepare(patch)
    assert profile.read_bytes() == original
    replies = [preview, apply(preview), server.config_get()]
    assert "SECRET" not in str(replies) and "FAKE_KEY" not in str(replies)
    assert "id_ed25519" not in str(replies)
    assert ok(replies[-1])["has_identity"]
    assert ok(replies[-1])["ssh_agent"]
    assert profile.with_suffix(".json.bak").read_bytes() == original
    assert ok(server.tunnels_list())[0]["service"] == "db"
    assert app_config.resolve_ssh_host("DEV") == "dev"
    assert app_config.resolve_ssh_host("QA") == "qa"
    assert app_config.load_app_config()["shared_csv_url"] == patch["shared_csv_url"]
    assert not app_config.save_app_config(dark_mode=False)
    assert json.loads(profile.read_text())["custom"] == "keep"
    apply(
        server.config_prepare(dict(jump_hosts={"QA": ""}, ssh_identity_file="", shared_csv_url=""))
    )
    assert app_config.load_app_config()["jump_hosts"] == {"DEV": "dev"}
    assert not ok(server.config_get())["has_identity"]


def test_local_override_edit_restore_import_and_remove(tmp_path):
    shared = tmp_path / "tuneis.csv"
    shared.write_text(CSV)
    original = shared.read_bytes()
    apply(server.tunnels_prepare("add", row=ROW | {"local_port": 15433}))
    assert ok(server.tunnels_list())[0]["local_port"] == 15433
    apply(server.tunnels_prepare("edit", target="DEV/db", row=ROW | {"local_port": 15434}))
    assert ok(server.tunnels_list())[0]["local_port"] == 15434
    apply(server.tunnels_prepare("restore"))
    assert ok(server.tunnels_list())[0]["local_port"] == 15433
    apply(server.tunnels_prepare("remove", target="DEV/db"))
    assert ok(server.tunnels_list())[0]["local_port"] == 15432
    apply(server.tunnels_prepare("import", text=json.dumps([ROW | {"service": "app"}])))
    assert len(ok(server.tunnels_list())) == 2
    assert shared.read_bytes() == original


@pytest.mark.parametrize(
    "patch",
    [
        {"ssh_host": "-option"},
        {"ssh_host": "user:pass@host"},
        {"ssh_identity_file": "-----BEGIN PRIVATE KEY-----"},
        {"jump_hosts": {"QA": "-option"}},
        {"refresh_interval": 0},
        {"shared_csv_url": "file:///invalid"},
        {"csv_path": "missing.csv"},
        {"arbitrary": 1},
        {"dark_mode": "true"},
    ],
)
def test_invalid_patch_never_writes_or_echoes(profile, patch):
    result = server.config_prepare(patch)
    assert result["_exit_code"] and "PRIVATE KEY" not in str(result)
    assert not profile.exists()


def test_stale_cancel_and_changed_identity(profile, tmp_path):
    source = tmp_path / "tuneis.csv"
    source.write_text(CSV)
    token = ok(server.config_prepare({"ssh_host": "gateway"}))["token"]
    ok(server.config_cancel(token))
    assert server.config_apply(token, True)["_exit_code"]
    token = ok(server.config_prepare({"ssh_host": "gateway"}))["token"]
    source.write_text(CSV + "# changed\n")
    assert server.config_apply(token, True)["result"]["error"] == "stale"
    identity = tmp_path / "key"
    identity.touch()
    token = ok(server.config_prepare({"ssh_identity_file": str(identity)}))["token"]
    identity.unlink()
    assert server.config_apply(token, True)["_exit_code"]
    assert not profile.exists()


def test_blocks_protected_groups_and_rechecks_at_commit(tmp_path, monkeypatch):
    path = tmp_path / "tuneis.csv"
    path.write_text(CSV.replace("DEV", "PRD"))
    before = path.read_bytes()
    token = ok(server.tunnels_prepare("remove", scope="shared", target="PRD/db"))["token"]
    monkeypatch.setenv("TNLX_MCP_BLOCK_GROUPS", " prd ")
    monkeypatch.setattr(desktop_management, "urlopen", lambda *a, **kw: io.BytesIO(CSV.encode()))
    for result in [
        server.config_apply(token, True),
        server.tunnels_prepare("document", scope="shared", text=CSV),
        server.config_prepare({"ssh_host": "new"}),
        server.config_prepare({"jump_hosts": {"PRD": "new"}}),
        server.tunnel_add("PRD/other", 2222, "localhost:2222"),
        server.tunnel_remove("PRD/db", shared=True),
        server.tunnels_pull("https://example.test/team"),
    ]:
        assert result["result"]["error"] == "group_blocked"
    assert path.read_bytes() == before
    apply(server.config_prepare({"jump_hosts": {"DEV": "dev"}}))


def test_pull_uses_config_one_download_and_no_secret_echo(tmp_path, monkeypatch):
    path = tmp_path / "tuneis.csv"
    path.write_text(CSV_HEADER_LINE)
    url = "https://example.test/csv?token=SECRET"
    apply(server.config_prepare({"shared_csv_url": url}))
    calls = []

    def download(value, timeout):
        calls.append(value)
        return io.BytesIO(CSV.encode())

    monkeypatch.setattr(desktop_management, "urlopen", download)
    preview = server.tunnels_prepare("pull")
    assert path.read_text() == CSV_HEADER_LINE
    assert "SECRET" not in str([preview, apply(preview)])
    assert calls == [url]
    assert path.read_text() == CSV
    assert "SECRET" not in str(server.tunnels_pull())


def test_read_layers_and_preview_values(tmp_path):
    (tmp_path / "tuneis.csv").write_text(CSV)
    apply(server.tunnels_prepare("add", row=ROW | {"local_port": 15433}))
    assert ok(server.tunnels_list(scope="shared"))[0]["local_port"] == 15432
    assert ok(server.tunnels_list(scope="local"))[0]["local_port"] == 15433
    result = ok(server.config_prepare({"ssh_host": "user@gateway", "refresh_interval": 30}))
    assert result["proposed"] == {"ssh_host": "user@gateway", "refresh_interval": 30}


def test_stale_new_source_and_expiry(tmp_path, monkeypatch):
    from tnlx import mcp_config

    other = tmp_path / "other.csv"
    other.write_text(CSV)
    token = ok(server.config_prepare({"csv_path": str(other)}))["token"]
    other.write_text(CSV.replace("DEV", "QA"))
    assert server.config_apply(token, True)["result"]["error"] == "stale"
    token = ok(server.config_prepare({"csv_path": str(other)}))["token"]
    monkeypatch.setattr(mcp_config, "monotonic", lambda: float("inf"))
    assert server.config_apply(token, True)["result"]["error"] == "expired"


def test_active_row_protection_for_legacy_tools_and_previews(tmp_path, monkeypatch):
    path = tmp_path / "tuneis.csv"
    path.write_text(CSV)
    monkeypatch.setattr(desktop_management, "observe", lambda rows: ([ROW | {"state": "up"}], {}))
    preview = server.tunnels_prepare("remove", scope="shared", target="DEV/db")
    assert server.config_apply(ok(preview)["token"], True)["result"]["error"] == "active"
    assert server.tunnel_remove("DEV/db", shared=True)["result"]["error"] == "active"
    assert path.read_text() == CSV


def test_legacy_add_cannot_overwrite_non_csv(profile):
    profile.write_text("{}")
    assert server.tunnel_add("DEV/db", 15432, "localhost:5432", shared=True, file=str(profile))[
        "_exit_code"
    ]
    assert profile.read_text() == "{}"


def test_first_pull_without_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop_management, "urlopen", lambda *a, **kw: io.BytesIO(CSV.encode()))
    assert ok(server.tunnels_pull("https://example.test/team"))["action"] == "pulled"
    assert (tmp_path / "tuneis.csv").read_text() == CSV


def test_preserve_private_settings_when_editing_web(profile, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from tnlx.web import create_app

    source = tmp_path / "tuneis.csv"
    source.write_text(CSV)
    profile.write_text('{"custom":"SECRET","webhook_url":"https://example.test/SECRET"}')
    with TestClient(create_app(csv_path=str(source))) as client:
        result = client.patch("/api/config", json={"refresh_interval": 10})
        assert result.status_code == 200 and "SECRET" not in result.text
    assert json.loads(profile.read_text())["custom"] == "SECRET"


@pytest.mark.parametrize(
    ("protected", "stored"), [("STG", "TST"), ("PRE", "PP"), ("PROD", "PRD"), ("TST", "STG")]
)
def test_aliases_protect_stored_names(monkeypatch, protected, stored):
    monkeypatch.setenv("TNLX_MCP_BLOCK_GROUPS", protected)
    for tool in (server.tunnel_up, server.tunnel_down):
        blocked = tool(stored + "/db")
        assert blocked["_exit_code"] == 5
        assert blocked["result"]["error"] == "group_blocked"
    assert (
        server.config_prepare({"jump_hosts": {stored: "gw"}})["result"]["error"] == "group_blocked"
    )


@pytest.mark.parametrize("packaged", [False, True])
def test_real_stdio(tmp_path, packaged):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "tnlx.mcp_server"],
        env={
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
            "TNLX_MCP_PROFILE": str(tmp_path),
        },
    )

    if packaged:
        root = Path(__file__).resolve().parents[1]
        ui = tmp_path / "dist"
        ui.mkdir()
        (ui / "index.html").write_text("<html></html>")
        program = tmp_path / "Aplicação local.pyz"
        subprocess.run(
            [
                sys.executable,
                str(root / "desktop/build_local.py"),
                "--ui",
                str(ui),
                "--output",
                str(program),
            ],
            check=True,
        )

        def config(kind):
            return subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    str(program),
                    "--mcp-config",
                    kind,
                    "--profile",
                    str(tmp_path),
                ],
                cwd=tmp_path,
                timeout=20,
            ).decode("utf-8")

        shared = json.loads(config("json"))["mcpServers"]["tnlx"]
        assert shared == {
            "command": sys.executable,
            "args": ["-I", str(program), "--mcp", "--profile", str(tmp_path)],
        }
        assert json.loads(config("vscode"))["servers"]["tnlx"] == dict(shared, type="stdio")
        toml = config("toml")
        assert toml.startswith("[mcp_servers.tnlx]")
        if sys.version_info >= (3, 11):
            import tomllib

            assert tomllib.loads(toml)["mcp_servers"]["tnlx"] == shared
        assert not (tmp_path / "app_config.json").exists()
        check = subprocess.run(
            [sys.executable, "-I", str(program), "--mcp-check", "--profile", str(tmp_path)],
            capture_output=True,
            timeout=45,
            check=True,
        )
        status = json.loads(check.stdout)
        assert status["ssh_required"] and status["tunnel_count"] == 0 and status["tools"] >= 16
        assert not (tmp_path / "app_config.json").exists()
        params = StdioServerParameters(**shared)

    async def run():
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            names = {t.name for t in (await client.list_tools()).tools}
            assert {
                "config_get",
                "config_prepare",
                "config_apply",
                "config_cancel",
                "tunnels_prepare",
                "setup_status",
            } <= names

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.isError, result
                return ok(json.loads(result.content[0].text))

            assert not (await call("config_get"))["initialized"]
            for name, args in [
                ("tunnels_prepare", {"operation": "initialize"}),
                ("tunnels_prepare", {"operation": "add", "row": ROW}),
                ("config_prepare", {"patch": {"ssh_host": "gateway", "default_group": "DEV"}}),
            ]:
                plan = await call(name, **args)
                await call("config_apply", token=plan["token"], confirm=True)
            assert (await call("tunnels_list"))[0]["service"] == "db"
            assert (await call("config_get"))["ssh_host"] == "gateway"
            summary = await call("setup_status")
            assert not summary["ssh_required"] and summary["tunnel_count"] == 1
            assert "gateway" not in str(summary) and "db" not in str(summary)

    asyncio.run(run())
    assert (tmp_path / "app_config.json").exists()


def test_assisted_setup_lists_only_literal_aliases_on_request(tmp_path, monkeypatch):
    folder = tmp_path / ".ssh"
    folder.mkdir()
    (folder / "config").write_text(
        "Host lab jump-2 * !no *.corp\n  HostName private.example.test\n  User user\n  IdentityFile secret\nInclude private\nHost lab\nHost 127.0.0.1\nMatch exec example\n"
    )
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    initial = ok(server.setup_status())
    assert initial["ssh_required"] and "aliases" not in initial
    with_aliases = ok(server.setup_status(include_aliases=True))
    assert with_aliases["aliases"] == ["jump-2", "lab"]
    assert not any(
        word in str(with_aliases) for word in ("secret", "private", "example", "127.0.0.1")
    )
    assert not (tmp_path / "app_config.json").exists()
