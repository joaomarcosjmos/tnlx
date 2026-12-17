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
