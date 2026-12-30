import io
import json
import subprocess
import sys
import threading
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from tnlx import desktop_local as local
from tnlx import sessions, state
from tnlx.desktop_bridge import Session, serve
from tnlx.tunnel import Tunnel


@pytest.fixture
def runner(tmp_path, monkeypatch):
    (tmp_path / "tuneis.csv").write_text("LAB;test;2123;hello.test;80\n")
    monkeypatch.setattr("tnlx.state.list_running_tunnels", lambda: [])
    with local.LocalApp(tmp_path, {"index.html": b"demo", "assets/x.js": b"test"}) as app:
        worker = threading.Thread(target=app.run, daemon=True)
        worker.start()
        yield app
        app.done.set()
        worker.join(timeout=3)
        assert not worker.is_alive()


def call(app, command="snapshot", args=None, headers=None, path="/invoke", method="POST"):
    req = HTTPConnection(*app.address, timeout=4)
    h = dict(
        Origin=app.origin,
        Authorization="Bearer " + app.token,
        **{"Content-Type": "application/json"},
    )
    req.request(
        method,
        path,
        json.dumps(dict(command=command, args=args or {})) if method == "POST" else None,
        h | (headers or {}),
    )
    response = req.getresponse()
    result = response.status, response.read()
    req.close()
    return result


def test_local_access(runner):
    assert runner.address[0] == "127.0.0.1"
    for bad in [
        {"Origin": "null"},
        {"Authorization": ""},
        {"Origin": "https://demo.test"},
        {"Host": "demo.test"},
        {"Content-Type": "text/plain"},
    ]:
        assert call(runner, headers=bad)[0] == 403
    for path in ["/tuneis.csv", "/assets/../tuneis.csv", "/invoke", "/app_config.json"]:
        assert call(runner, path=path, method="GET")[0] == 404
    assert call(runner, path="/", method="GET") == (200, b"demo")
    assert call(runner, path="/assets/x.js", method="GET") == (200, b"test")
    assert runner.token.encode() not in call(runner, path="/", method="GET")[1]


def test_tour_survives_port_changes_without_profile_edits(tmp_path, runner, monkeypatch):
    marker = tmp_path / "ui" / "seen"
    monkeypatch.setattr(local, "TOUR_MARKER", marker)
    assert not json.loads(call(runner, "tour")[1])["seen"]
    assert not marker.exists()
    assert json.loads(call(runner, "tour", {"dismiss": True})[1])["seen"]
    with local.LocalApp(tmp_path, {}) as second:
        assert second.invoke("tour", {})["seen"]
    assert not (tmp_path / "app_config.json").exists()


def test_shutdown_responds_before_exiting(runner, monkeypatch):
    seen = []
    original = local.Handler.reply

    def check(handler, *args):
        seen.append(runner.done.is_set())
        original(handler, *args)

    monkeypatch.setattr(local.Handler, "reply", check)
    assert json.loads(call(runner, "shutdown")[1])["ok"]
    assert seen == [False]
    assert runner.done.wait(timeout=2)


def test_local_commands(runner, tmp_path):
    snap = json.loads(call(runner)[1])
    assert snap["rows"][0]["service"] == "test"
    for cmd in ["selectSource", "shell", "up", "read", "write", "apex"]:
        assert not json.loads(call(runner, cmd, {"path": str(tmp_path)})[1])["ok"]
    row = dict(
        group="LAB", service="db", local_port="3333", remote_ip="db.test", remote_port="5432"
    )
    draft = json.loads(
        call(
            runner,
            "prepare",
            {
                "kind": "add",
                "revision": snap["revision"],
                "payload": {"scope": "local", "row": row},
            },
        )[1]
    )
    assert not (tmp_path / "tuneis.local.csv").exists()
    assert len(json.loads(call(runner, "commit", {"token": draft["token"]})[1])["rows"]) == 2
    assert json.loads(call(runner, "shutdown")[1])["ok"]


def test_isolated(runner, tmp_path):
    with local.LocalApp(tmp_path, {"index.html": b"demo"}) as other:
        assert runner.address != other.address
        assert runner.token != other.token
        assert other.url.startswith(other.origin + "/#tnlx=")
        assert call(runner, headers={"Authorization": "Bearer " + other.token})[0] == 403


