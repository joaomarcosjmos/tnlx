"""Compatibility entry for :mod:`tnlx.infrastructure.profile_store`."""

import sys

from tnlx.infrastructure import profile_store as _implementation

sys.modules[__name__] = _implementation
