"""Enterprise controls use synthetic data and temporary trust roots."""

import json
from unittest.mock import Mock

import pytest

from tnlx.application import catalog_management, profiles, updates
from tnlx.application.catalog import read_catalog
from tnlx.domain.errors import RequestError
from tnlx.infrastructure import audit, enterprise, profile_store, vault


@pytest.fixture
def machine(tmp_path, monkeypatch):
    file = tmp_path / "policy.json"
    monkeypatch.setattr(enterprise, "policy_path", lambda: file)
    monkeypatch.setattr(enterprise, "_trusted", lambda path: True, raising=False)
    return file


def test_machine_policy_can_only_reduce_effective_access(machine, monkeypatch):
    pytest.importorskip("mcp")
    from tnlx import mcp_server
    from tnlx.interfaces import mcp_policy, mcp_updates

    monkeypatch.setattr(mcp_updates, "portable", lambda: True)
    monkeypatch.setenv("TNLX_MCP_APP_UPDATES", "1")
    path = profile_store.CONFIG_PATH
    path.write_text('{"mcp_access":{"LAB":"manage","PROD":"manage","QA":"read"}}')
    machine.write_text('{"mcp_max":{"*":"operate","prod":"off","QA":"manage"},"mcp_updates":false}')
    tools = mcp_server.registered_tools()
    assert "tunnel_up" in tools and "config_apply" not in tools and "app_update" not in tools
    assert not mcp_policy.permitted("QA", "operate", mcp_policy.access())
    assert tools["tunnel_up"]("PROD/db")["result"]["error"] == "group_blocked"
    machine.write_text('{"mcp_max":{"*":"off"}}')
    assert not mcp_server.registered_tools()
    assert tools["setup_status"]()["result"]["error"] == "group_blocked"
    machine.write_text('{"mcp_max":{"*":"manage"}}')
    path.write_text("{}")
    assert mcp_policy.capabilities() == "diagnostic"


def test_legacy_allowlist_cannot_bypass_ceiling(machine, monkeypatch):
    pytest.importorskip("mcp")
    from tnlx.interfaces import mcp_policy

    monkeypatch.setenv("TNLX_MCP_MODE", "interactive")
    monkeypatch.setenv("TNLX_MCP_ALLOWED_GROUPS", "LAB,PROD")
    machine.write_text('{"mcp_max":{"*":"read","PROD":"off"}}')
    assert mcp_policy.capabilities() == "read"
    assert not mcp_policy.permitted("PROD", "diagnostic", mcp_policy.access())
    assert not mcp_policy.permitted("LAB", "operate", mcp_policy.access())


@pytest.mark.parametrize(
    "data",
    [
        "{",
        '{"mcp_max":{"*":"admin"}}',
        '{"unknown":1}',
        '{"mcp_updates":1}',
        '{"release_keys":[]}',
        '{"mcp_max":{"lab":"off","LAB":"manage"}}',
    ],
)
def test_invalid_machine_policy_blocks_mcp_and_updates(machine, data):
    pytest.importorskip("mcp")
    from tnlx import mcp_server

    machine.write_text(data)
    assert not mcp_server.registered_tools()
    assert not enterprise.release_keys(updates.PUBLIC)


def test_rotated_keys_use_only_machine_trust(machine):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    keys = [Ed25519PrivateKey.generate() for _ in range(2)]
    public = [k.public_key().public_bytes_raw().hex() for k in keys]
    message = b"tnlx-v1 9.0.0 " + b"a" * 64
    records = [message + b" " + k.sign(message).hex().encode() for k in keys]
    machine.write_text(json.dumps({"release_keys": public}))
    assert all(updates.verify(record)[0] == "9.0.0" for record in records)
    machine.write_text(json.dumps({"release_keys": public[1:]}))
    with pytest.raises(updates.ERRORS):
        updates.verify(records[0])
    assert updates.verify(records[1])[0] == "9.0.0"


@pytest.fixture
def secrets(monkeypatch):
    store = {}
    monkeypatch.setattr(vault, "_put", store.__setitem__)
    monkeypatch.setattr(vault, "_get", store.__getitem__)
    return store


