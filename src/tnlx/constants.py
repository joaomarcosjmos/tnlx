"""Constantes partilhadas da aplicação TN-LX."""

import os
import sys
from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parent


def _assets_dir() -> Path:
    """
    Resolve o directório de assets (logos PNG/SVG) em qualquer contexto:
      - PyInstaller bundle  → sys._MEIPASS/assets   (extraído pelo bootloader)
      - Dev / editable pip  → <repo>/assets
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets"  # type: ignore[attr-defined]
    if _PKG_DIR.parent.name == "src":
        return _PKG_DIR.parent.parent / "assets"
    return _PKG_DIR.parent / "assets"


def _user_data_dir() -> Path:
    """
    Directório gravável do utilizador para CSV e config (multiplataforma).
      - Windows : %APPDATA%\\tnlx
      - macOS   : ~/Library/Application Support/tnlx
      - Linux   : $XDG_CONFIG_HOME/tnlx  ou  ~/.config/tnlx
    """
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
    """
    Resolve o directório de dados (CSV, app_config.json):
      - PyInstaller bundle ou pip install sem data/ → directório do utilizador
      - Dev (pasta data/ existe junto ao repositório) → usa essa pasta
    """
    if getattr(sys, "frozen", False):
        return _user_data_dir()
    # Dev layout: src/tnlx/ → repo é dois níveis acima
    if _PKG_DIR.parent.name == "src":
        candidate = _PKG_DIR.parent.parent / "data"
    else:
        candidate = _PKG_DIR.parent / "data"
    if candidate.is_dir():
        return candidate
    return _user_data_dir()


# Directórios expostos ao resto da aplicação
ASSETS_DIR: Path = _assets_dir()
DATA_DIR: Path = _data_dir()

# Mantido para compatibilidade com código e testes existentes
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

# Área «Túneis ativos» na GUI (altura do scroll em pixels)
GUI_ACTIVE_TUNNELS_AREA_HEIGHT_DEFAULT = 56
GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN = 48
GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX = 400

# Tags de cor no log
TAG_OK = "ok"
TAG_ERRO = "erro"
TAG_STOP = "stop"
TAG_INFO = "info"
