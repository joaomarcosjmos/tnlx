"""Compatibility entry for :mod:`tnlx.application.catalog_management`."""

import sys

from tnlx.application import catalog_management as _implementation

sys.modules[__name__] = _implementation
