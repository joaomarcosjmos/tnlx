import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tnlx import cli, state
from tnlx import desktop_bridge as bridge
from tnlx.tunnel import Tunnel


@pytest.fixture
def lab(tmp_path, monkeypatch):
    cfg = tmp_path / "tuneis.csv"
    cfg.write_text("LAB;db;3123;db.test;80\nLAB;api;3124;api.test;80\n")
    (tmp_path / "app_config.json").write_text(
        json.dumps({"ssh_host": "jump", "gui_auto_reconnect": True})
    )
    monkeypatch.setattr("tnlx.app_config.CONFIG_PATH", tmp_path / "app_config.json")
    monkeypatch.setattr("tnlx.doctor.check_ssh_binary", lambda: {"severity": "ok"})
    monkeypatch.setattr("tnlx.doctor._probe_port_locally", lambda port: False)
    proc = Mock(pid=4242)
    proc.username.return_value = "user"
    proc.create_time.return_value = 1
    proc.name.return_value = "ssh"
    proc.cmdline.return_value = Tunnel(
        "LAB", "db", "3123", "db.test", "80", "jump"
    )._build_ssh_cmd()[0]
    proc.net_connections.return_value = [
        SimpleNamespace(status="LISTEN", laddr=SimpleNamespace(port=3123))
    ]
    monkeypatch.setattr("tnlx.sessions.psutil.Process", lambda *a: proc)
    run = []
    monkeypatch.setattr(state, "list_running_tunnels", lambda: run)
    start = Mock(return_value=(True, "", 4242))
    monkeypatch.setattr(Tunnel, "start_detached", start)
    monkeypatch.setattr(state, "stop_tunnel_by_pid", Mock(return_value=True))
    s = bridge.Session(tmp_path)
    rev = s.dispatch({"op": "snapshot"})["revision"]
    return SimpleNamespace(
        proc=proc,
        run=run,
        start=start,
        s=s,
        cli=SimpleNamespace(file=str(cfg), target="LAB/db", json_output=True),
        req=dict(revision=rev, targets=[dict(group="LAB", service="db")]),
    )


def report(lab):
    lab.run.append(dict(pid=4242, local_port=3123, remote_ip="db.test", remote_port=80))


def test_external_process_preserved_even_if_argv_matches(lab):
    report(lab)
    cli.cmd_down(lab.cli)
    state.stop_tunnel_by_pid.assert_not_called()
    assert lab.s.dispatch({"op": "snapshot"})["rows"][0]["external"]
    assert lab.s.dispatch(dict(op="down", **lab.req))["results"][0]["action"] == "skipped"
    lab.proc.terminate.assert_not_called()


@pytest.mark.parametrize(
    "reason", ["multiplex", "pid", "other", "user", "argv", "duplicate", "none"]
)
def test_stop_only_own_single_instance(lab, reason):
    lab.s.dispatch(dict(op="up", **lab.req))
    report(lab)
    if reason == "multiplex":
        lab.proc.cmdline.return_value += ["-L", "4010:other:80"]
    if reason == "pid":
        lab.proc.create_time.return_value = 2
    if reason == "user":
        lab.proc.username.return_value = "another"
    if reason == "argv":
        lab.proc.cmdline.return_value[-1] = "other"
    if reason == "other":
        lab.run[0]["remote_port"] = 8080
    if reason == "duplicate":
        lab.run.append(dict(lab.run[0], pid=5050))
    cli.cmd_down(lab.cli)
    state.stop_tunnel_by_pid.assert_not_called()
    assert lab.proc.terminate.call_count == int(reason == "none")


def test_stop_when_down_cancels_desktop_retry(lab, monkeypatch):
    clock = Mock(return_value=0)
    monkeypatch.setattr("tnlx.desktop_management.monotonic", clock)
    lab.s.dispatch(dict(op="up", **lab.req))
    cli.cmd_down(lab.cli)
    clock.return_value = 10
    result = lab.s.dispatch(dict(op="tick", revision=lab.req["revision"]))
    assert lab.start.call_count == 1 and not result["rows"][0].get("reconnecting")