@pytest.fixture
def portable_package(tmp_path):
    root = Path(__file__).resolve().parents[1]
    script = root / "desktop" / "build_local.py"
    ui = tmp_path / "dist"
    ui.mkdir()
    (ui / "index.html").write_text("<html></html>")
    (ui / "app_config.json").write_text("{}")
    target = tmp_path / "tnlx-local.pyz"
    subprocess.run(
        [sys.executable, str(script), "--ui", str(ui), "--output", str(target)], check=True
    )
    return target


def test_distribution(portable_package, tmp_path):
    target = portable_package
    with ZipFile(target) as archive:
        contents = archive.namelist()
        assert "ui/index.html" in contents
        assert "tnlx/desktop_bridge.py" in contents
        assert "tnlx/application/tunnels.py" in contents
        assert "tnlx/domain/tunnels.py" in contents
        assert "tnlx/interfaces/tunnel_commands.py" in contents
        assert "tnlx/infrastructure/openssh.py" in contents
        assert "tnlx/infrastructure/sessions.py" in contents
        assert "tnlx/infrastructure/ssh_auth.py" in contents
        assert "tnlx/infrastructure/profile_store.py" in contents
        assert "tnlx/infrastructure/csv_catalog.py" in contents
        assert "tnlx/infrastructure/json_catalog.py" in contents
        assert "tnlx/application/updates.py" in contents
        assert "_tnlx_bootstrap/application/updates.py" in contents
        assert "tnlx/application/catalog_subscription.py" in contents
        assert all(not name.endswith((".csv", ".json", ".pyc")) for name in contents)
    result = subprocess.run(
        [sys.executable, str(target), "--help"], cwd=tmp_path, capture_output=True, check=True
    )
    assert b"--profile" in result.stdout

    # The bootstrap must not keep modules from the old application loaded when
    # runpy switches to a newer zipapp in the same process.
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1]); import _tnlx_update; "
        "assert _tnlx_update.__name__ == '_tnlx_bootstrap.application.updates'; "
        "assert not any(k == 'tnlx' or k.startswith('tnlx.') for k in sys.modules)"
    )
    subprocess.run([sys.executable, "-I", "-c", probe, str(target)], cwd=tmp_path, check=True)


def test_portable_bootstrap_activates_stable_over_pilot(portable_package, tmp_path):
    from hashlib import sha256

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    cache = tmp_path / "cache"
    cache.mkdir()
    next_app = cache / "stable.pyz"
    with ZipFile(next_app, "w") as archive:
        archive.writestr("tnlx/__init__.py", 'BUILD = "new stable"')
        archive.writestr("ui/index.html", "")
        archive.writestr("__main__.py", (
            'import sys; assert sys.argv[1] == "--verified-release"; '
            'from tnlx import BUILD; print(BUILD)'
        ))
    digest = sha256(next_app.read_bytes()).hexdigest()
    next_app.rename(cache / f"{digest}.pyz")
    key = Ed25519PrivateKey.generate()
    record = f"tnlx-v1 1.4.5 {digest}".encode()
    (cache / f"{digest}.sig").write_bytes(record + b" " + key.sign(record).hex().encode())
    activate = (
        "import sys; from pathlib import Path; "
        "sys.path.insert(0, sys.argv[1]); import _tnlx_update as bootstrap; "
        "cache = Path(sys.argv[2]); bootstrap.cache_dir = lambda: cache; bootstrap.PUBLIC = sys.argv[3]; "
        "sys.argv[:] = [sys.argv[1], '--help']; sys.platform = 'win32'; "
        "bootstrap.launch('1.4.5-rc.1'); raise AssertionError('update not activated')"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", activate, str(portable_package), str(cache), key.public_key().public_bytes_raw().hex()],
        cwd=tmp_path, check=True, capture_output=True, text=True,
    )
    assert result.stdout.strip() == "new stable"


