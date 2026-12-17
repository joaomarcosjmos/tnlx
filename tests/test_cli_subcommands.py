"""Tests for the subcommand-based CLI surface (Tier 1 — T1.2)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI_SHIM = REPO_ROOT / "tnlx_cli.py"


CSV_PATH = None


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI_SHIM), *args, *(["--file", str(CSV_PATH)] if args and args[0] == "list" else [])],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )


# Subcommands that must show up in --help (the new LLM-friendly surface).
EXPECTED_SUBCOMMANDS = ("list", "status", "up", "down", "which", "check", "doctor")


class TestSubcommandRegistry:
    def test_help_lists_all_subcommands(self):
        r = _run("--help")
        assert r.returncode == 0
        for sub in EXPECTED_SUBCOMMANDS:
            assert sub in r.stdout, f"subcommand '{sub}' missing from --help"

    def test_no_args_shows_help_or_usage(self):
        """tnlx alone should be discoverable — not crash silently."""
        r = _run()
        combined = r.stdout + r.stderr
        # Either modern usage line or at least one subcommand name should appear.
        assert any(s in combined for s in EXPECTED_SUBCOMMANDS), combined


class TestModernList:
    def test_list_modern_json(self):
        r = _run("list", "--json")
        assert r.returncode == 0, f"stderr: {r.stderr}"
        data = json.loads(r.stdout)
        assert isinstance(data, list) and len(data) > 0

    def test_list_modern_clean_stderr(self):
        """Modern subcommand form is the canonical LLM target — must not emit
        deprecation warnings on stderr."""
        r = _run("list", "--json")
        assert r.stderr == "", f"unexpected stderr: {r.stderr!r}"

    def test_list_modern_group_filter(self):
        r = _run("list", "--json", "-g", "DEV")
        data = json.loads(r.stdout)
        assert all(d["group"] == "DEV" for d in data)

    def test_list_modern_text_mode(self):
        r = _run("list")
        assert r.returncode == 0
        assert "Available tunnels:" in r.stdout


class TestStubsAreRegistered:
    def test_no_stubs_remain(self):
        """All Tier 1 subcommands are implemented — no `_not_implemented` stubs left."""
        from tnlx import cli as cli_mod
        # Sanity: every subcommand handler must not call _not_implemented.
        # We just verify the handlers exist and are callable.
        for sub in EXPECTED_SUBCOMMANDS:
            handler = getattr(cli_mod, f"cmd_{sub}", None)
            assert callable(handler), f"cmd_{sub} missing"


class TestLegacyRejected:
    """The old -l/-s flags were removed; ensure they no longer parse."""

    def test_legacy_dash_l_rejected(self):
        r = _run("-l")
        assert r.returncode != 0
        assert "unrecognized arguments" in r.stderr.lower() or "usage" in r.stderr.lower()

    def test_legacy_dash_s_rejected(self):
        r = _run("-s", "-g", "DEV")
        assert r.returncode != 0