def test_opt_in_vault_only_writes_after_review_and_preserves_profile(tmp_path, secrets):
    path = tmp_path / "app_config.json"
    source = "https://example.test/secret?token=sample"
    cfg = {
        "shared_csv_url": source,
        "webhook_url": "https://example.test/hook",
        "ssh_identity_file": "key.test",
        "custom": [42],
    }
    path.write_text(json.dumps(cfg))
    (tmp_path / "tuneis.csv").write_text("LAB;test;2123;example.test;80\n")
    cat = read_catalog(tmp_path, None)
    draft = catalog_management.prepare(cat, {"kind": "settings", "payload": {"protect_urls": True}})
    assert not secrets and json.loads(path.read_text()) == cfg
    draft.commit(cat, draft.token)
    assert len(secrets) == 2
    for p in (path, path.with_suffix(".json.bak")):
        assert "https://" not in p.read_text()
    raw = json.loads(path.read_text())
    assert raw["custom"] == [42] and raw["ssh_identity_file"] == "key.test"
    assert vault.resolve(raw, "shared_csv_url") == source
    assert profiles.settings(read_catalog(tmp_path, None))["protect_urls"]
    secrets.clear()
    with pytest.raises(RequestError, match="vault"):
        vault.resolve(raw, "webhook_url")


def test_vault_failure_keeps_original_profile(tmp_path, monkeypatch):
    path = tmp_path / "app_config.json"
    original = b'{"shared_csv_url":"https://example.test/source"}'
    path.write_bytes(original)
    monkeypatch.setattr(vault, "_put", Mock(side_effect=OSError("sensitive")))
    with pytest.raises(RequestError, match="vault"):
        vault.migrate(path)
    assert path.read_bytes() == original and not path.with_suffix(".json.bak").exists()


def test_audit_has_no_raw_targets_or_parameters(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "directory", lambda: tmp_path)
    audit.record("tunnel.start", "ok")
    audit.record("mcp.app_update", "denied")
    audit.record("sensitive.test", "private path")
    data = (tmp_path / "events.jsonl").read_text()
    assert "sensitive" not in data and "private" not in data
    assert [json.loads(row)["event"] for row in data.splitlines()] == [
        "tunnel.start",
        "mcp.app_update",
    ]
    monkeypatch.setattr(audit, "directory", lambda: tmp_path / "events.jsonl")
    audit.record("tunnel.stop", "failed")


def test_administrator_limits_apply_to_equivalent_names(machine, tmp_path):
    machine.write_text('{"mcp_max":{"STG":"read","PRE":"operate","PROD":"off","PRD":"manage"}}')
    limits = enterprise.policy()["mcp_max"]
    assert [limits[g] for g in ("TST", "PP", "PRD", "PROD")] == ["read", "operate", "off", "off"]
    (tmp_path / "tuneis.csv").write_text("PRD;test;2123;example.test;80\n")
    assert profiles.settings(read_catalog(tmp_path, None))["mcp_limits"] == {"PRD": "off"}


