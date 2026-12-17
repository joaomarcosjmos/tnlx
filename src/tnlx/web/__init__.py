"""Local web UI for tnlx (Tier 4 — T4.3).

Run with:
    tnlx web [--host 127.0.0.1] [--port 18080]

Opens an HTMX-driven status page at http://localhost:18080/ that auto-refreshes
every 5 seconds. JSON endpoints under /api/* reuse the existing tnlx logic so
the contract documented in docs/llm-usage.md applies here too.
"""

from tnlx.web.app import create_app

__all__ = ["create_app"]
