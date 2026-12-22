"""Compatibility entry for :mod:`tnlx.application.catalog`."""

import sys

from tnlx.application import catalog as _implementation

sys.modules[__name__] = _implementation
