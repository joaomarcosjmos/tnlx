"""Bounded file reads and atomic replacements for local profiles and catalogs."""

import os
import tempfile
from pathlib import Path

from tnlx.domain.errors import require

MAX = 1024 * 1024


def contents(path):
    if not path.exists():
        return None
    require(path.is_file() and path.stat().st_size <= MAX, "limit")
    return path.read_bytes()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.is_symlink(), "write")
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".tnlx-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "posix" and path.exists() and path.suffix == ".csv":
            os.chmod(name, path.stat().st_mode & 0o777)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