def test_http_and_stdio_share_tunnel_lifecycle(runner, tmp_path, monkeypatch):
    running = []
    proc = Mock(pid=4242)
    proc.create_time.return_value = 10
    proc.username.return_value = "test-user"
    proc.name.return_value = "ssh"
    proc.net_connections.return_value = []
    proc.terminate.side_effect = running.clear

    def start(tunnel):
        proc.cmdline.return_value = tunnel._build_ssh_cmd()[0]
        running.append(dict(pid=4242, local_port=2123, remote_ip="hello.test", remote_port=80))
        return True, "", 4242

    profile = tmp_path / "app_config.json"
    profile.write_text('{"ssh_host":"jump.test"}', encoding="utf-8")
    initial_profile = profile.read_bytes()
    monkeypatch.setattr(Tunnel, "start_detached", start)
    monkeypatch.setattr(state, "list_running_tunnels", lambda: running)
    monkeypatch.setattr(sessions.psutil, "Process", lambda *args: proc)
    monkeypatch.setattr(sessions, "port_busy", lambda port: False)
    monkeypatch.setattr("tnlx.doctor.check_ssh_binary", lambda: {"severity": "ok"})

    engine = Session(tmp_path)

    def ipc(op, **payload):
        request = dict(v=1, id="lifecycle", op=op, **payload)
        out = io.BytesIO()
        serve(engine, io.BytesIO(json.dumps(request).encode() + b"\n"), out)
        result = json.loads(out.getvalue())
        assert (result["v"], result["id"], result["ok"]) == (1, "lifecycle", True)
        return result

    def http(command="snapshot", **payload):
        code, body = call(runner, command, payload)
        result = json.loads(body)
        assert code == 200 and result["ok"]
        return result

    first = http()
    assert first["rows"][0]["state"] == "down"
    target = dict(group="LAB", service="test")
    args = dict(revision=first["revision"], targets=[target])
    assert http("operate", op="up", **args)["results"] == [
        dict(target, action="started", reason=None)
    ]
    observed = ipc("snapshot")
    assert observed["revision"] == first["revision"]
    assert observed["rows"][0]["state"] == "up"
    assert observed["rows"][0]["instance"]
    assert ipc("down", **args)["results"] == [dict(target, action="stopped", reason=None)]
    assert http()["rows"][0]["state"] == "down"
    proc.terminate.assert_called_once()
    assert profile.read_bytes() == initial_profile


def test_local_web_link_cannot_choose_arbitrary_destinations(runner):
    snap = json.loads(call(runner)[1])
    args = dict(
        revision=snap["revision"],
        target=dict(group="LAB", service="test"),
        instance="old",
        scheme="http",
        path="/",
    )
    assert json.loads(call(runner, "open_tunnel", args)[1])["error"] == "stale"
    assert (
        json.loads(call(runner, "open_tunnel", dict(args, path="//other.test"))[1])["error"]
        == "invalid"
    )


def test_assisted_session_follows_same_profile_without_changing_user_preferences(
    tmp_path, monkeypatch
):
    cfg = tmp_path / "app_config.json"
    cfg.write_text('{"refresh_interval":60}')
    (tmp_path / "tuneis.csv").write_text("LAB;test;2123;hello.test;80\n")
    monkeypatch.setattr("tnlx.state.list_running_tunnels", lambda: [])
    monkeypatch.setattr(local, "TOUR_MARKER", tmp_path / "seen")
    with local.LocalApp(tmp_path, {}, assisted=True) as host:
        initial = host.invoke("snapshot", {})
        assert initial["assisted"] and initial["settings"]["refresh_interval"] == 60
        assert host.invoke("tour", {})["seen"]
        assert not initial["settings"]["has_host"]
        cfg.write_text('{"ssh_host":"jump","refresh_interval":60}')
        current = host.invoke("snapshot", dict(tick=initial["revision"]))
        assert current["settings"]["has_host"] and current["assisted"]
    with local.LocalApp(tmp_path, {}) as normal:
        assert not normal.invoke("snapshot", {}).get("assisted")
        assert not normal.invoke("tour", {})["seen"]
    assert not (tmp_path / "seen").exists()


@pytest.mark.parametrize("kind", ["profile", "csv", "key", "json", "md", "html"])
def test_macos_native_picker_uses_only_fixed_commands(kind, monkeypatch):
    names = ["/tmp/Dados á", "/tmp/b.json"] if kind == "json" else ["/tmp/Dados á"]

    def picker(argv, **kwargs):
        assert argv[:3] == ["/usr/bin/osascript", "-l", "JavaScript"]
        assert argv[-1] == kind
        assert not kwargs.get("shell")
        return subprocess.CompletedProcess(argv, 0, json.dumps(names), "")

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", picker)
    assert local.choose(kind) == (names if kind == "json" else names[0])


def test_mac_dialog_cancel_and_invalid_request(monkeypatch):
    def cancel(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, "[]", "")

    monkeypatch.setattr(subprocess, "run", cancel)
    assert not local.mac_dialog("key")
    with pytest.raises(local.RequestError, match="invalid"):
        local.mac_dialog("other")