def test_web_preserves_conflict(lab):
    from tnlx.web.app import TargetBody, create_app

    report(lab)
    lab.run[0]["remote_port"] = 8080
    endpoint = next(
        r.endpoint
        for r in create_app(lab.cli.file).routes
        if getattr(r, "path", None) == "/api/down"
    )
    result = endpoint(TargetBody(target="LAB/db"))
    state.stop_tunnel_by_pid.assert_not_called()
    assert result[0]["action"] == "skipped"


def test_retries_stop_on_authentication_failure(lab, monkeypatch):
    clock = Mock(return_value=0)
    monkeypatch.setattr("tnlx.desktop_management.monotonic", clock)
    lab.s.dispatch(dict(op="up", **lab.req))
    lab.start.return_value = (False, "Permission denied (publickey)", None)
    clock.return_value = 5
    result = lab.s.dispatch(dict(op="tick", revision=lab.req["revision"]))
    assert not result["rows"][0].get("reconnecting")


def test_batch_parallel_but_ordered(lab, monkeypatch):
    from threading import Barrier

    wait = Barrier(2, timeout=2)

    def operation(op, catalog, row, *args, **kwargs):
        wait.wait()
        return "reachable", int(row["local_port"])

    monkeypatch.setattr(bridge, "operate", operation)
    lab.req["targets"].append(dict(group="LAB", service="api"))
    result = lab.s.dispatch(dict(op="check", **lab.req))
    assert [r["latency_ms"] for r in result["results"]] == [3123, 3124]


def test_pending_listener_is_not_ready(lab, monkeypatch):
    monkeypatch.setattr("tnlx.sessions.time.time", lambda: 5)
    lab.s.dispatch(dict(op="up", **lab.req))
    report(lab)
    lab.proc.net_connections.return_value = []
    assert lab.s.dispatch({"op": "snapshot"})["rows"][0]["starting"]


def test_version_check_is_explicit_and_has_no_profile_data(lab, monkeypatch):
    from io import BytesIO

    request = Mock(return_value=BytesIO(b'{"tag_name":"v1.10.0"}'))
    monkeypatch.setattr("urllib.request.urlopen", request)
    lab.s.dispatch({"op": "snapshot"})
    request.assert_not_called()
    assert lab.s.dispatch({"op": "version"}) == {"version": "1.10.0"}
    assert (
        request.call_args.args[0].full_url
        == "https://api.github.com/repos/joaomarcosjmos/tnlx/releases/latest"
    )
    for tag in ("untrusted.invalid", "v1.4.5-rc.1"):
        request.return_value = BytesIO(json.dumps({"tag_name": tag}).encode())
        assert lab.s.request(dict(v=1, id="1", op="version"))["error"] == "network"


def test_listener_suggests_personal_override_and_rechecks_at_commit(lab, monkeypatch):
    import socket
    from pathlib import Path

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        csv = Path(lab.cli.file)
        before = f"LAB;db;{port};db.test;80\nLAB;api;{port + 1 if port < 65535 else 11215};api.test;80\n".encode()
        csv.write_bytes(before)

        def snap():
            return lab.s.dispatch({"op": "snapshot"})

        state0 = snap()
        row = state0["rows"][0]
        assert row["state"] == "conflict" and row["port_issue"] == "occupied"
        assert int(row["suggested_port"]) not in {int(r["local_port"]) for r in state0["rows"]}
        act = lab.s.dispatch(dict(op="up", revision=state0["revision"], targets=lab.req["targets"]))
        assert act["results"][0]["action"] == "skipped"
        lab.start.assert_not_called()

        def stage(value):
            return lab.s.request(
                dict(
                    v=1,
                    id="1",
                    op="prepare",
                    revision=state0["revision"],
                    kind="edit",
                    payload=dict(scope="local", target=lab.req["targets"][0], alternative=value),
                )
            )

        assert stage(state0["rows"][1]["local_port"])["error"] == "conflict"
        draft = stage(row["suggested_port"])
        assert draft["ok"] and draft["file"] == "tuneis.local.csv"
        assert f"de {port} para {row['suggested_port']}" in draft["changes"][0]
        local = csv.with_suffix(".local.csv")
        assert not local.exists()

        def commit(d):
            return lab.s.request(dict(v=1, id="2", op="commit", token=d["token"]))

        with socket.socket() as busy:
            busy.bind(("127.0.0.1", int(row["suggested_port"])))
            busy.listen()
            assert commit(draft)["error"] == "conflict"
            assert not local.exists()
        updated = commit(stage(row["suggested_port"]))
        assert updated["ok"] and updated["rows"][0]["origin"] == "local"
        assert updated["rows"][0]["local_port"] == row["suggested_port"]
        assert csv.read_bytes() == before
        assert listener.getsockname()[1] == port
        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()
        lab.proc.terminate.assert_not_called()
        lab.start.assert_not_called()


