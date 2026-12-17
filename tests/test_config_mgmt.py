"""Tests for the config-management subcommands (Tier 2 — T2.2/T2.3/T2.4).

- `tnlx pull <URL>`: sync the shared CSV from a remote URL (with backup).
- `tnlx add <GROUP/SERVICE> ...`: add a tunnel row to the local overlay.
- `tnlx remove <GROUP/SERVICE>`: remove a row from local (or shared).
"""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from tnlx import cli


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _ns(**kwargs):
    return argparse.Namespace(**kwargs)


def _write_csv(path: Path, rows: list[str]):
    path.write_text(
        "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
        + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# T2.2 — tnlx pull
# ---------------------------------------------------------------------------
class TestCmdPull:
    def _args(self, **overrides):
        base = dict(
            file=None,  # filled in by tests
            json_output=True,
            url=None,
        )
        base.update(overrides)
        return _ns(**base)

    def test_writes_csv_from_url_and_backs_up_previous(
        self, tmp_path, capsys, monkeypatch
    ):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        original = shared.read_bytes()

        new_body = (
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            "DEV;mongo;17017;192.0.2.2;27017\n"
            "DEV;kibana;5601;192.0.2.1;5601\n"
        ).encode("utf-8")

        def fake_urlopen(url, timeout=None):
            assert url == "https://example.com/tunnels.csv"
            return io.BytesIO(new_body)

        monkeypatch.setattr(cli, "_urlopen", fake_urlopen)

        cli.cmd_pull(self._args(file=str(shared), url="https://example.com/tunnels.csv"))
        payload = json.loads(capsys.readouterr().out)

        assert payload["action"] == "pulled"
        assert payload["rows"] == 2
        assert payload["from"] == "https://example.com/tunnels.csv"
        assert shared.read_bytes() == new_body
        # Backup exists with the previous contents.
        backup = Path(payload["backup"])
        assert backup.exists()
        assert backup.read_bytes() == original

    def test_rejects_invalid_csv_without_overwriting(
        self, tmp_path, capsys, monkeypatch
    ):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        original = shared.read_bytes()

        def fake_urlopen(url, timeout=None):
            return io.BytesIO(b"this is not csv with the expected fields\n")

        monkeypatch.setattr(cli, "_urlopen", fake_urlopen)

        with pytest.raises(SystemExit) as exc:
            cli.cmd_pull(self._args(file=str(shared), url="https://x/y.csv"))
        assert exc.value.code == cli.EXIT_CONFIG
        # Shared CSV was not touched.
        assert shared.read_bytes() == original

    def test_network_error_does_not_overwrite(
        self, tmp_path, capsys, monkeypatch
    ):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        original = shared.read_bytes()

        def boom(url, timeout=None):
            raise URLError("connection refused")

        monkeypatch.setattr(cli, "_urlopen", boom)

        with pytest.raises(SystemExit) as exc:
            cli.cmd_pull(self._args(file=str(shared), url="https://x/y.csv"))
        assert exc.value.code == cli.EXIT_SSH_FAIL  # network-ish failure
        assert shared.read_bytes() == original


# ---------------------------------------------------------------------------
# T2.3 — tnlx add
# ---------------------------------------------------------------------------
class TestCmdAdd:
    def _args(self, **overrides):
        base = dict(
            file=None,
            json_output=True,
            target=None,
            local_port=None,
            remote=None,
            shared=False,
        )
        base.update(overrides)
        return _ns(**base)

    def test_creates_local_overlay_if_missing(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])

        cli.cmd_add(
            self._args(
                file=str(shared),
                target="DEV/kibana",
                local_port=5601,
                remote="192.0.2.1:5601",
            )
        )
        payload = json.loads(capsys.readouterr().out)
        assert payload["action"] == "added"
        assert payload["group"] == "DEV"
        assert payload["service"] == "kibana"
        # Local overlay file was created.
        local = tmp_path / "tuneis.local.csv"
        assert local.exists()
        assert "kibana" in local.read_text(encoding="utf-8")

    def test_rejects_duplicate_in_combined_view(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])

        with pytest.raises(SystemExit) as exc:
            cli.cmd_add(
                self._args(
                    file=str(shared),
                    target="DEV/mongo",
                    local_port=18888,
                    remote="192.0.2.2:27017",
                )
            )
        assert exc.value.code == cli.EXIT_CONFIG
        payload = json.loads(capsys.readouterr().out)
        assert payload["error"] == "duplicate"

    def test_rejects_invalid_port(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, [])

        with pytest.raises(SystemExit) as exc:
            cli.cmd_add(
                self._args(
                    file=str(shared),
                    target="DEV/kibana",
                    local_port=99999,
                    remote="192.0.2.1:5601",
                )
            )
        assert exc.value.code == cli.EXIT_CONFIG

    def test_rejects_invalid_remote_syntax(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, [])

        with pytest.raises(SystemExit) as exc:
            cli.cmd_add(
                self._args(
                    file=str(shared),
                    target="DEV/kibana",
                    local_port=5601,
                    remote="not-host-colon-port",
                )
            )
        assert exc.value.code == cli.EXIT_CONFIG

    def test_shared_flag_writes_to_shared_csv(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, [])

        cli.cmd_add(
            self._args(
                file=str(shared),
                target="DEV/kibana",
                local_port=5601,
                remote="192.0.2.1:5601",
                shared=True,
            )
        )
        # Shared file got the row; local overlay was not created.
        assert "kibana" in shared.read_text(encoding="utf-8")
        assert not (tmp_path / "tuneis.local.csv").exists()


# ---------------------------------------------------------------------------
# T2.4 — tnlx remove
# ---------------------------------------------------------------------------
class TestCmdRemove:
    def _args(self, **overrides):
        base = dict(
            file=None,
            json_output=True,
            target=None,
            shared=False,
        )
        base.update(overrides)
        return _ns(**base)

    def test_removes_from_local_overlay(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        _write_csv(local, ["DEV;kibana;5601;192.0.2.1;5601"])

        cli.cmd_remove(
            self._args(file=str(shared), target="DEV/kibana")
        )
        payload = json.loads(capsys.readouterr().out)
        assert payload["action"] == "removed"
        assert "kibana" not in local.read_text(encoding="utf-8")
        # Shared untouched.
        assert "mongo" in shared.read_text(encoding="utf-8")

    def test_noop_when_target_absent(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        _write_csv(local, [])

        cli.cmd_remove(
            self._args(file=str(shared), target="DEV/ghost")
        )
        payload = json.loads(capsys.readouterr().out)
        assert payload["action"] == "noop"
        assert payload["reason"] == "not_found"

    def test_shared_flag_removes_from_shared(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, [
            "DEV;mongo;17017;192.0.2.2;27017",
            "DEV;pg;15432;192.0.2.3;5432",
        ])

        cli.cmd_remove(
            self._args(file=str(shared), target="DEV/pg", shared=True)
        )
        text = shared.read_text(encoding="utf-8")
        assert "pg" not in text
        assert "mongo" in text
