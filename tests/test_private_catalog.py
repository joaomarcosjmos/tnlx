import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tnlx import sessions, state
from tnlx.desktop_catalog import RequestError, read_catalog
from tnlx.private_catalog import Subscription, signed


@pytest.fixture
def feed(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "port_busy", lambda port: False)
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    folder = tmp_path / "Cloud"
    folder.mkdir()
    (tmp_path / "tuneis.csv").write_bytes(b"LAB;old;12345;old.test;80\n")
    (tmp_path / "app_config.json").write_bytes(b'{"ssh_agent": true}')
    key = Ed25519PrivateKey.generate()

    def publish(version, signer=key):
        data = b"LAB;old;12345;old.test;80\nLAB;new;12346;new.test;80\nLAB;other;12345;other.test;80\n"
        (folder / "catalogo.tnlx").write_bytes(signed(data, version, signer))

    publish(1)
    return Subscription(tmp_path / "subscriptions"), read_catalog(tmp_path, None), folder, publish


def test_private_merge_and_reopen(feed):
    sub, cat, folder, publish = feed
    assert not sub.run(cat, "status")["connected"]
    choice = sub.pick(cat, folder)
    assert not sub.run(cat, "status")["connected"]
    view = sub.run(cat, "connect", choice["token"])
    assert len(view["changes"]) == len(view["conflicts"]) == view["existing"] == 1
    sub.run(cat, "apply", view["token"])
    assert cat.source.read_bytes() == b"LAB;old;12345;old.test;80\n"
    assert (cat.profile / "app_config.json").read_bytes() == b'{"ssh_agent": true}'
    cat = read_catalog(cat.profile, None)
    assert len(cat.rows) == 2
    sub = Subscription(cat.profile / "subscriptions")
    assert not sub.run(cat, "status").get("changes")
    publish(2)
    assert sub.run(cat, "status")["version"] == 2
    sub.run(cat, "disconnect")
    assert not sub.run(cat, "status")["connected"]
    assert len(read_catalog(cat.profile, None).rows) == 2


def test_private_reject_changed_signature_replay_and_offline(feed):
    sub, cat, folder, publish = feed
    view = sub.run(cat, "connect", sub.pick(cat, folder)["token"])
    publish(2)
    with pytest.raises(RequestError):
        sub.run(cat, "apply", view["token"])
    sub.run(cat, "status")
    publish(1)
    with pytest.raises(RequestError):
        sub.run(cat, "status")
    publish(3, Ed25519PrivateKey.generate())
    with pytest.raises(RequestError):
        sub.run(cat, "status")
    path = folder / "catalogo.tnlx"
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(RequestError):
        sub.pick(cat, folder)
    path.unlink()
    with pytest.raises(RequestError):
        sub.run(cat, "status")
    assert len(read_catalog(cat.profile, None).rows) == 1


def test_desktop_subscription_is_bound_to_profile_and_csv(feed, monkeypatch):
    from tnlx import desktop_local as local
    _, cat, folder, publish = feed
    monkeypatch.setattr(local, "_user_data_dir", lambda: cat.profile)
    monkeypatch.setattr(local, "choose", lambda kind: str(folder))
    with local.LocalApp(cat.profile, {}) as app:
        snap = app.invoke("snapshot", {})
        def request(action, **kw):
            return app.invoke("privateCatalog", dict(action=action, revision=snap["revision"], **kw))
        candidate = request("pick")
        view = request("connect", token=candidate["token"])
        publish(2)
        assert request("status")["version"] == 2
        with pytest.raises(RequestError):
            request("apply", token=view["token"])
        view = request("check")
        result = request("apply", token=view["token"])
        assert len(result["snapshot"]["rows"]) == 2
        with pytest.raises(RequestError):
            request("apply", token=view["token"])
        other = cat.profile / "other.csv"
        other.write_bytes(cat.source.read_bytes())
        snap = app.send("selectSource", path=str(other), kind="csv")
        assert not request("status")["connected"]


def test_sign_only_valid_tunnel_rows():
    key = Ed25519PrivateKey.generate()
    with pytest.raises(RequestError):
        signed(b"# private\nnot-a-catalog", 1, key)
    data = signed(b"# private\nLAB;new;12346;new.test;80\n", 1, key)
    assert b"private" not in data


@pytest.mark.parametrize("platform,layout", [
    ("win32", "OneDrive - Work/TN-LX/Catalogos"),
    ("win32", "OneDrive - Work/Catalogos"),
    ("darwin", "Library/CloudStorage/OneDrive-Work/Owner - Catalogos"),
    ("darwin", "Library/CloudStorage/OneDrive-Personal/TN-LX/Catalogos"),
])
def test_detect_and_configure(feed, platform, layout):
    from tnlx.private_catalog import drive_roots
    sub, cat, folder, publish = feed
    source = cat.profile / layout
    source.mkdir(parents=True)
    (source / "catalogo.tnlx").write_bytes((folder / "catalogo.tnlx").read_bytes())
    roots = drive_roots(platform, cat.profile, {}, [])
    found = sub.discover(cat, roots + roots)
    assert len(found) == 1 and len(found[0]["changes"]) == 1
    assert len(found[0]["conflicts"]) == 1 and len(found[0]["fingerprint"]) == 64
    assert not sub.path(cat).exists() and not (cat.profile / "tuneis.local.csv").exists()
    sub.setup(cat, found[0]["token"])
    after = read_catalog(cat.profile, None)
    assert len(after.rows) == 2 and sub.run(after,"status")["connected"]
    assert sub.discover(after, roots) == []
    assert cat.source.read_bytes() == b"LAB;old;12345;old.test;80\n"


