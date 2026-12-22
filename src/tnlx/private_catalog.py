"""Compatibility entry for :mod:`tnlx.application.catalog_subscription`."""

import sys

from tnlx.application import catalog_subscription as _implementation

if __name__ == "__main__":
    _implementation.main()
else:
    sys.modules[__name__] = _implementation
