import json

from tnlx import app_config, cli, state


def test_cli_contract(tmp_path, monkeypatch, capsys):
    path = tmp_path / "example.csv"
    path.write_text("LAB;store;1234;db.test;5432\n", encoding="utf-8")
    monkeypatch.setattr(app_config, "CONFIG_PATH", tmp_path / "app_config.json")
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    monkeypatch.setattr(cli, "CSV_DEFAULT", str(path))
    assert cli.main(["list"]) == 0
    assert "localhost:1234" in capsys.readouterr().out
    for cmd in ("list", "status"):
        assert cli.main([cmd, "--file", str(path), "--json"]) == 0
        captured = capsys.readouterr()
        assert not captured.err
        row = dict(
            group="LAB", service="store", local_port=1234, remote_ip="db.test", remote_port=5432
        )
        if cmd == "status":
            row.update(pid=None, state="down")
        assert json.loads(captured.out) == [row]
