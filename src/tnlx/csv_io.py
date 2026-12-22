"""Compatibility entry for :mod:`tnlx.infrastructure.csv_catalog`."""

import sys

from tnlx.infrastructure import csv_catalog as _implementation

sys.modules[__name__] = _implementation