def test_cli_migration_and_redacted_wizard_failure(secrets, monkeypatch, capsys):
    from tnlx import cli, wizard

    path = profile_store.CONFIG_PATH
    path.write_text('{"webhook_url":"https://example.test/secret","other":42}')
    assert cli.main(["protect", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"protected": True}
    assert cli._saved_url(None, "webhook_url") == "https://example.test/secret"
    assert json.loads(path.read_text())["other"] == 42
    monkeypatch.setattr(wizard, "run", Mock(side_effect=RequestError("secret")))
    with pytest.raises(SystemExit) as exc:
        cli.main(["wizard", "--json"])
    assert exc.value.code == cli.EXIT_CONFIG and "secret" not in capsys.readouterr().out


def test_download_audits_only_after_verified_pair(machine, tmp_path, monkeypatch):
    from hashlib import sha256
    from io import BytesIO
    from zipfile import ZipFile

    buf = BytesIO()
    with ZipFile(buf, "w") as archive:
        archive.writestr("__main__.py", "")
        archive.writestr("ui/index.html", "")
    body = buf.getvalue()
    monkeypatch.setattr(updates, "stable_archive", lambda *args: body)
    log = Mock()
    monkeypatch.setattr(audit, "record", log)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.generate()
    machine.write_text(json.dumps({"release_keys": [key.public_key().public_bytes_raw().hex()]}))
    digest = sha256(body).hexdigest()
    message = f"tnlx-v1 9.0.0 {digest}".encode()
    record = message + b" " + key.sign(message).hex().encode()
    updates._download_release(tmp_path, None, record, "9.0.0", digest)
    assert updates.select(tmp_path, None)
    machine.write_text('{"release_keys":["' + "a" * 64 + '"]}')
    assert updates.select(tmp_path, None) is None
    with pytest.raises(updates.ERRORS):
        updates._download_release(tmp_path, None, record, "9.0.0", digest)
    log.assert_called_once_with("update.staged", "ok")


def test_native_signing_requires_explicit_identity(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "desktop"))
    import build_signed

    for target in ("win32", "darwin", "linux"):
        with pytest.raises(ValueError):
            build_signed.settings(target, {})
    with pytest.raises(ValueError):
        build_signed.settings("win32", {"TNLX_CERT_THUMBPRINT": "invalid"})
    with pytest.raises(ValueError):
        build_signed.settings("darwin", {"APPLE_SIGNING_IDENTITY": "-"})


def test_native_signing_verifies_outputs(monkeypatch, tmp_path):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "desktop"))
    import build_signed

    calls = []
    monkeypatch.setattr(build_signed, "run", lambda *a: calls.append(a))
    build_signed.verify_windows(tmp_path / "test.exe", "A" * 40)
    assert any("verify" in c and "/pa" in c for c in calls)
    build_signed.notarize(tmp_path / "test.dmg", "release")
    assert any("submit" in c and "--wait" in c for c in calls)
    assert calls[-1][:3] == ("xcrun", "stapler", "validate")


def test_untrusted_or_unreadable_policy_denies_operations(machine, monkeypatch):
    machine.write_text("{}")
    monkeypatch.setattr(enterprise, "_trusted", lambda path: False, raising=False)
    assert enterprise.policy() == enterprise.DENY
    monkeypatch.setattr(enterprise, "policy_path", Mock(side_effect=PermissionError()))
    assert enterprise.policy() == enterprise.DENY


def test_audit_rotation_keeps_one_previous_file(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "directory", lambda: tmp_path)
    monkeypatch.setattr(audit, "LIMIT", 1)
    for result in ("ok", "skipped", "failed"):
        audit.record("tunnel.stop", result)
    assert len(list(tmp_path.iterdir())) == 2
    assert json.loads((tmp_path / "events.1.jsonl").read_text())["outcome"] == "skipped"
    assert json.loads((tmp_path / "events.jsonl").read_text())["outcome"] == "failed"


def test_vault_keeps_backup_readable_when_profile_commit_fails(tmp_path, monkeypatch, secrets):
    path = tmp_path / "config.json"
    original = b'{"shared_csv_url":"https://example.test/first"}'
    path.write_bytes(original)
    write = vault.atomic

    def fail_on_commit(dest, data):
        if dest == path:
            raise OSError("full")
        write(dest, data)

    monkeypatch.setattr(vault, "atomic", fail_on_commit)
    with pytest.raises(RequestError):
        vault.migrate(path)
    assert path.read_bytes() == original
    assert (
        vault.resolve(json.loads(path.with_suffix(".json.bak").read_bytes()), "shared_csv_url")
        == "https://example.test/first"
    )


def test_host_vault_round_trip():
    import os
    import secrets as random

    if os.getenv("TNLX_TEST_NATIVE_VAULT") != "1":
        pytest.skip("Requires a disposable system vault entry")
    name = "shared_csv_url/" + random.token_hex(16)
    value = "https://example.test/temporary"
    vault._put(name, value)
    try:
        assert vault._get(name) == value
    finally:
        vault._native(name, delete=True)
    with pytest.raises(OSError):
        vault._get(name)