def test_duplicate_catalog_ports_and_existing_ssh(lab, monkeypatch):
    from pathlib import Path

    path = Path(lab.cli.file)
    path.write_text("LAB;db;3123;db.test;80\nLAB;api;3123;api.test;80\n")
    snap = lab.s.dispatch({"op": "snapshot"})
    assert all(r["state"] == "conflict" and r["port_issue"] == "duplicate" for r in snap["rows"])
    assert len({r["suggested_port"] for r in snap["rows"]}) == 2
    assert snap["rows"][0]["port_peer"] == "LAB / api"
    result = lab.s.dispatch(dict(op="up", targets=lab.req["targets"], revision=snap["revision"]))
    assert result["results"][0]["action"] == "skipped"
    report(lab)
    live = lab.s.dispatch({"op": "snapshot"})["rows"]
    assert live[0]["state"] == "up" and live[0]["external"]
    assert live[1]["state"] == "conflict" and live[1]["port_issue"] == "ssh"
    result = lab.s.dispatch(dict(op="up", targets=lab.req["targets"], revision=snap["revision"]))
    assert result["results"][0]["action"] == "noop"
    lab.start.assert_not_called()
    lab.proc.terminate.assert_not_called()


def test_same_port_local_layer_backup(lab):
    from pathlib import Path

    report(lab)
    lab.run[0]["remote_port"] = 8080
    local = Path(lab.cli.file).with_suffix(".local.csv")
    before = b"LAB;db;3123;db.test;80\n"
    local.write_bytes(before)
    snap = lab.s.dispatch({"op": "snapshot"})
    row = snap["rows"][0]
    draft = lab.s.dispatch(
        dict(
            op="prepare",
            kind="edit",
            revision=snap["revision"],
            payload=dict(
                scope="local", target=lab.req["targets"][0], alternative=row["suggested_port"]
            ),
        )
    )
    lab.s.dispatch(dict(op="commit", token=draft["token"]))
    assert local.with_suffix(".csv.bak").read_bytes() == before
    assert local.read_text().count("LAB;db;") == 1
    lab.proc.terminate.assert_not_called()


def active_link(lab):
    lab.s.dispatch(dict(op="up", **lab.req))
    report(lab)
    row = lab.s.dispatch({"op": "snapshot"})["rows"][0]
    return dict(
        v=1,
        id="link",
        op="open_tunnel",
        revision=lab.req["revision"],
        target=lab.req["targets"][0],
        instance=row["instance"],
        scheme="https",
        path="/index.html",
    )


def test_open_only_local_web_address_for_confirmed_instance(lab, monkeypatch):
    browser = Mock(return_value=True)
    monkeypatch.setattr("webbrowser.open", browser)
    args = active_link(lab)
    browser.assert_not_called()
    assert lab.s.request(args)["ok"]
    browser.assert_called_once_with("https://127.0.0.1:3123/index.html", new=2)
    assert lab.s.request(dict(args, scheme="http", path="/"))["ok"]
    browser.assert_called_with("http://127.0.0.1:3123/", new=2)
    browser.return_value = False
    assert lab.s.request(args)["error"] == "browser"
    assert lab.start.call_count == 1
    lab.proc.terminate.assert_not_called()


