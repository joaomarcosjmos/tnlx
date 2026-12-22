"""Local cache shared by the current and previous portable launchers."""

import hashlib
import os
import sys
import tempfile
from pathlib import Path

LIMIT = 16 * 1024 * 1024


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


def cache_dir():
    root = (Path(os.environ["LOCALAPPDATA"]) if sys.platform == "win32" and os.getenv("LOCALAPPDATA")
            else Path.home() / "Library" / "Application Support")
    return root / "tnlx-programa" / "updates-v1"


def markers(cache):
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    return cache.glob("*.sig")


def cached_archive(cache, digest, limit):
    path = cache / (digest + ".pyz")
    if path.stat().st_size <= limit and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return path
    return None
