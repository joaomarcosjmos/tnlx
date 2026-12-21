"""Signed portable releases. No user configuration is read by this module."""

import hashlib
import io
import os
import re
import sys
import tempfile
import time
import zipfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC = "709fa5f415ce59ade5af7d3e60e982ac03e24e9e6353443d42bdfbcd42ba90dc"
ROOT = "https://github.com/joaomarcosjmos/tnlx/releases/"
LIMIT = 16 * 1024 * 1024
ERRORS = (OSError, ValueError, HTTPException, InvalidSignature, zipfile.BadZipFile)


def download(url, limit):
    with urlopen(url, timeout=4) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("https")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("size")
        return data


def verify(record):
    match = re.fullmatch(
        rb"tnlx-v1 ([0-9]{1,6}[.][0-9]{1,6}[.][0-9]{1,6}) ([0-9a-f]{64}) ([0-9a-f]{128})",
        record,
    )
    if not match:
        raise ValueError("manifest")
    version, digest, signature = (field.decode() for field in match.groups())
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC)).verify(
        bytes.fromhex(signature), record.rsplit(b" ", 1)[0]
    )
    return version, digest


def number(version):
    base, separator, candidate = version.partition("-rc.")
    parts = tuple(map(int, base.split(".")))
    return (*parts, not separator, int(candidate) if separator else 0)


def store(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
        finally:
            tmp.close()
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


VERSION = "1.4.5-rc.1"


def cache_dir():
    root = (Path(os.environ["LOCALAPPDATA"]) if sys.platform == "win32" and os.getenv("LOCALAPPDATA")
            else Path.home() / "Library" / "Application Support")
    return root / "tnlx-programa" / "updates-v1"


def stage(cache, fetch, current=VERSION, *, strict=False):
    path = select(cache, fetch, current, strict=strict)
    if path:
        try:
            version, digest = verify(path.with_suffix(".sig").read_bytes())
            if digest == path.stem and number(version) > number(current):
                return version
        except ERRORS:
            if strict:
                raise
    return None


def select(cache, fetch, current=VERSION, *, strict=False):
    """Read immutable versions newest first. Only activate a fully verified pair."""
    chosen = None
    try:
        cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        for marker in cache.glob("*.sig"):
            try:
                version, digest = verify(marker.read_bytes())
                if number(version) <= number(current):
                    continue
                path = cache / (digest + ".pyz")
                if path.stat().st_size <= LIMIT and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                    chosen, current = path, version
            except ERRORS:
                continue
        if fetch:
            record = fetch(ROOT + "latest/download/tnlx.sig", 512)
            version, digest = verify(record)
            if number(version) > number(current):
                body = fetch(ROOT + "download/v" + version + "/tnlx-local.pyz", LIMIT)
                if hashlib.sha256(body).hexdigest() != digest:
                    raise ValueError("digest")
                with zipfile.ZipFile(io.BytesIO(body)) as archive:
                    if not {"__main__.py", "ui/index.html"} <= set(archive.namelist()) or archive.testzip():
                        raise ValueError("archive")
                path = cache / (digest + ".pyz")
                store(path, body)
                store(cache / (digest + ".sig"), record)
                chosen = path
    except ERRORS:
        if strict:
            raise
        if fetch:
            print("Atualização indisponível. A usar a versão local.", file=sys.stderr)
    return chosen


last_verified = None


def launch(current):
    global last_verified
    import runpy

    if sys.platform not in ("win32", "darwin") or os.getenv("TNLX_UPDATES") == "original":
        return
    online = not sys.argv[1:2] or sys.argv[1] not in ("--mcp", "--mcp-config", "--mcp-check", "--help", "-h")
    fetch = download if online and os.getenv("TNLX_UPDATES") != "offline" else None
    try:
        target = select(cache_dir(), fetch, current, strict=True)
        if fetch:
            last_verified = int(time.time())
    except ERRORS:
        print("Atualização indisponível. A usar a versão local.", file=sys.stderr)
        target = select(cache_dir(), None, current)
    if target:
        sys.argv.insert(1, "--verified-release")
        runpy.run_path(str(target), run_name="__main__")
        raise SystemExit(0)
