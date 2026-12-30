"""Shared TN-LX constants."""

import os
import sys
from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parent


def _assets_dir() -> Path:
    """Find assets in a PyInstaller bundle or a source checkout."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets"  # type: ignore[attr-defined]
    if _PKG_DIR.parent.name == "src":
        return _PKG_DIR.parent.parent / "assets"
    return _PKG_DIR.parent / "assets"


def _user_data_dir() -> Path:
    """Return the platform-specific folder for the user profile and CSV files."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME", "")
        base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "tnlx"


def _data_dir() -> Path:
    """Use the project data directory when available or the user profile otherwise."""
    if getattr(sys, "frozen", False):
        return _user_data_dir()
    # The package lives two levels below the repository root.
    if _PKG_DIR.parent.name == "src":
        candidate = _PKG_DIR.parent.parent / "data"
    else:
        candidate = _PKG_DIR.parent / "data"
    if candidate.is_dir():
        return candidate
    return _user_data_dir()


# Shared resource paths
ASSETS_DIR: Path = _assets_dir()
DATA_DIR: Path = _data_dir()

# Compatibility path for existing callers and tests
if _PKG_DIR.parent.name == "src":
    REPO_ROOT: Path = _PKG_DIR.parent.parent
else:
    REPO_ROOT = _PKG_DIR.parent

SSH_HOST_DEFAULT = ""
CSV_DEFAULT = str(DATA_DIR / "tuneis.csv")

FIELDNAMES = [
    "grupo",
    "servico",
    "porta_local",
    "ip_remoto",
    "porta_remota",
]

CSV_HEADER_LINE = "# grupo;servico;porta_local;ip_remoto;porta_remota\n"

# Height of the active tunnel list in pixels
GUI_ACTIVE_TUNNELS_AREA_HEIGHT_DEFAULT = 56
GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN = 48
GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX = 400

# Log color tags
TAG_OK = "ok"
TAG_ERRO = "erro"
TAG_STOP = "stop"
TAG_INFO = "info"
