"""CLI shim — runs tnlx without `pip install -e .` by injecting `src/` on sys.path."""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from tnlx.cli import main

if __name__ == "__main__":
    sys.exit(main() or 0)
