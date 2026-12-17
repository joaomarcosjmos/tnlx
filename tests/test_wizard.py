"""Tests for `tnlx wizard` (Tier 4 — T4.1).

The wizard is a TTY-friendly Q&A for first-time setup: ssh host, identity,
optional shared-csv URL, and a loop to add tunnels. Tests drive it by
monkeypatching `builtins.input` with a queue of responses.
"""

from __future__ import annotations

import argparse
import builtins
import json
from pathlib import Path

import pytest

from tnlx import cli, wizard


def _ns(**kwargs):
    base = dict(file=None, json_output=True, dry_run=False)
    base.update(kwargs)
    return argparse.Namespace(**base)


@pytest.fixture
def respond(monkeypatch):
    """Feed a queue of responses to input() in order."""
    def _setup(answers: list[str]):
        queue = list(answers)

        def _input(prompt=""):
            if not queue:
                raise EOFError(f"wizard asked too many questions; prompt={prompt!r}")
            return queue.pop(0)

        monkeypatch.setattr(builtins, "input", _input)
        return queue
    return _setup


# ---------------------------------------------------------------------------
# Helpers in tnlx.wizard
# ---------------------------------------------------------------------------
class TestPrompt:
    def test_returns_default_on_empty(self, respond):
        respond([""])
        assert wizard._prompt("anything", default="fallback") == "fallback"

    def test_returns_typed_value(self, respond):
        respond(["typed"])
        assert wizard._prompt("anything", default="fallback") == "typed"

    def test_strips_whitespace(self, respond):
        respond(["  spaced  "])
        assert wizard._prompt("anything") == "spaced"


class TestPromptYesNo:
    def test_yes(self, respond):
        respond(["y"])
        assert wizard._prompt_yes_no("ok?") is True

    def test_no(self, respond):
        respond(["n"])
        assert wizard._prompt_yes_no("ok?") is False

    def test_default_when_blank(self, respond):
        respond([""])
        assert wizard._prompt_yes_no("ok?", default=True) is True
        respond([""])
        assert wizard._prompt_yes_no("ok?", default=False) is False

    def test_rejects_garbage_then_accepts(self, respond):
        respond(["maybe", "y"])
        assert wizard._prompt_yes_no("ok?") is True


# ---------------------------------------------------------------------------
# cmd_wizard (integration)
# ---------------------------------------------------------------------------
class TestCmdWizard:
    def test_minimal_no_tunnels_writes_config(self, tmp_path, capsys, respond, monkeypatch):
        cfg_path = tmp_path / "app_config.json"
        csv_path = tmp_path / "tuneis.csv"

        # ssh_host, identity_file (blank), shared_csv_url (blank),
        # "add tunnels?" -> n
        respond(["mybastion", "", "", "n"])

        monkeypatch.setattr(wizard, "_app_config_path", lambda: cfg_path)
        cli.cmd_wizard(_ns(file=str(csv_path)))

        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert cfg["ssh_host"] == "mybastion"
        # ssh_identity_file is left empty (user accepted default)
        assert cfg.get("ssh_identity_file", "") == ""

        payload = json.loads(capsys.readouterr().out)
        assert payload["action"] == "wizard_complete"
        assert payload["ssh_host"] == "mybastion"
        assert payload["tunnels_added"] == 0

    def test_adds_tunnels_through_loop(self, tmp_path, capsys, respond, monkeypatch):
        cfg_path = tmp_path / "app_config.json"
        csv_path = tmp_path / "tuneis.csv"
        # seed an empty CSV so the wizard appends rather than rejecting
        csv_path.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n",
            encoding="utf-8",
        )

        # ssh_host, identity, shared_url, add? -> y,
        # then 2 tunnels: (group, service, local, remote), then add another? -> n
        respond([
            "mybastion", "", "",     # config phase
            "y",                      # want to add tunnels?
            "DEV", "kibana", "5601", "192.0.2.1:5601",  # tunnel 1
            "y",                      # another?
            "DEV", "redis", "6379", "192.0.2.11:6379",   # tunnel 2
            "n",                      # done
        ])

        monkeypatch.setattr(wizard, "_app_config_path", lambda: cfg_path)
        cli.cmd_wizard(_ns(file=str(csv_path)))

        payload = json.loads(capsys.readouterr().out)
        assert payload["tunnels_added"] == 2

        content = csv_path.read_text(encoding="utf-8")
        assert "kibana" in content
        assert "redis" in content
        assert "5601" in content

    def test_rejects_invalid_port_then_re_asks(self, tmp_path, capsys, respond, monkeypatch):
        cfg_path = tmp_path / "app_config.json"
        csv_path = tmp_path / "tuneis.csv"
        csv_path.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n",
            encoding="utf-8",
        )

        respond([
            "mybastion", "", "",
            "y",
            "DEV", "kibana",
            "99999",           # invalid port -> wizard must re-ask
            "5601",            # valid retry
            "192.0.2.1:5601",
            "n",
        ])

        monkeypatch.setattr(wizard, "_app_config_path", lambda: cfg_path)
        cli.cmd_wizard(_ns(file=str(csv_path)))

        payload = json.loads(capsys.readouterr().out)
        assert payload["tunnels_added"] == 1
        assert "5601" in csv_path.read_text(encoding="utf-8")

    def test_dry_run_writes_nothing(self, tmp_path, capsys, respond, monkeypatch):
        cfg_path = tmp_path / "app_config.json"
        csv_path = tmp_path / "tuneis.csv"
        csv_path.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n",
            encoding="utf-8",
        )

        respond([
            "mybastion", "", "",
            "y",
            "DEV", "kibana", "5601", "192.0.2.1:5601",
            "n",
        ])
        monkeypatch.setattr(wizard, "_app_config_path", lambda: cfg_path)
        cli.cmd_wizard(_ns(file=str(csv_path), dry_run=True))

        # Neither file should have been written.
        assert not cfg_path.exists()
        original_csv = csv_path.read_text(encoding="utf-8")
        # CSV still only has the comment header.
        assert original_csv.count("\n") == 1
        payload = json.loads(capsys.readouterr().out)
        assert payload["dry_run"] is True
