"""Compatibility import for :mod:`tnlx.infrastructure.openssh`."""

import sys

from tnlx.infrastructure import openssh as _implementation

# Keep one module object so both paths share configuration and runtime state.
sys.modules[__name__] = _implementation
