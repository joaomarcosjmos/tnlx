import base64
import io
import json
import zipfile

import pytest

from tnlx import sessions, state
from tnlx.desktop_bridge import Session


@pytest.fixture
def profile(tmp_path, monkeypatch):
    (tmp_path / "demo.csv").write_bytes(b"LAB;api;18181;api.test;80\n")
    (tmp_path / "app_config.json").write_text(
        json.dumps({"csv_path": str(tmp_path / "demo.csv"), "ssh_agent": True})
    )
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    monkeypatch.setattr(sessions, "port_busy", lambda port: port == 18001)
    session = Session(tmp_path)

    def send(op, **args):
        return session.request(dict(v=1, id="preview", op=op, **args))

    return send


def prepare(send, body):
    return send(
        "prepare",
        revision=send("snapshot")["revision"],
        kind="merge",
        payload={"content": base64.b64encode(body).decode()},
    )


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as out:
        for name, data in files.items():
            out.writestr(name, data)
    return stream.getvalue()


NEW = b"LAB;new;18888;new.test;80\n"


def test_preview_preserves_both_layers_and_is_repeatable(profile, tmp_path):
    local = tmp_path / "demo.local.csv"
    local.write_bytes(b"\xef\xbb\xbf# keep\r\nLAB;api;18222;personal.test;80")
    original = {f: f.read_bytes() for f in tmp_path.iterdir() if f.is_file()}
    rows = (
        NEW + NEW + b"lab;API;18222;personal.test;80\n"
        b"LAB;clash;18222;x.test;80\nLAB;busy;18001;other.test;80\n"
        b"LAB;copy;19191;personal.test;80\n"
    )
    plan = prepare(profile, archive({"readme.txt": b"help", "data.csv": rows}))
    assert plan["ok"] and plan["file"] == local.name
    assert len(plan["changes"]) == 1 and len(plan["conflicts"]) == 3
    assert plan["existing"] == 2 and plan["preserved"] == 1
    assert all(f.read_bytes() == data for f, data in original.items())
    result = profile("commit", token=plan["token"])
    assert result["ok"] and len(result["rows"]) == 2
    assert local.read_bytes() == original[local] + b"\r\n" + NEW.replace(b"\n", b"\r\n")
    assert local.with_suffix(".csv.bak").read_bytes() == original[local]
    assert all(f.read_bytes() == data for f, data in original.items() if f != local)
    assert not profile("commit", token=plan["token"])["ok"]
    same = prepare(profile, NEW)
    assert same["ok"] and not same["token"] and not same["changes"]
    assert not profile("commit", token=None)["ok"]


def test_conflicting_input_never_chooses_a_winner(profile):
    data = NEW + b"LAB;NEW;18889;new.test;80\nLAB;c;18890;a.test;80\nLAB;d;18890;b.test;80\n"
    result = prepare(profile, data + b"LAB;api;12222;remote.test;80\n")
    assert len(result["conflicts"]) == 5 and not result["token"]


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not csv",
        NEW + b"bad",
        b"PK\x03\x04bad",
        archive({"a.csv": NEW, "b.csv": NEW}),
        archive({"../file.csv": NEW}),
        archive({"README.txt": b"only instructions"}),
    ],
)
def test_bad_files_cannot_modify_profile(profile, data, tmp_path):
    assert not prepare(profile, data)["ok"]
    assert not (tmp_path / "demo.local.csv").exists()


def test_recheck_before_apply(profile, tmp_path, monkeypatch):
    plan = prepare(profile, archive({"01-LEIA-ME.txt": b"help", "02-devops.txt": NEW}))
    monkeypatch.setattr(sessions, "port_busy", lambda p: p == 18888)
    assert profile("commit", token=plan["token"])["error"] == "conflict"
    monkeypatch.setattr(sessions, "port_busy", lambda p: False)
    plan = prepare(profile, NEW)
    local = tmp_path / "demo.local.csv"
    local.write_bytes(b"# changed")
    assert profile("commit", token=plan["token"])["error"] == "stale"
    assert local.read_bytes() == b"# changed"
