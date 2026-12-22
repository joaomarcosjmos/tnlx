import hashlib
import io
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tnlx import updates


def test_signed_cache_offline_and_tampering(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(updates, "PUBLIC", key.public_key().public_bytes_raw().hex())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("__main__.py", "")
        archive.writestr("ui/index.html", "test")
    app = buf.getvalue()
    def manifest(version):
        message = b"tnlx-v1 " + version + b" " + hashlib.sha256(app).hexdigest().encode()
        return message + b" " + key.sign(message).hex().encode()

    def fetch(url, limit):
        assert url.startswith("https://github.com/joaomarcosjmos/tnlx/releases/")
        return release if url.endswith(".sig") else payload

    release, payload = manifest(b"1.4.0"), app
    profile = tmp_path / "profile"
    profile.mkdir()
    for name in ("app_config.json", "tuneis.csv", "tuneis.local.csv"):
        (profile / name).write_bytes(b"personal")
    cache = tmp_path / "cache"
    def select(source):
        return updates.select(cache, source, current="1.3.2")

    chosen = select(fetch)
    assert chosen.read_bytes() == app
    assert select(None) == chosen
    release = manifest(b"1.3.1")
    assert select(fetch) == chosen
    release = manifest(b"1.5.0").replace(b"1.5.", b"1.6.")
    assert select(fetch) == chosen
    release, payload = manifest(b"1.5.0"), b"bad"
    assert select(fetch) == chosen
    assert select(lambda *_: b"bad") == chosen
    chosen.write_bytes(b"modified")
    assert select(None) is None
    assert all(f.read_bytes() == b"personal" for f in profile.iterdir())


def test_notification_requires_verified_newer_release(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(updates, "PUBLIC", key.public_key().public_bytes_raw().hex())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("__main__.py", "")
        archive.writestr("ui/index.html", "test")
    data = buf.getvalue()
    msg = b"tnlx-v1 1.3.10 " + hashlib.sha256(data).hexdigest().encode()
    record = msg + b" " + key.sign(msg).hex().encode()
    def fetch(url, limit):
        return record if url.endswith(".sig") else data
    assert updates.stage(tmp_path, lambda *_: b"bad", "1.3.2") is None
    assert updates.stage(tmp_path, fetch, "1.3.2") == "1.3.10"
    assert updates.stage(tmp_path, None, "1.3.2") == "1.3.10"
    assert updates.stage(tmp_path, None, "1.3.10") is None
    next(tmp_path.glob("*.pyz")).write_bytes(b"bad")
    assert updates.stage(tmp_path, None, "1.3.2") is None


def test_check_distinguishes_invalid_release_from_current(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        updates.stage(tmp_path, lambda *_: b"bad", strict=True)


def test_pilot_can_upgrade_to_first_stable_with_same_base_version(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(updates, "PUBLIC", key.public_key().public_bytes_raw().hex())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("__main__.py", "")
        archive.writestr("ui/index.html", "test")
    data = buf.getvalue()

    def fetch(version):
        message = b"tnlx-v1 " + version + b" " + hashlib.sha256(data).hexdigest().encode()
        record = message + b" " + key.sign(message).hex().encode()
        return lambda url, limit: record if url.endswith(".sig") else data

    pilot = "1.4.5-rc.1"
    assert updates.stage(tmp_path, fetch(b"1.4.4"), pilot, strict=True) is None
    assert updates.stage(tmp_path, fetch(b"1.4.5"), pilot, strict=True) == "1.4.5"
    assert updates.stage(tmp_path, None, "1.4.5", strict=True) is None


def test_legacy_update_import_resolves_to_application_owner():
    from importlib import import_module

    assert updates is import_module("tnlx.application.updates")


def test_stable_feed_rejects_even_a_signed_pilot_manifest(tmp_path, monkeypatch):
    import pytest

    key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(updates, "PUBLIC", key.public_key().public_bytes_raw().hex())
    message = b"tnlx-v1 1.4.5-rc.2 " + b"0" * 64
    record = message + b" " + key.sign(message).hex().encode()
    calls = []

    def fetch(url, limit):
        calls.append(url)
        return record

    with pytest.raises(ValueError, match="manifest"):
        updates.select(tmp_path, fetch, "1.4.4", strict=True)
    assert calls == [updates.ROOT + "latest/download/tnlx.sig"]
    assert list(tmp_path.iterdir()) == []
