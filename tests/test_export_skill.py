"""Tests for `tnlx export-skill` (Tier 3 — T3.1).

Generates a Claude Code skill file from the current tunnel config so the LLM
always has accurate port mappings without us hand-syncing two sources.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pytest

from tnlx import cli

REPO_ROOT = Path(__file__).resolve().parents[1]


def _ns(**kwargs):
    return argparse.Namespace(**kwargs)


def _write_csv(path: Path, rows: list[str]):
    path.write_text(
        "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
        + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


class TestCmdExportSkill:
    def _args(self, **overrides):
        base = dict(file=None, json_output=True, output=None)
        base.update(overrides)
        return _ns(**base)

    def test_writes_file_at_explicit_path(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, [
            "DEV;mongo;17017;192.0.2.2;27017",
            "DEV;pg;15432;192.0.2.3;5432",
            "TST;mongo;27017;192.0.2.7;27017",
        ])
        out = tmp_path / "out" / "SKILL.md"

        cli.cmd_export_skill(
            self._args(file=str(shared), output=str(out))
        )
        payload = json.loads(capsys.readouterr().out)
        assert payload["action"] == "exported"
        assert payload["tunnels"] == 3
        assert payload["path"] == str(out)

        text = out.read_text(encoding="utf-8")
        # YAML frontmatter present
        assert text.startswith("---\n")
        assert "name:" in text.split("---", 2)[1]
        assert "description:" in text.split("---", 2)[1]
        # All groups and services rendered
        for needle in ("DEV", "TST", "mongo", "pg", "17017", "15432", "27017"):
            assert needle in text, f"missing {needle!r} in skill output"

    def test_default_output_path_is_under_claude_skills(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        # Run with output=None and explicit cwd via monkeypatch on Path.cwd.
        original_cwd = Path.cwd()
        import os
        os.chdir(tmp_path)
        try:
            cli.cmd_export_skill(self._args(file=str(shared)))
            payload = json.loads(capsys.readouterr().out)
            expected = (
                tmp_path / ".claude" / "skills" / "ssh-tunnels" / "SKILL.md"
            )
            assert Path(payload["path"]).resolve() == expected.resolve()
            assert expected.exists()
        finally:
            os.chdir(original_cwd)

    def test_idempotent_same_input_same_output(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        out = tmp_path / "SKILL.md"

        cli.cmd_export_skill(self._args(file=str(shared), output=str(out)))
        first = out.read_text(encoding="utf-8")
        capsys.readouterr()  # drain
        cli.cmd_export_skill(self._args(file=str(shared), output=str(out)))
        second = out.read_text(encoding="utf-8")
        assert first == second

    def test_skill_mentions_tnlx_commands(self, tmp_path, capsys):
        shared = tmp_path / "tuneis.csv"
        _write_csv(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        out = tmp_path / "SKILL.md"

        cli.cmd_export_skill(self._args(file=str(shared), output=str(out)))
        text = out.read_text(encoding="utf-8")
        # The generated skill must teach the LLM the relevant tnlx commands.
        for cmd in ("tnlx status", "tnlx up", "tnlx which", "tnlx doctor"):
            assert cmd in text

    def test_overlay_is_reflected(self, tmp_path, capsys):
        """Skill output uses the merged shared+local view, so overrides are honoured."""
        shared = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        _write_csv(shared, ["DEV;jenkins;18080;192.0.2.8;8080"])
        _write_csv(local, ["DEV;jenkins;28080;192.0.2.8;8080"])
        out = tmp_path / "SKILL.md"

        cli.cmd_export_skill(self._args(file=str(shared), output=str(out)))
        text = out.read_text(encoding="utf-8")
        assert "28080" in text       # the user's overlay port
        assert "18080" not in text   # the shared default was replaced