def test_link_requires_same_active_tunnel_and_plain_path(lab, monkeypatch):
    browser = Mock()
    monkeypatch.setattr("webbrowser.open", browser)
    args = active_link(lab)
    for path in [
        "//example.test",
        "https://example.test",
        "/..",
        "/a/../b",
        "/a/./b",
        "/bad\\path",
        "/%2f",
        "/?key=value",
        "/#section",
        "/\n",
        "/" + "a" * 257,
    ]:
        assert lab.s.request(dict(args, path=path))["error"] == "invalid"
    for change in (
        dict(scheme="file"),
        dict(target=dict(group="LAB", service="db", port=8080)),
        dict(scheme="ftp"),
    ):
        assert not lab.s.request(dict(args, **change))["ok"]
    for change in (
        dict(revision="wrong"),
        dict(instance="changed"),
        dict(target=dict(group="LAB", service="api")),
    ):
        assert lab.s.request(dict(args, **change))["error"] == "stale"
    lab.proc.net_connections.return_value = []
    assert not lab.s.request(args)["ok"]
    lab.proc.net_connections.return_value = [
        SimpleNamespace(status="LISTEN", laddr=SimpleNamespace(port=3123))
    ]
    lab.proc.create_time.return_value = 2
    assert not lab.s.request(args)["ok"]
    external = lab.s.dispatch({"op": "snapshot"})["rows"][0]
    assert (
        external["external"] and not lab.s.request(dict(args, instance=external["instance"]))["ok"]
    )
    lab.run.clear()
    assert not lab.s.request(args)["ok"]
    browser.assert_not_called()
    lab.proc.terminate.assert_not_called()


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        ("Permission denied (publickey).", "auth"),
        ("Host key verification failed.", "host_unverified"),
        ("REMOTE HOST IDENTIFICATION HAS CHANGED! Host key verification failed.", "host_changed"),
        ("Load key file: invalid format. Permission denied", "key_format"),
        ("Load key file: bad permissions. Permission denied", "key_permissions"),
    ],
)
def test_ssh_failure_reports_only_specific_guidance(lab, error, reason):
    lab.start.return_value = (False, error, None)
    result = lab.s.dispatch(dict(op="up", **lab.req))["results"][0]
    assert result["reason"] == reason
    assert error not in json.dumps(result)


@pytest.mark.parametrize(
    ("origin", "destination"), [("cli", "desktop"), ("desktop", "mcp"), ("mcp", "cli")]
)
def test_tunnel_lifecycle_shared_by_cli_mcp_and_desktop(
    lab, tmp_path, monkeypatch, capsys, origin, destination
):
    """Use the same existing profile and session record through each public entry."""
    from pathlib import Path

    pytest.importorskip("mcp")
    from tnlx import mcp_server, sessions

    monkeypatch.delenv("TNLX_MCP_BLOCK_GROUPS", raising=False)
    monkeypatch.setattr(sessions, "port_busy", lambda port: False)
    source = Path(lab.cli.file)
    overlay = source.with_suffix(".local.csv")
    overlay.write_text("LAB;db;3123;overlay.test;81\n", encoding="utf-8")
    profile = tmp_path / "app_config.json"
    key = tmp_path / "fixture.key"
    key.touch()
    profile.write_text(
        json.dumps({
            "ssh_host": "default.test",
            "jump_hosts": {"LAB": "jump.test"},
            "ssh_identity_file": str(key),
            "ssh_agent": True,
            "custom": {"keep": True},
        }),
        encoding="utf-8",
    )
    files = (profile, source, overlay)
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in files}
    revision = lab.s.dispatch({"op": "snapshot"})["revision"]
    lab.req["revision"] = revision

    def start(tunnel):
        assert tunnel.ssh_host == "jump.test"
        assert tunnel.ssh_identity_file == str(key)
        assert tunnel.ssh_agent is True
        assert (tunnel.remote_ip, int(tunnel.remote_port)) == ("overlay.test", 81)
        lab.proc.cmdline.return_value = tunnel._build_ssh_cmd()[0]
        lab.run.append(dict(pid=4242, local_port=3123, remote_ip="overlay.test", remote_port=81))
        return True, "", 4242

    def start_detached(tunnel):
        return lab.start(tunnel)

    lab.start.side_effect = start
    monkeypatch.setattr(Tunnel, "start_detached", start_detached)
    lab.proc.terminate.side_effect = lab.run.clear

    def cli_result(operation):
        selector = ["--group", "LAB", "--name", "db"] if operation == "status" else ["LAB/db"]
        assert cli.main([operation, "--file", str(source), "--json", *selector]) == cli.EXIT_OK
        captured = capsys.readouterr()
        assert captured.err == ""
        return json.loads(captured.out)

    def mcp_result(operation):
        if operation == "status":
            reply = mcp_server.tunnels_status(group="LAB", service="db", file=str(source))
        else:
            tool = mcp_server.tunnel_up if operation == "up" else mcp_server.tunnel_down
            reply = tool(target="LAB/db", file=str(source))
        assert reply["_exit_code"] == cli.EXIT_OK
        return reply["result"]

    def desktop_result(operation):
        request = {"op": "snapshot"} if operation == "status" else dict(op=operation, **lab.req)
        reply = lab.s.request(dict(v=1, id="lifecycle", **request))
        assert reply["ok"]
        if operation == "status":
            return [row for row in reply["rows"] if row["service"] == "db"]
        return reply["results"]

    entries = {"cli": cli_result, "mcp": mcp_result, "desktop": desktop_result}

    def assert_state(expected):
        for entry in entries.values():
            (row,) = entry("status")
            assert (row["group"], row["service"], row["state"]) == ("LAB", "db", expected)
            assert int(row["local_port"]) == 3123

    assert_state("down")
    assert entries[origin]("up")[0]["action"] == "started"
    assert_state("up")
    for entry in entries.values():
        assert entry("up")[0]["action"] == "noop"
    lab.start.assert_called_once()
    assert entries[destination]("down")[0]["action"] == "stopped"
    assert_state("down")
    for entry in entries.values():
        assert entry("down")[0]["action"] == "noop"
    lab.proc.terminate.assert_called_once()
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in files} == before