def test_multiple_accounts_and_stale_offer(feed):
    from tnlx.private_catalog import drive_roots
    sub, cat, folder, publish = feed
    second = cat.profile / "Second"
    second.mkdir()
    (second / "catalogo.tnlx").write_bytes((folder / "catalogo.tnlx").read_bytes())
    roots = drive_roots("win32", cat.profile, {"OneDriveCommercial":str(folder)}, [second])
    offers = sub.discover(cat, roots)
    assert len(offers) == 2
    publish(2)
    with pytest.raises(RequestError):
        sub.setup(cat, next(o["token"] for o in offers if "Cloud" in o["label"]))
    assert not sub.path(cat).exists()
    (second / "catalogo.tnlx").write_bytes(b"malformed")
    assert len(sub.discover(cat, roots)) == 1
    with pytest.raises(RequestError):
        sub.setup(cat, "invalid")


def test_first_run_preview_cannot_create_files(feed):
    sub, cat, folder, publish = feed
    fresh = cat.profile / "Fresh"
    missing = read_catalog(fresh, None, allow_missing=True)
    offer, = sub.discover(missing, [folder])
    assert not fresh.exists()
    sub.setup(missing, offer["token"])
    assert len(read_catalog(fresh, None).rows) == 1
    assert not (fresh / "app_config.json").exists()


def test_desktop_fresh_setup_and_repeat(feed, monkeypatch):
    from tnlx import desktop_local as local
    _, cat, folder, publish = feed
    monkeypatch.setattr(local, "_user_data_dir", lambda: cat.profile)
    monkeypatch.setattr("tnlx.private_catalog.drive_roots", lambda *args: [folder])
    with local.LocalApp(cat.profile / "empty", {}) as app:
        options = dict(action="status", revision="", discover=True)
        result = app.invoke("privateCatalog", options).result(timeout=3)
        choice, = result["offers"]
        assert not app.engine.profile.exists()
        answer = app.invoke("privateCatalog", dict(action="setup", token=choice["token"], revision=""))
        assert answer["snapshot"]["ok"] and answer["snapshot"]["rows"]
        options["revision"] = answer["snapshot"]["revision"]
        assert app.invoke("privateCatalog", options)["connected"]
        with pytest.raises(RequestError):
            app.invoke("privateCatalog", dict(action="setup", token=choice["token"], revision=""))


def test_setup_preserves_occupied_ports_and_local_changes(feed, monkeypatch):
    sub, cat, folder, publish = feed
    choice, = sub.discover(cat, [folder])
    monkeypatch.setattr(sessions, "port_busy", lambda port: True)
    with pytest.raises(RequestError):
        sub.setup(cat, choice["token"])
    assert not sub.path(cat).exists() and not (cat.profile / "tuneis.local.csv").exists()


def test_repeat_preview_keeps_token_only_for_same_content(feed):
    sub, cat, folder, publish = feed
    first, = sub.discover(cat, [folder])
    repeat, = sub.discover(cat, [folder])
    assert repeat["token"] == first["token"]
    publish(2)
    newer, = sub.discover(cat, [folder])
    assert newer["token"] != first["token"]
    with pytest.raises(RequestError):
        sub.setup(cat, first["token"])


def test_failed_subscription_does_not_import(feed, monkeypatch):
    sub, cat, folder, publish = feed
    choice, = sub.discover(cat, [folder])
    sub.root.write_bytes(b"blocked")
    with pytest.raises(OSError):
        sub.setup(cat, choice["token"])
    assert not (cat.profile / "tuneis.local.csv").exists()


def test_legacy_catalog_signing_command_still_writes_a_readable_snapshot(tmp_path, monkeypatch):
    import base64
    import subprocess
    import sys
    from pathlib import Path

    from tnlx.infrastructure.signed_catalog import read

    key = Ed25519PrivateKey.generate()
    source = tmp_path / "source.csv"
    row = b"LAB;api;3123;api.test;443\n"
    source.write_bytes(row)
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("PYTHONPATH", str(root / "src"))
    result = subprocess.run(
        [sys.executable, "-m", "tnlx.private_catalog", str(source), "1", str(tmp_path)],
        input=base64.b64encode(key.private_bytes_raw()) + b"\n",
        cwd=tmp_path,
        capture_output=True,
        check=True,
        timeout=15,
    )
    version, fingerprint, _, content = read(tmp_path)
    assert version == 1
    assert result.stdout.decode().split() == ["SHA-256", fingerprint]
    assert base64.b64decode(content) == row
    assert source.read_bytes() == row