@pytest.mark.parametrize("error", [ConnectionAbortedError, ConnectionResetError, BrokenPipeError])
@pytest.mark.parametrize("write_number", [1, 2], ids=["headers", "body"])
def test_disconnected_client_ends_only_its_response(error, write_number):
    from unittest.mock import Mock

    handler = local.Handler.__new__(local.Handler)
    handler.request_version = "HTTP/1.1"
    handler.requestline = "POST /invoke HTTP/1.1"
    handler.close_connection = False
    handler.wfile = Mock()
    handler.wfile.write.side_effect = [None] * (write_number - 1) + [error()]
    handler.reply(200, b"{}", "application/json")
    assert handler.close_connection
    assert handler.wfile.write.call_count == write_number


def test_response_does_not_hide_unrelated_write_failure():
    from unittest.mock import Mock

    handler = local.Handler.__new__(local.Handler)
    handler.request_version = "HTTP/1.1"
    handler.requestline = "POST /invoke HTTP/1.1"
    handler.wfile = Mock()
    handler.wfile.write.side_effect = OSError("unexpected")
    with pytest.raises(OSError, match="unexpected"):
        handler.reply(200, b"{}", "application/json")


def test_update_restart_requires_verified_version_and_confirmation(runner, monkeypatch):
    runner.update_version = "1.4.0"
    monkeypatch.setattr(local, "cached_version", lambda: "1.4.0")
    assert runner.invoke("updateStatus", {})["version"] == "1.4.0"
    assert not runner.invoke("restartUpdate", {"version": "1.4.0"})["ok"]
    assert not runner.invoke("restartUpdate", {"version": "1.5.0", "confirm": True})["ok"]
    monkeypatch.setattr(local, "cached_version", lambda: None)
    assert not runner.invoke("restartUpdate", {"version": "1.4.0", "confirm": True})["ok"]
    assert not runner.done.is_set()


def test_update_check_schedule_focus_and_manual(tmp_path, monkeypatch):
    from tnlx import updates
    monkeypatch.setattr(local, "portable_updates", lambda: True)
    calls = []
    def stage(*args, **kwargs):
        calls.append(1)
        return "1.5.0"
    monkeypatch.setattr(updates, "stage", stage)
    with local.LocalApp(tmp_path, {}) as app:
        def check(reason, now):
            result = app.check_updates(reason, now)
            return result.result(timeout=3) if isinstance(result, local.Future) else result
        first = check("timer", 1000)
        assert first["lastCheck"] == 1000 and first["nextCheck"] == 1900
        assert check("focus", 1299)["version"] == "1.5.0"
        assert len(calls) == 1
        assert check("focus", 1300)["nextCheck"] == 2200
        check("timer", 2199)
        assert len(calls) == 2
        check("timer", 2200)
        assert len(calls) == 3
        assert check("manual", 2201)["lastCheck"] == 2201
        assert len(calls) == 4


def test_update_check_shares_work_and_reports_failure(tmp_path, monkeypatch):
    from tnlx import updates
    monkeypatch.setattr(local, "portable_updates", lambda: True)
    ready = threading.Event()
    def stage(*args, **kwargs):
        ready.wait(2)
        raise OSError("offline")
    monkeypatch.setattr(updates, "stage", stage)
    monkeypatch.setattr(local, "cached_version", lambda: "1.5.0")
    with local.LocalApp(tmp_path, {}) as app:
        job = app.invoke("updateStatus", {"check": "manual"})
        assert app.invoke("updateStatus", {"check": "focus"}) is job
        assert app.invoke("heartbeat", {}) == {"ok": True}
        ready.set()
        result = job.result(timeout=3)
        assert result["failed"] and result["version"] == "1.5.0"
        assert result["nextCheck"] - result["lastCheck"] == 900


def test_update_check_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "portable_updates", lambda: False)
    with local.LocalApp(tmp_path, {}) as app:
        assert not app.invoke("updateStatus", {"check": "manual"})["enabled"]


