"""Compatibility import for :mod:`tnlx.infrastructure.ssh_auth`."""

import sys

from tnlx.infrastructure import ssh_auth as _implementation

# Keep one module object so both paths share configuration and runtime state.
sys.modules[__name__] = _implementation
