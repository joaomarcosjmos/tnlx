"""Select, stage and activate signed portable releases."""

import os
import sys
import time
import zipfile
from http.client import HTTPException

from cryptography.exceptions import InvalidSignature

from ..domain.release_versions import number
from ..infrastructure import audit
from ..infrastructure.enterprise import release_keys
from ..infrastructure.github_releases import (
    ROOT,
    download,
    stable_archive,
    stable_manifest,
    stable_tag,
)
from ..infrastructure.update_cache import LIMIT, cache_dir, cached_archive, markers, store
from ..infrastructure.update_verification import PUBLIC, require_archive, verify_manifest

ERRORS = (OSError, ValueError, HTTPException, InvalidSignature, zipfile.BadZipFile)
VERSION = "1.7.0"


def latest_version():
    return stable_tag()


def verify(record):
    for public in release_keys(PUBLIC):
        try:
            return verify_manifest(record, public)
        except InvalidSignature:
            continue
    raise InvalidSignature("No trusted release signature")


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


def _download_release(cache, fetch, record, version, digest, authorize=None):
    body = stable_archive(fetch, ROOT, version, LIMIT)
    require_archive(body, digest)
    if authorize:
        authorize()
    # The administrator can retire a key during a download or consent prompt.
    if verify(record) != (version, digest):
        raise ValueError("manifest")
    path = cache / (digest + ".pyz")
    store(path, body)
    store(cache / (digest + ".sig"), record)
    audit.record("update.staged", "ok")
    return path


def stage_approved(record, authorize):
    """Pin the approved release and check access again before writing the cache."""
    version, digest = verify(record)
    cache = cache_dir()
    staged = stage(cache, None)
    if number(version) <= number(staged or VERSION):
        return
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    _download_release(cache, download, record, version, digest, authorize)


def select(cache, fetch, current=VERSION, *, strict=False):
    """Read immutable versions newest first. Only activate a fully verified pair."""
    chosen = None
    try:
        for marker in markers(cache):
            try:
                version, digest = verify(marker.read_bytes())
                if number(version) <= number(current):
                    continue
                path = cached_archive(cache, digest, LIMIT)
                if path is not None:
                    chosen, current = path, version
            except ERRORS:
                continue
        if fetch:
            record = stable_manifest(fetch, ROOT)
            version, digest = verify(record)
            if number(version) > number(current):
                chosen = _download_release(cache, fetch, record, version, digest)
    except ERRORS:
        if strict:
            raise
        if fetch:
            print("Update unavailable. Using local version.", file=sys.stderr)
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
        print("Update unavailable. Using local version.", file=sys.stderr)
        target = select(cache_dir(), None, current)
    if target:
        sys.argv.insert(1, "--verified-release")
        runpy.run_path(str(target), run_name="__main__")
        raise SystemExit(0)
