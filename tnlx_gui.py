"""Ponto de entrada legado — usa o pacote `tnlx` (sem `pip install -e .`)."""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from tnlx.main_window import main

if __name__ == "__main__":
    main()
