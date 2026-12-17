import io
import json
from unittest.mock import Mock

import pytest

from tnlx import desktop_bridge as bridge
from tnlx import state
from tnlx.tunnel import Tunnel


@pytest.fixture()
def session(tmp_path, monkeypatch):
    (tmp_path / "tuneis.csv").write_text(
        "LAB;db;1111;primary;22\nLAB;api;2222;api;80\n", encoding="utf-8"
    )
    (tmp_path / "tuneis.local.csv").write_text("LAB;db;3333;overlay;23\n", encoding="utf-8")
    (tmp_path / "app_config.json").write_text(
        json.dumps({"jump_hosts": {"LAB": "jump"}, "ssh_host": "secret", "custom": 123}),
        encoding="utf-8",
    )
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    return bridge.Session(tmp_path)


def send(s, op="snapshot", **fields):
    return s.request(dict(v=1, id="1", op=op, **fields))


def test_catalog(session, tmp_path):
    before = {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in tmp_path.iterdir()}
    snap = send(session)
    assert snap["ok"] and snap["overlay"] and "secret" not in str(snap)
    assert [r["local_port"] for r in snap["rows"]] == ["3333", "2222"]
    assert snap["rows"][0]["origin"] == "local"
    assert send(session, "doctor")["ok"]
    assert before == {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in tmp_path.iterdir()}


def test_reject_unsafe(session, tmp_path):
    snap = send(session)
    target = dict(group="LAB", service="db")
    for targets in (
        [],
        [target, target],
        [dict(target, pid=22)],
        [dict(group="", service="db")],
        [dict(group="LAB", service="other")],
    ):
        assert not send(session, "up", targets=targets, revision=snap["revision"])["ok"]
    assert not send(session, "shell")["ok"]
    (tmp_path / "tuneis.csv").write_text("LAB;a;0;no;1\nLAB;b;5;host;65536\n")
    assert send(session, "up", targets=[target], revision=snap["revision"])["error"] == "stale"
    assert [r["state"] for r in send(session)["rows"]] == ["invalid", "invalid", "down"]
    (tmp_path / "app_config.json").write_text("{")
    assert send(session)["error"] == "profile"


def test_protocol(session):
    payload = (
        b'{"v":1,"id":"a","op":"hello"}\n{bad}\n'
        + b"a" * (1024 * 1024 + 4)
        + b"\n"
        + b'{"v":1,"id":"b","op":"snapshot"}\n'
    )
    out = io.BytesIO()
    bridge.serve(session, io.BytesIO(payload), out)
    assert [json.loads(line)["ok"] for line in out.getvalue().splitlines()] == [
        True,
        False,
        False,
        True,
    ]


def test_source(session, tmp_path):
    other = tmp_path / "tést.csv"
    other.write_text("NEW;x;65535;host;1\n")
    snap = send(session, "selectSource", kind="csv", path=str(other))
    assert snap["rows"][0]["group"] == "NEW"
    assert not send(session, "selectSource", kind="csv", path="missing")["ok"]
    assert send(session)["source"] == other.name
    assert send(session, "selectSource", kind="profile", path=str(tmp_path))["overlay"]


def test_actions(session, monkeypatch):
    proc = Mock()
    proc.pid = 187
    proc.username.return_value = "user"
    proc.create_time.return_value = 1
    proc.net_connections.return_value=[]
    proc.name.return_value = "ssh"
    proc.cmdline.return_value = Tunnel(
        "LAB", "db", "3333", "overlay", "23", "jump"
    )._build_ssh_cmd()[0]
    monkeypatch.setattr("tnlx.desktop_actions.psutil.Process", lambda *a: proc)
    started = []

    def start(t):
        started.append(t.ssh_host)
        return True, "", 187

    monkeypatch.setattr(Tunnel, "start_detached", start)
    monkeypatch.setattr("tnlx.desktop_actions.doctor._probe_port_locally", lambda port: False)
    monkeypatch.setattr("tnlx.desktop_actions.doctor.check_ssh_binary", lambda: {"severity": "ok"})
    snap = send(session)
    req = dict(targets=[dict(group="LAB", service="db")], revision=snap["revision"])
    assert send(session, "up", **req)["results"][0]["action"] == "started"
    assert started == ["jump"]
    running = [dict(pid=187, local_port=3333, remote_ip="overlay", remote_port=23)]
    monkeypatch.setattr(state, "list_running_tunnels", lambda: running)
    first = send(session)["rows"][0]["instance"]
    assert send(session)["rows"][0]["instance"] == first
    assert send(session, "up", **req)["results"][0]["action"] == "noop"
    proc.create_time.return_value = 2
    assert send(session, "down", **req)["results"][0]["action"] == "skipped"
    proc.terminate.assert_not_called()
    assert send(session)["rows"][0]["instance"] != first
    proc.cmdline.return_value += ["-L", "8888:host:22"]
    assert send(session, "down", **req)["results"][0]["action"] == "skipped"
    proc.terminate.assert_not_called()
    proc.create_time.return_value = 1
    proc.cmdline.return_value = proc.cmdline.return_value[:-2]
    send(session)
    assert send(session, "down", **req)["results"][0]["action"] == "stopped"
    proc.terminate.assert_called_once()
    running[0]["remote_port"] = 24
    assert send(session, "down", **req)["results"][0]["action"] == "skipped"
    proc.terminate.assert_called_once()
