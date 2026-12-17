"""Tests for `tnlx doctor` diagnostic checks (Tier 1 — T1.8)."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import pytest

from tnlx import cli, doctor, state

REPO_ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = None  # Set by the isolated test profile.


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------
class TestCheckSshBinary:
    def test_ok_when_ssh_on_path(self, monkeypatch):
        monkeypatch.setattr(doctor.shutil, "which", lambda _: "/usr/bin/ssh")
        f = doctor.check_ssh_binary()
        assert f["severity"] == "ok"
        assert f["category"] == "ssh"

    def test_error_when_ssh_missing(self, monkeypatch):
        monkeypatch.setattr(doctor.shutil, "which", lambda _: None)
        f = doctor.check_ssh_binary()
        assert f["severity"] == "error"
        assert "fix" in f


class TestCheckCsv:
    def test_ok_with_test_csv(self):
        f = doctor.check_csv(str(CSV_PATH), "fake.host")
        assert f["severity"] == "ok"
        assert "tunnel" in f["message"].lower()

    def test_error_on_missing_csv(self, tmp_path):
        f = doctor.check_csv(str(tmp_path / "missing.csv"), "fake.host")
        assert f["severity"] == "error"


class TestCheckSshHost:
    def test_warn_when_host_empty(self):
        f = doctor.check_ssh_host("")
        assert f["severity"] == "warn"

    def test_ok_when_subprocess_returns_zero(self, monkeypatch):
        monkeypatch.setattr(
            doctor.subprocess, "run",
            lambda *a, **kw: subprocess.CompletedProcess(
                args=a, returncode=0, stdout="", stderr=""
            ),
        )
        f = doctor.check_ssh_host("bastion.example.com")
        assert f["severity"] == "ok"

    def test_error_when_subprocess_nonzero(self, monkeypatch):
        monkeypatch.setattr(
            doctor.subprocess, "run",
            lambda *a, **kw: subprocess.CompletedProcess(
                args=a, returncode=255, stdout="", stderr="connection refused",
            ),
        )
        f = doctor.check_ssh_host("bastion.example.com")
        assert f["severity"] == "error"
        assert "fix" in f

    def test_error_on_timeout(self, monkeypatch):
        def boom(*a, **kw):
            raise subprocess.TimeoutExpired(cmd="ssh", timeout=8)
        monkeypatch.setattr(doctor.subprocess, "run", boom)
        f = doctor.check_ssh_host("bastion.example.com")
        assert f["severity"] == "error"


class TestRunChecks:
    def test_returns_list_of_findings(self, monkeypatch):
        monkeypatch.setattr(doctor.shutil, "which", lambda _: "/usr/bin/ssh")
        monkeypatch.setattr(
            doctor.subprocess, "run",
            lambda *a, **kw: subprocess.CompletedProcess(
                args=a, returncode=0, stdout="", stderr=""
            ),
        )
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        findings = doctor.run_checks(str(CSV_PATH))
        assert isinstance(findings, list)
        assert len(findings) >= 3
        for f in findings:
            assert {"severity", "category", "message"}.issubset(f.keys())
            assert f["severity"] in ("ok", "warn", "error")


# ---------------------------------------------------------------------------
# cmd_doctor integration
# ---------------------------------------------------------------------------
def _args_doctor(**overrides):
    base = dict(file=str(CSV_PATH), json_output=True)
    base.update(overrides)
    return argparse.Namespace(**base)


class TestCmdDoctor:
    def test_doctor_json_emits_findings(self, capsys, monkeypatch):
        monkeypatch.setattr(doctor.shutil, "which", lambda _: "/usr/bin/ssh")
        monkeypatch.setattr(
            doctor.subprocess, "run",
            lambda *a, **kw: subprocess.CompletedProcess(
                args=a, returncode=0, stdout="", stderr=""
            ),
        )
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        cli.cmd_doctor(_args_doctor())
        payload = json.loads(capsys.readouterr().out)
        assert isinstance(payload, list)
        assert all("severity" in f for f in payload)

    def test_doctor_exits_one_when_error_present(self, capsys, monkeypatch):
        # Force an error: ssh binary missing.
        monkeypatch.setattr(doctor.shutil, "which", lambda _: None)
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        with pytest.raises(SystemExit) as exc:
            cli.cmd_doctor(_args_doctor())
        assert exc.value.code == 1

    def test_doctor_exits_zero_when_only_warn_or_ok(self, capsys, monkeypatch):
        monkeypatch.setattr(doctor.shutil, "which", lambda _: "/usr/bin/ssh")
        monkeypatch.setattr(
            doctor.subprocess, "run",
            lambda *a, **kw: subprocess.CompletedProcess(
                args=a, returncode=0, stdout="", stderr=""
            ),
        )
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        cli.cmd_doctor(_args_doctor())  # no SystemExit
        # If we reach here, exit was implicit 0 — good.
