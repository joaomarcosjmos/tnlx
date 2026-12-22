"""Compatibility import for :mod:`tnlx.application.updates`."""

import sys

from tnlx.application import updates as _implementation

sys.modules[__name__] = _implementation
