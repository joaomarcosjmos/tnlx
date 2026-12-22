"""Compatibility entry for :mod:`tnlx.infrastructure.json_catalog`."""

import sys

from tnlx.infrastructure import json_catalog as _implementation

sys.modules[__name__] = _implementation
