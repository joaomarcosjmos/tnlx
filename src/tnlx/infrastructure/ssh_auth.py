"""Local OpenSSH discovery without exposing key material or running SSH config commands."""

import re
import subprocess
from pathlib import Path


def agent_status():
    """Probe the default agent only. Host-specific IdentityAgent may differ."""
    try:
        result = subprocess.run(
            ["ssh-add", "-l"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1.5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError:
        return "missing"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return {0: "ready", 1: "empty", 2: "offline"}.get(result.returncode, "unknown")


def aliases():
    try:
        return _aliases()
    except OSError:
        return []


def _aliases() -> list[str]:
    path = Path.home() / ".ssh" / "config"
    names = set()
    if not path.is_symlink() and path.is_file() and path.stat().st_size <= 1024 * 1024:
        with path.open(encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                match = re.match(
                    r"^\s*Host(?:\s*=\s*|\s+)(.+)", line.split("#", 1)[0], re.IGNORECASE
                )
                if match:
                    for name in match[1].split():
                        if (
                            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,62}", name)
                            and not name.isdigit()
                        ):
                            names.add(name)
    return sorted(names)[:50]