@pytest.mark.parametrize("operation", ["tunnel_up", "tunnel_down"])
@pytest.mark.parametrize("target", ["LAB", "lab/db"])
def test_mcp_blocked_group_refuses_mutation_before_dispatch(lab, monkeypatch, operation, target):
    pytest.importorskip("mcp")
    from tnlx import mcp_server

    monkeypatch.setenv("TNLX_MCP_BLOCK_GROUPS", " lab ")
    invoke = Mock()
    monkeypatch.setattr(mcp_server, "_invoke", invoke)
    result = getattr(mcp_server, operation)(target=target, file=lab.cli.file)
    assert result["_exit_code"] == cli.EXIT_CONFIG
    assert result["result"]["error"] == "group_blocked"
    assert result["result"]["target"] == target
    invoke.assert_not_called()


def test_cli_batch_preserves_partial_success_and_port_conflict_exit_code(lab, monkeypatch, capsys):
    from tnlx import sessions

    monkeypatch.setattr(sessions, "port_busy", lambda port: False)
    lab.run.append(dict(pid=5151, local_port=3124, remote_ip="other.test", remote_port=80))
    arguments = ["up", "LAB", "--file", lab.cli.file, "--json"]
    with pytest.raises(SystemExit) as failure:
        cli.main(arguments)
    assert failure.value.code == cli.EXIT_PORT_BUSY
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out) == [
        dict(group="LAB", service="db", local_port=3123, action="started", pid=4242),
        dict(group="LAB", service="api", local_port=3124, error="port_in_use",
             port=3124, holder_pid=5151),
    ]
    lab.start.assert_called_once()
    lab.proc.terminate.assert_not_called()


def test_concurrent_batches_cannot_start_two_sessions_on_one_port(lab, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from tnlx import sessions
    from tnlx.application import tunnels

    original_inspect = tunnels.inspect_forwards
    both_observed = Barrier(2)

    def inspect(rows):
        observed = original_inspect(rows)
        both_observed.wait(timeout=5)
        return observed

    def start(tunnel):
        lab.proc.cmdline.return_value = tunnel._build_ssh_cmd()[0]
        lab.run.append(dict(pid=4242, local_port=3123, remote_ip=tunnel.remote_ip, remote_port=80))
        lab.start()
        return True, "", 4242

    monkeypatch.setattr(tunnels, "inspect_forwards", inspect)
    monkeypatch.setattr(sessions, "port_busy", lambda port: False)
    monkeypatch.setattr(Tunnel, "start_detached", start)
    config = {"ssh_host": "jump.test", "ssh_agent": False}

    def run(service):
        row = dict(group="LAB", service=service, local_port=3123, remote_ip=service, remote_port=80)
        return tunnels.start_batch([row], source=lab.cli.file, config=config)[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, ("one.test", "two.test")))

    assert sorted(result["action"] for result in results) == ["failed", "started"]
    assert next(result["error"] for result in results if result["action"] == "failed") == "conflict"
    lab.start.assert_called_once()
    lab.proc.terminate.assert_not_called()
