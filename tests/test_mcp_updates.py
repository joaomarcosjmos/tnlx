"""Signed application updates over stdio with disposable profiles and release keys."""

import hashlib
import io
import json
import zipfile
from unittest.mock import Mock

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

pytest.importorskip("mcp")

from tnlx import mcp_server
from tnlx.application import updates
from tnlx.infrastructure import local_approval, profile_store
from tnlx.interfaces import mcp_updates


@pytest.fixture
def feed(monkeypatch, tmp_path):
    for name in (
        "TNLX_MCP_ALLOWED_GROUPS",
        "TNLX_MCP_MODE",
        "TNLX_MCP_APP_UPDATES",
        "TNLX_MCP_BLOCK_GROUPS",
        "TNLX_UPDATES",
    ):
        monkeypatch.delenv(name, raising=False)
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(updates, "PUBLIC", key.public_key().public_bytes_raw().hex())
    monkeypatch.setattr(mcp_updates, "portable", lambda: True)
    cache = tmp_path / "cache"
    monkeypatch.setattr(updates, "cache_dir", lambda: cache)
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("__main__.py", "")
        z.writestr("ui/index.html", "test")
    data = archive.getvalue()

    def sign(version):
        message = f"tnlx-v1 {version} {hashlib.sha256(data).hexdigest()}".encode()
        return message + b" " + key.sign(message).hex().encode()

    def download(url, limit):
        assert url.startswith(updates.ROOT)
        return download.record if url.endswith(".sig") else download.payload

    download.record, download.payload = sign("99.1.0"), data
    fetch = Mock(side_effect=download)
    monkeypatch.setattr(updates, "download", fetch)
    approve = Mock(return_value=True)
    monkeypatch.setattr(local_approval, "confirm", approve)
    profile = profile_store.CONFIG_PATH
    profile.write_text(json.dumps({"mcp_access": {"LAB": "manage"}, "ssh_host": "example.test"}))
    return download, sign, fetch, approve, cache


def test_poll_and_piggyback_preserve_existing_response(feed):
    download, sign, fetch, approve, cache = feed
    monitor = mcp_updates.Monitor()
    tools = mcp_server.registered_tools(monitor)
    assert tools["app_version"]()["result"]["current_version"] == updates.VERSION
    assert not fetch.called
    stop = Mock()
    stop.is_set.return_value = False
    stop.wait.side_effect = [False, True]
    monitor.poll(stop)
    assert [c.args for c in stop.wait.call_args_list] == [(900,), (900,)]
    assert fetch.call_count == 2
    assert all(c.args[0].endswith("latest/download/tnlx.sig") for c in fetch.call_args_list)
    reply = tools["setup_status"]()
    assert reply["_exit_code"] == 0 and reply["result"]["tunnel_count"] == 0
    assert reply["app_update"]["available_version"] == "99.1.0"
    assert not approve.called and not list(cache.glob("*.pyz"))
    download.record = sign(updates.VERSION)
    assert tools["app_check_update"]()["result"]["status"] == "current"
    assert "app_update" not in tools["config_get"]()


def test_stages_once_without_touching_live_sessions_or_profile(feed, monkeypatch, tmp_path):
    _, _, fetch, approve, cache = feed
    profile = profile_store.CONFIG_PATH.parent
    (profile / "tuneis.csv").write_text("LAB;test;2123;example.test;80\n")
    (profile / "tuneis.local.csv").write_text("LAB;db;2124;example.test;443\n")
    sessions = tmp_path / "runtime"
    sessions.mkdir(exist_ok=True)
    (sessions / "2123.json").write_text('{"pid": 42}')

    def snapshot():
        return {p: p.read_bytes() for folder in (profile, sessions) for p in folder.iterdir()}

    before = snapshot()
    monkeypatch.setattr("subprocess.Popen", Mock(side_effect=AssertionError("unexpected process")))
    tools = mcp_server.registered_tools()
    install = tools["app_update"]
    assert install("99.1.0", False)["result"]["error"] == "confirmation_required"
    assert install("99.2.0", True)["result"]["error"] == "stale"
    assert not approve.called
    reply = install("99.1.0", True)["result"]
    assert reply["restart_required"] and reply["staged_version"] == "99.1.0"
    assert "99.1.0" in approve.call_args.args[0]
    assert updates.stage(cache, None) == "99.1.0"
    assert tools["setup_status"]()["app_update"]["restart_required"]
    assert install("99.1.0", True)["result"]["staged_version"] == "99.1.0"
    assert approve.call_count == 1
    assert sum(c.args[0].endswith(".pyz") for c in fetch.call_args_list) == 1
    assert before == snapshot()


