"""Tests for the Tunnel class — state management (no real SSH required)."""

import subprocess
import sys
import pytest

from tnlx.tunnel import Tunnel, _windows_key_permission_hint


def _make_tunnel(**kwargs) -> Tunnel:
    defaults = dict(
        group="DEV",
        service="test",
        local_port="9999",
        remote_ip="192.0.2.4",
        remote_port="9999",
        ssh_host="bastion.example.com",
    )
    defaults.update(kwargs)
    return Tunnel(**defaults)


# ---------------------------------------------------------------------------
# _windows_key_permission_hint
# ---------------------------------------------------------------------------

class TestWindowsKeyPermissionHint:
    def test_non_windows_returns_empty(self, monkeypatch):
        monkeypatch.setattr("os.name", "posix")
        result = _windows_key_permission_hint("bad permissions", None)
        assert result == ""

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-only hint")
    def test_windows_bad_permissions_with_path(self, tmp_path):
        key = tmp_path / "id_rsa"
        key.write_text("fake key")
        result = _windows_key_permission_hint("bad permissions for key", key)
        assert "icacls" in result
        assert str(key.name) in result

    @pytest.mark.skipif(sys.platform != "win32", reason="Windows-only hint")
    def test_windows_no_trigger_returns_empty(self):
        result = _windows_key_permission_hint("some other error", None)
        assert result == ""


# ---------------------------------------------------------------------------
# Tunnel state management (no real SSH)
# ---------------------------------------------------------------------------

class TestTunnelStateNoSSH:
    def test_initial_state_not_running(self):
        t = _make_tunnel()
        assert not t.is_running
        assert t.process is None

    def test_stop_when_not_started_is_safe(self):
        t = _make_tunnel()
        t.stop()  # must not raise
        assert t.process is None

    def test_user_requested_stop_set_by_stop(self):
        t = _make_tunnel()
        t.stop()
        assert t._user_requested_stop is True

    def test_sync_state_returns_false_when_no_process(self):
        t = _make_tunnel()
        assert t.sync_state() is False

    def test_repr_contains_group_and_service(self):
        t = _make_tunnel(group="TST", service="mongo")
        assert "TST" in repr(t)
        assert "mongo" in repr(t)

    def test_start_fails_when_ssh_not_found(self, monkeypatch):
        """If 'ssh' binary doesn't exist, start() must return (False, <message>)."""
        import tnlx.tunnel as mod

        original_popen = subprocess.Popen

        def fake_popen(cmd, **kwargs):
            raise FileNotFoundError("ssh: not found")

        monkeypatch.setattr(subprocess, "Popen", fake_popen)
        t = _make_tunnel()
        ok, msg = t.start()
        assert ok is False
        assert msg  # error message must not be empty

    def test_start_sets_user_stop_false(self, monkeypatch):
        """start() resets _user_requested_stop before launching."""
        import tnlx.tunnel as mod

        def fake_popen(cmd, **kwargs):
            raise FileNotFoundError("ssh: not found")

        monkeypatch.setattr(subprocess, "Popen", fake_popen)
        t = _make_tunnel()
        t._user_requested_stop = True
        t.start()
        assert t._user_requested_stop is False


# ---------------------------------------------------------------------------
# _build_ssh_cmd — the flags that keep `up` honest
# ---------------------------------------------------------------------------
class TestBuildSshCmd:
    def test_includes_exit_on_forward_failure(self):
        """Without this, ssh stays alive with a dead forward when the local
        bind fails (port already taken)."""
        cmd, _ = _make_tunnel()._build_ssh_cmd()
        assert "ExitOnForwardFailure=yes" in cmd

    def test_includes_connect_timeout(self):
        cmd, _ = _make_tunnel()._build_ssh_cmd()
        assert any(str(tok).startswith("ConnectTimeout=") for tok in cmd)

    def test_forward_and_host_present(self):
        cmd, _ = _make_tunnel(
            local_port="17017", remote_ip="192.0.2.4", remote_port="27017",
            ssh_host="bastion")._build_ssh_cmd()
        assert "-L" in cmd
        assert "127.0.0.1:17017:192.0.2.4:27017" in cmd
        assert "bastion" in cmd

    def test_host_preceded_by_double_dash(self):
        """`--` must sit right before the host so a host that starts with '-'
        cannot be parsed as an ssh option."""
        cmd, _ = _make_tunnel(ssh_host="bastion")._build_ssh_cmd()
        assert cmd[-2:] == ["--", "bastion"]


def test_agent_is_opt_in_and_never_forwarded(monkeypatch, tmp_path):
    monkeypatch.setenv("SSH_AUTH_SOCK", "test-socket")
    plain = _make_tunnel()
    assert "IdentityAgent=none" in plain._build_ssh_cmd()[0]
    assert "SSH_AUTH_SOCK" not in plain._clean_env()
    enabled = _make_tunnel(ssh_agent=True)
    cmd = enabled._build_ssh_cmd()[0]
    assert "IdentityAgent=none" not in cmd and "IdentitiesOnly=yes" not in cmd
    assert "ForwardAgent=no" in cmd and "BatchMode=yes" in cmd
    assert enabled._clean_env()["SSH_AUTH_SOCK"] == "test-socket"
    key = tmp_path / "key"
    key.touch()
    cmd = _make_tunnel(ssh_agent=True, ssh_identity_file=str(key))._build_ssh_cmd()[0]
    assert "IdentitiesOnly=yes" in cmd and str(key) in cmd
