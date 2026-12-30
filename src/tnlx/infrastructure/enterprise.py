"""Read the machine-wide policy. No user profile or client can choose its path."""

import json
import re
import stat
import sys
from pathlib import Path

LEVELS = ("off", "diagnostic", "read", "operate", "manage")
ENVIRONMENTS = ({"TST", "STG"}, {"PP", "PRE"}, {"PRD", "PROD"})
DENY = {"mcp_max": {"*": "off"}, "mcp_updates": False, "release_keys": []}


def policy_path():
    if sys.platform == "win32":
        import ctypes

        buffer = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetSystemWindowsDirectoryW(buffer, len(buffer))
        if not 0 < size < len(buffer):
            raise OSError("Windows directory unavailable")
        return Path(buffer.value) / "TN-LX" / "policy.json"
    if sys.platform == "darwin":
        return Path("/Library/Application Support/TN-LX/policy.json")
    return Path("/etc/tnlx/policy.json")


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def _trusted(path):
    for entry in (path.parent, path):
        meta = entry.lstat()
        if (
            stat.S_ISLNK(meta.st_mode)
            or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            return False
        # The Windows system directory uses inherited ACLs. Unix deployments
        # must restrict writes to root on both the file and its directory.
        if sys.platform != "win32" and (meta.st_uid != 0 or meta.st_mode & 0o022):
            return False
    return True


def policy():
    """Missing policy retains existing behavior. Invalid controls fail closed."""
    try:
        path = policy_path()
        try:
            path.lstat()
        except FileNotFoundError:
            return {}
        if not _trusted(path) or not path.is_file():
            return DENY
        with path.open("rb") as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            return DENY
        data = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(data, dict) or set(data) - DENY.keys():
            return DENY
        if type(data.get("mcp_updates", True)) is not bool:
            return DENY
        groups = data.get("mcp_max", {})
        if not isinstance(groups, dict):
            return DENY
        normalized = {}
        for group, level in groups.items():
            name = group.strip().upper()
            if not name or name in normalized or level not in LEVELS:
                return DENY
            normalized[name] = level
        for aliases in ENVIRONMENTS:
            values = [normalized[key] for key in aliases if key in normalized]
            if values:
                normalized.update(dict.fromkeys(aliases, min(values, key=LEVELS.index)))
        data["mcp_max"] = normalized
        if "release_keys" in data:
            keys = data["release_keys"]
            if (
                not isinstance(keys, list)
                or not 1 <= len(keys) <= 8
                or not all(isinstance(k, str) and re.fullmatch("[0-9a-f]{64}", k) for k in keys)
            ):
                return DENY
        return data
    except (OSError, ValueError, RecursionError, TypeError):
        return DENY


def release_keys(default):
    return policy().get("release_keys", [default])


def ceiling(group, requested, limits):
    maximum = limits.get(group.strip().upper(), limits.get("*", "manage"))
    return min(requested, maximum, key=LEVELS.index)
