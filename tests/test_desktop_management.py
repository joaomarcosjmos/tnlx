import io
import json
from unittest.mock import Mock

import pytest

from tnlx import state
from tnlx.desktop_bridge import Session
from tnlx.tunnel import Tunnel


@pytest.fixture
def s(tmp_path, monkeypatch):
    (tmp_path / "tuneis.csv").write_bytes(
        b"# grupo;servico;porta_local;ip_remoto;porta_remota\r\n# preservar\r\nLAB;api;3123;api.test;80\r\n"
    )
    (tmp_path / "app_config.json").write_text(
        json.dumps(
            {"ssh_host": "jump", "custom": 123, "shared_csv_url": "https://demo.test/list.csv"}
        )
    )
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    return Session(tmp_path)


def send(s, op="snapshot", **fields):
    return s.request(dict(v=1, id="1", op=op, **fields))


def stage(s, kind, **payload):
    return send(s, "prepare", kind=kind, revision=send(s)["revision"], payload=payload)


def commit(s, draft):
    assert draft["ok"], draft
    return send(s, "commit", token=draft["token"])


row = dict(group="LAB", service="db", local_port="3333", remote_ip="db.test", remote_port="5432")


def test_crud_and_rollback(s, tmp_path):
    path = tmp_path / "tuneis.csv"
    before = path.read_bytes()
    draft = stage(s, "add", scope="shared", row=row)
    assert path.read_bytes() == before
    assert commit(s, draft)["ok"]
    assert path.read_bytes().startswith(before)
    assert path.with_suffix(".csv.bak").read_bytes() == before
    assert not commit(s, draft)["ok"]
    assert not stage(s, "add", scope="shared", row=row)["ok"]
    target = {"group": "LAB", "service": "db"}
    overwrite = stage(s, "add", scope="local", row=dict(row, remote_ip="new.test"))
    assert commit(s, overwrite)["ok"]
    assert send(s)["rows"][1]["remote_ip"] == "new.test"
    edit = stage(s, "edit", scope="local", target=target, row=dict(row, service="other"))
    assert commit(s, edit)["ok"]
    assert len(send(s)["rows"]) == 3
    assert commit(s, stage(s, "remove", scope="local", target=dict(target, service="other")))["ok"]
    assert commit(s, stage(s, "restore", scope="shared"))["ok"]
    assert path.read_bytes() == before


def test_preview_validation_and_stale(s, tmp_path):
    for bad in [
        dict(row, local_port="0"),
        dict(row, remote_ip="-bad"),
        dict(row, service=" "),
        dict(row, remote_port="65536"),
    ]:
        assert not stage(s, "add", scope="local", row=bad)["ok"]
    assert not stage(s, "import", scope="shared", text="[]")["ok"]
    assert not stage(s, "pull", url="file:///not-allowed")["ok"]
    staged = stage(s, "import", scope="shared", text=json.dumps([row]))
    path = tmp_path / "tuneis.csv"
    path.write_text("LAB;abc;2222;db.test;80\n")
    assert commit(s, staged)["error"] == "stale"
    assert "abc" in path.read_text()


def test_pull_and_profile(s, tmp_path, monkeypatch):
    fake = Mock(return_value=io.BytesIO(b"LAB;new;8080;web.test;80\n"))
    monkeypatch.setattr("tnlx.desktop_management.urlopen", fake)
    draft = stage(s, "pull", url="")
    assert commit(s, draft)["ok"]
    fake.assert_called_once()
    assert send(s)["rows"][0]["service"] == "new"
    assert commit(
        s, stage(s, "settings", ssh_host="user@demo", dark_mode=True, gui_auto_reconnect=True)
    )["ok"]
    saved = json.loads((tmp_path / "app_config.json").read_text())
    assert saved["custom"] == 123 and saved["ssh_host"] == "user@demo"
    assert not stage(s, "settings", ssh_host="-bad")["ok"]
    assert not stage(s, "settings", ssh_identity_file="/path")["ok"]


def test_do_not_orphan_active(s, monkeypatch):
    draft = stage(s, "import", scope="shared", text=json.dumps(row))
    monkeypatch.setattr(
        state,
        "list_running_tunnels",
        lambda: [dict(pid=1, local_port=3123, remote_ip="api.test", remote_port=80)],
    )
    assert commit(s, draft)["error"] == "active"


def test_reconnect_only_owned_after_backoff(s, monkeypatch):
    clock = Mock(return_value=0)
    monkeypatch.setattr("tnlx.desktop_management.monotonic", clock)
    start = Mock(return_value=(True, "", 101))
    monkeypatch.setattr(Tunnel, "start_detached", start)
    monkeypatch.setattr("tnlx.doctor._probe_port_locally", lambda port: False)
    monkeypatch.setattr("tnlx.doctor.check_ssh_binary", lambda: {"severity": "ok"})
    req = dict(targets=[dict(group="LAB", service="api")], revision=send(s)["revision"])
    assert send(s, "up", **req)["ok"]
    send(s)
    assert start.call_count == 1
    assert send(s)["rows"][0]["reconnecting"]
    clock.return_value = 5
    send(s, "tick", revision=req["revision"])
    assert start.call_count == 2
    send(s, "down", **req)
    assert not send(s)["rows"][0].get("reconnecting")
    clock.return_value = 50
    send(s, "tick", revision=req["revision"])
    assert start.call_count == 2


