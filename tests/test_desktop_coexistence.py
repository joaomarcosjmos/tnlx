import json
import os
import subprocess
import sys
from pathlib import Path

from tnlx import app_config, cli, state


def test_stdio_roundtrip_without_classic_gui(tmp_path, monkeypatch, capsys):
    path = tmp_path / "tuneis.csv"
    path.write_text("LAB;metrics;11234;server.test;8080\n")
    monkeypatch.setattr(app_config, "CONFIG_PATH", tmp_path / "app_config.json")
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    assert cli.main(["status", "--json", "--file", str(path)]) == 0
    expected = json.loads(capsys.readouterr().out)[0]
    message = dict(v=1, id="1", op="selectSource", kind="profile", path=str(tmp_path))
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys,runpy;sys.modules['customtkinter']=None;runpy.run_module('tnlx.desktop_bridge',run_name='__main__')",
        ],
        env=dict(os.environ, PYTHONPATH=str(Path(__file__).parents[1] / "src")),
        input=json.dumps(message) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=True,
    )
    actual = json.loads(result.stdout)["rows"][0]
    assert all(
        str(expected[k]) == str(actual[k])
        for k in ("group", "service", "local_port", "remote_ip", "remote_port")
    )
    assert not result.stderr