def test_reuses_successful_portable_startup_check(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(local, "portable_updates", lambda: True)
    from tnlx import updates
    monkeypatch.setattr(updates, "stage", lambda *args, **kwargs: None)
    monkeypatch.setitem(sys.modules, "_tnlx_update", SimpleNamespace(last_verified=1000))
    with local.LocalApp(tmp_path, {}) as app:
        result = app.check_updates("timer", 1005)
        assert result["lastCheck"] == 1000 and result["nextCheck"] == 1900
        assert app.check_job is None


def test_language_survives_port_changes_without_profile_edits(tmp_path, runner, monkeypatch):
    marker = tmp_path / "ui" / "language"
    monkeypatch.setattr(local, "LANGUAGE_FILE", marker)
    assert runner.invoke("language", {})["language"] == "auto"
    assert not marker.exists()
    for choice in ("pt-PT", "pt-BR", "es-ES", "en-US", "auto"):
        assert runner.invoke("language", {"language": choice})["ok"]
        with local.LocalApp(tmp_path, {}) as second:
            assert second.invoke("language", {})["language"] == choice
    assert not runner.invoke("language", {"language": "../bad"})["ok"]
    assert not (tmp_path / "app_config.json").exists()


@pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="Portable launcher platforms")
def test_mcp_stages_and_activates_on_reconnect(portable_package, tmp_path):
    """Exercise the packaged stdio transport, shared cache and real bootstrap."""
    import asyncio
    import socket
    from hashlib import sha256

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from tnlx.application.updates import VERSION

    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "app_config.json").write_text('{"ssh_host":"jump.test","custom":123}')
    (profile / "tuneis.csv").write_text("LAB;test;2123;example.test;80\n")
    (profile / "tuneis.local.csv").write_text("LAB;db;2124;example.test;443\n")

    def snapshot():
        return {p.name: p.read_bytes() for p in profile.iterdir()}

    before = snapshot()
    key = Ed25519PrivateKey.generate()
    release = tmp_path / "release.pyz"
    with ZipFile(portable_package) as source, ZipFile(release, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "tnlx/application/updates.py":
                data = data.replace(VERSION.encode(), b"99.1.0")
            target.writestr(name, data)
    message = f"tnlx-v1 99.1.0 {sha256(release.read_bytes()).hexdigest()}".encode()
    (tmp_path / "tnlx.sig").write_bytes(message + b" " + key.sign(message).hex().encode())
    # Only the test process sees this temporary release key and simulated OS consent.
    driver = """
import sys
from pathlib import Path
original, public = sys.argv[1:]
root = Path(original).parent
sys.path.insert(0, original)
from tnlx.application import updates
from tnlx.infrastructure import local_approval
from tnlx.mcp_server import main
updates.PUBLIC = public
updates.download = lambda url, limit: (root / ("tnlx.sig" if url.endswith(".sig") else "release.pyz")).read_bytes()
local_approval.confirm = lambda message: "99.1.0" in message
main()
"""
    restart = """
import sys
original, public = sys.argv[1:]
sys.path.insert(0, original)
import _tnlx_update as bootstrap
bootstrap.PUBLIC = public
sys.argv[:] = [original, "--mcp"]
bootstrap.launch(bootstrap.VERSION)
raise AssertionError("cached release not activated")
"""

    async def session(script):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-c", script, str(portable_package), key.public_key().public_bytes_raw().hex()],
            env={
                "TNLX_MCP_APP_UPDATES": "1",
                "TNLX_MCP_PROFILE": str(profile),
                "TNLX_UPDATES": "offline" if script == restart else "",
                "LOCALAPPDATA": str(tmp_path), "APPDATA": str(tmp_path),
                "USERPROFILE": str(tmp_path), "HOME": str(tmp_path),
            },
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(name, **args):
                reply = await client.call_tool(name, args)
                assert not reply.isError
                data = json.loads(reply.content[0].text)
                assert data["_exit_code"] == 0, data
                return data

            if script == restart:
                assert (await call("app_version"))["result"]["current_version"] == "99.1.0"
                assert "app_update" not in await call("setup_status")
                return
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert "app_update" in tools and "tunnel_up" not in tools
            for _ in range(50):
                reply = await call("setup_status")
                if "app_update" in reply:
                    break
                await asyncio.sleep(0.05)
            assert reply["app_update"]["available_version"] == "99.1.0"
            assert (await call("app_check_update"))["result"]["status"] == "available"
            result = await call("app_update", version="99.1.0", confirm=True)
            assert result["result"]["restart_required"]
            assert (await call("app_version"))["result"]["current_version"] == VERSION
            assert (await call("setup_status"))["app_update"]["restart_required"]

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with socket.create_connection(listener.getsockname(), timeout=3) as connection:
            peer, _ = listener.accept()
            with peer:
                peer.settimeout(3)
                for script in (driver, restart):
                    asyncio.run(asyncio.wait_for(session(script), 30))
                    connection.sendall(b"x")
                    assert peer.recv(1) == b"x"
                    assert snapshot() == before