def test_initialize_and_export(tmp_path, s):
    body = send(s, "export", revision=send(s)["revision"])["text"]
    assert "localhost:3123" in body
    assert not send(s, "initialize")["ok"]
    blank = Session(tmp_path / "new")
    assert send(blank, "initialize")["rows"] == []
    assert not send(blank, "initialize")["ok"]


def test_manual_reload(s, tmp_path):
    snap = commit(s, stage(s, "settings", autoreload=False, refresh_interval=3))
    assert snap["settings"]["refresh_interval"] == 3
    path = tmp_path / "tuneis.csv"
    path.write_bytes(path.read_bytes() + b"# change\n")
    assert send(s, "tick", revision=snap["revision"])["error"] == "stale"
    assert send(s)["revision"] != snap["revision"]


def test_switch_source_and_preferences(s, tmp_path):
    a = commit(s, stage(s, "settings", remember=True, default_group="LAB", pause_on_blur=False))
    assert a["settings"]["default_group"] == "LAB"
    assert a["settings"]["saved_source"] and not a["settings"]["pause_on_blur"]
    path = tmp_path / "other.csv"
    path.write_text("LAB;abc;2222;db.test;80\n")
    assert not send(s, "selectSource", kind="csv", path=str(path))["settings"]["saved_source"]


def test_repair_csv(s, tmp_path):
    path = tmp_path / "tuneis.csv"
    path.write_text("LAB;incomplete;22\n")
    replacement = stage(s, "document", text="LAB;valid;22;lab.test;22\n")
    assert commit(s, replacement)["rows"][0]["service"] == "valid"


def test_full_editor(s, tmp_path):
    revision = send(s)["revision"]
    text = send(s, "document", scope="shared", revision=revision)["text"]
    assert "# preservar" in text
    assert not stage(s, "document", scope="shared", text=text + "LAB;bad;0;-bad;22\n")["ok"]
    pending = stage(s, "document", scope="shared", text=text + "LAB;web;1234;web.test;80\n")
    assert len(commit(s, pending)["rows"]) == 2
    assert (tmp_path / "tuneis.csv").read_bytes().startswith(text.encode())


def test_restart_requires_successful_stop(s, monkeypatch):
    op = Mock(return_value=("skipped", "unsafe"))
    monkeypatch.setattr("tnlx.desktop_bridge.operate", op)
    req = dict(targets=[dict(group="LAB", service="api")], revision=send(s)["revision"])
    assert send(s, "restart", **req)["results"][0]["reason"] == "unsafe"
    assert op.call_count == 1 and op.call_args.args[0] == "down"
    op.side_effect = [("stopped", None), ("started", None)]
    assert send(s, "restart", **req)["results"][0]["action"] == "started"
    assert op.call_args.args[0] == "up"


def test_apex(tmp_path, s):
    path = tmp_path / "example.json"
    path.write_text("{}")
    assert send(s, "apex", paths=[str(path)])["text"]
    assert "<html" in send(s, "apex", paths=[str(path)], html=True)["text"]


def test_tcp_latency(s, monkeypatch):
    from unittest.mock import MagicMock

    monkeypatch.setattr("socket.create_connection", MagicMock())
    req = dict(targets=[dict(group="LAB", service="api")], revision=send(s)["revision"])
    assert send(s, "check", **req)["results"][0]["latency_ms"] >= 0


def test_agent_preferences(s, tmp_path, monkeypatch):
    from tnlx import ssh_auth
    import subprocess

    monkeypatch.setattr(ssh_auth.Path, "home", lambda: tmp_path)
    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh/config").write_text("Host lab *\n  IdentityFile secret\n")
    probe = Mock(return_value=subprocess.CompletedProcess([], 0))
    monkeypatch.setattr(ssh_auth.subprocess, "run", probe)
    def prefs():
        return send(s, "preferences", revision=send(s)["revision"])
    result = prefs()
    assert result["aliases"] == ["lab"] and "secret" not in str(result)
    assert result["agent_status"] == "ready" and not result["ssh_agent"]
    assert probe.call_args.kwargs["stdout"] == subprocess.DEVNULL
    assert not stage(s, "settings", ssh_agent="yes")["ok"]
    assert commit(s, stage(s, "settings", ssh_agent=True))["ok"]
    assert prefs()["ssh_agent"]
    probe.return_value.returncode = 1
    assert prefs()["agent_status"] == "empty"
    probe.side_effect = subprocess.TimeoutExpired("ssh-add", 1)
    assert prefs()["agent_status"] == "unknown"


def test_save_environment_permissions_preserves_profile(s, tmp_path):
    path = tmp_path / "app_config.json"
    original = json.loads(path.read_text())
    assert not send(s)["settings"]["mcp_configured"]
    assert not stage(s, "settings", mcp_access={"LAB": "root"})["ok"]
    assert not stage(s, "settings", mcp_access={"other": "manage"})["ok"]
    proposal = stage(s, "settings", mcp_access={"LAB": "read"})
    assert json.loads(path.read_text()) == original
    assert commit(s, proposal)["ok"]
    assert send(Session(tmp_path))["settings"]["mcp_access"] == {"LAB": "read"}
    assert json.loads(path.read_text()) == {**original, "mcp_access": {"LAB": "read"}}

    (tmp_path / "tuneis.csv").write_text("QA;test;32121;example.test;80\n")
    session = Session(tmp_path)
    assert commit(session, stage(session, "settings", mcp_access={"LAB": "off", "QA": "off"}))["ok"]
    assert send(session)["settings"]["mcp_access"] == {"LAB": "off", "QA": "off"}