@pytest.mark.parametrize(
    "reason", ["denied", "revoked", "during_download", "bad_signature", "bad_payload", "network"]
)
def test_failed_update_never_activates_or_discloses_details(feed, reason):
    download, _, fetch, approve, cache = feed
    tools = mcp_server.registered_tools()
    if reason == "denied":
        approve.return_value = False
    if reason == "revoked":

        def revoke(_):
            profile_store.CONFIG_PATH.write_text('{"mcp_access":{"LAB":"off"}}')
            return True

        approve.side_effect = revoke
    if reason == "during_download":

        def revoke_on_download(url, limit):
            if url.endswith(".pyz"):
                profile_store.CONFIG_PATH.write_text('{"mcp_access":{"LAB":"off"}}')
            return download(url, limit)

        fetch.side_effect = revoke_on_download
    if reason == "bad_signature":
        download.record = download.record.replace(b"99.1.0", b"99.2.0")
    if reason == "bad_payload":
        download.payload = b"invalid"
    if reason == "network":
        fetch.side_effect = OSError("private.example.test")
    result = tools["app_update"]("99.1.0", True)
    assert result["_exit_code"] != 0 and "private.example.test" not in str(result)
    assert updates.stage(cache, None) is None
    if reason not in ("bad_payload", "during_download"):
        assert not any(c.args[0].endswith(".pyz") for c in fetch.call_args_list)
    if reason in ("bad_signature", "network"):
        assert not approve.called
        assert tools["app_check_update"]()["_exit_code"] != 0


def test_permissions_and_offline_modes(feed, monkeypatch):
    _, _, fetch, approve, _ = feed
    profile_store.CONFIG_PATH.write_text('{"mcp_access":{"LAB":"diagnostic"}}')
    tools = mcp_server.registered_tools()
    assert "app_update" not in tools
    monkeypatch.setenv("TNLX_MCP_APP_UPDATES", "1")
    tools = mcp_server.registered_tools()
    assert "app_update" in tools and "tunnel_up" not in tools
    for value in ("offline", "original"):
        monkeypatch.setenv("TNLX_UPDATES", value)
        assert tools["app_check_update"]()["result"]["error"] == "updates_disabled"
        assert tools["app_update"]("99.1.0", True)["_exit_code"] != 0
    monkeypatch.delenv("TNLX_UPDATES")
    monkeypatch.setattr(mcp_updates, "portable", lambda: False)
    assert "app_update" not in mcp_server.registered_tools()
    profile_store.CONFIG_PATH.write_text('{"mcp_access":{"LAB":"off"}}')
    assert not mcp_server.registered_tools()
    assert tools["app_version"]()["result"]["error"] == "group_blocked"
    assert not fetch.called and not approve.called


def test_manage_can_be_restricted_and_downgrades_never_prompt(feed, monkeypatch):
    download, sign, fetch, approve, cache = feed
    tools = mcp_server.registered_tools()
    download.record = sign("1.0.0")
    assert tools["app_update"]("1.0.0", True)["result"]["error"] == "stale"
    monkeypatch.setenv("TNLX_MCP_APP_UPDATES", "0")
    assert "app_update" not in mcp_server.registered_tools()
    assert tools["app_update"]("99.1.0", True)["result"]["error"] == "restricted"
    assert not approve.called and fetch.call_count == 1
    assert not list(cache.glob("*.pyz"))
