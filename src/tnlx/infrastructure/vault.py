"""Store only optional service URLs in the OS vault, never SSH key material."""

import ctypes as c
import json
import re
import secrets
import sys
from contextlib import suppress

from tnlx.domain.errors import RequestError, require
from tnlx.infrastructure import audit
from tnlx.infrastructure.local_files import atomic, contents

FIELDS = ("shared_csv_url", "webhook_url")
PREFIX = "tnlx-vault:"
SERVICE = b"TN-LX.URL"


def _windows(name, data=None, *, delete=False):
    from ctypes import wintypes as w

    class Credential(c.Structure):
        _fields_ = [
            ("Flags", w.DWORD),
            ("Type", w.DWORD),
            ("TargetName", w.LPWSTR),
            ("Comment", w.LPWSTR),
            ("LastWritten", w.FILETIME),
            ("CredentialBlobSize", w.DWORD),
            ("CredentialBlob", c.c_void_p),
            ("Persist", w.DWORD),
            ("AttributeCount", w.DWORD),
            ("Attributes", c.c_void_p),
            ("TargetAlias", w.LPWSTR),
            ("UserName", w.LPWSTR),
        ]

    api = c.WinDLL("Advapi32.dll", use_last_error=True)
    target = "TN-LX.URL/" + name
    generic = 1
    if delete:
        api.CredDeleteW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD]
        if not api.CredDeleteW(target, generic, 0):
            raise OSError("vault")
    elif data is not None:
        blob = c.create_string_buffer(data)
        item = Credential(
            Type=generic,
            TargetName=target,
            Persist=2,
            UserName="TN-LX",
            CredentialBlobSize=len(data),
            CredentialBlob=c.addressof(blob),
        )
        api.CredWriteW.argtypes = [c.POINTER(Credential), w.DWORD]
        try:
            if not api.CredWriteW(c.byref(item), 0):
                raise OSError("vault")
        finally:
            c.memset(blob, 0, len(data))
    else:
        ptr = c.POINTER(Credential)()
        api.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.POINTER(c.POINTER(Credential))]
        if not api.CredReadW(target, generic, 0, c.byref(ptr)):
            raise OSError("vault")
        try:
            return c.string_at(ptr.contents.CredentialBlob, ptr.contents.CredentialBlobSize)
        finally:
            api.CredFree.argtypes = [c.c_void_p]
            api.CredFree.restype = None
            api.CredFree(ptr)


def _mac(name, data=None, *, delete=False):
    # Native calls keep secrets off the command line and out of process listings.
    api = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    account = name.encode("ascii")
    base = [c.c_void_p, c.c_uint32, c.c_char_p, c.c_uint32, c.c_char_p]
    args = (None, len(SERVICE), SERVICE, len(account), account)
    if data is not None:
        add = api.SecKeychainAddGenericPassword
        add.argtypes = base + [c.c_uint32, c.c_char_p, c.c_void_p]
        if add(*args, len(data), data, None):
            raise OSError("vault")
        return
    size, value, item = c.c_uint32(), c.c_void_p(), c.c_void_p()
    find = api.SecKeychainFindGenericPassword
    find.argtypes = base + [c.POINTER(c.c_uint32), c.POINTER(c.c_void_p), c.POINTER(c.c_void_p)]
    if find(*args, c.byref(size), c.byref(value), c.byref(item) if delete else None):
        raise OSError("vault")
    try:
        if not delete:
            return c.string_at(value, size.value)
        cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        try:
            if api.SecKeychainItemDelete(item):
                raise OSError("vault")
        finally:
            cf.CFRelease.restype = None
            cf.CFRelease(item)
    finally:
        api.SecKeychainItemFreeContent(None, value)


def _native(*args, **kwargs):
    if sys.platform == "win32":
        return _windows(*args, **kwargs)
    if sys.platform == "darwin":
        return _mac(*args, **kwargs)
    raise OSError("vault unavailable")


def _put(name, value):
    data = value.encode("utf8")
    require(0 < len(data) <= 2560, "vault")
    _native(name, data)


def _get(name):
    return _native(name).decode("utf8")


def resolve(cfg, field):
    require(field in FIELDS, "vault")
    value = cfg.get(field, "")
    require(isinstance(value, str), "vault")
    if not value.startswith(PREFIX):
        return value
    name = value[len(PREFIX) :]
    require(re.fullmatch(field + r"/[0-9a-f]{32}", name), "vault")
    try:
        return _get(name)
    except (OSError, KeyError, ValueError, AttributeError):
        raise RequestError("vault") from None


def save(path, before, after):
    """Create immutable references only at commit. Keep the previous version recoverable."""
    require(contents(path) == before and not path.is_symlink(), "stale")
    cfg = json.loads(after)
    backup = before
    created = {}
    try:
        if cfg.get("protect_urls") is True:

            def protect(raw):
                for field in FIELDS:
                    value = raw.get(field)
                    if not value:
                        continue
                    require(isinstance(value, str), "vault")
                    if value.startswith(PREFIX):
                        continue
                    key = (field, value)
                    if key not in created:
                        name = field + "/" + secrets.token_hex(16)
                        _put(name, value)
                        created[key] = name
                        require(_get(name) == value, "vault")
                    raw[field] = PREFIX + created[key]
                return (json.dumps(raw, ensure_ascii=False, indent=2) + "\n").encode()

            after = protect(cfg)
            if before is not None:
                previous = json.loads(before)
                previous["protect_urls"] = True
                backup = protect(previous)
        require(contents(path) == before, "stale")
        if backup is not None:
            atomic(path.with_suffix(".json.bak"), backup)
            # A committed backup may already reference these credentials.
            created.clear()
        require(contents(path) == before, "stale")
        atomic(path, after)
        created.clear()
    except (OSError, ValueError, KeyError, AttributeError):
        raise RequestError("vault" if cfg.get("protect_urls") else "write") from None
    finally:
        for name in created.values():
            with suppress(OSError, AttributeError):
                _native(name, delete=True)
    audit.record("profile.save", "ok")


def migrate(path):
    before = contents(path)
    require(before is not None, "profile")
    raw = json.loads(before)
    require(isinstance(raw, dict), "profile")
    raw["protect_urls"] = True
    save(path, before, json.dumps(raw).encode())
    audit.record("vault.migrate", "ok")
