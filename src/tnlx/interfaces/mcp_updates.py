"""App-only MCP tools. Network checks never run in a tunnel operation."""

import os
import sys
from contextlib import asynccontextmanager, suppress
from functools import wraps
from threading import Event, Lock, Thread
from time import time

from tnlx.application import updates
from tnlx.domain.errors import RequestError, require
from tnlx.domain.release_versions import number
from tnlx.infrastructure import enterprise, local_approval
from tnlx.interfaces import mcp_policy
from tnlx.mcp_config import tool_result

INTERVAL = 15 * 60


def portable():
    return sys.platform in ("win32", "darwin") and str(getattr(__loader__, "archive", "")).endswith(
        ".pyz"
    )


def online():
    return os.getenv("TNLX_UPDATES") not in ("original", "offline")


def may_update(level):
    # A client can request local consent for app updates without gaining tunnel access.
    setting = os.getenv("TNLX_MCP_APP_UPDATES")
    allowed = level == "manage" if setting is None else setting == "1"
    return (level != "off" and allowed and portable() and online()
            and enterprise.policy().get("mcp_updates", True))


def authorize():
    require(may_update(mcp_policy.capabilities()), "restricted")


def cached():
    if portable() and os.getenv("TNLX_UPDATES") != "original":
        cache = updates.cache_dir()
        if cache.is_dir():
            return updates.stage(cache, None)
    return None


class Monitor:
    """One signed release check at a time, independent of the stdio event loop."""

    def __init__(self):
        self._lock = Lock()
        self._checked = None
        self._available = None
        self._staged = None
        self._failed = False

    def check(self):
        with self._lock:
            require(mcp_policy.capabilities() != "off", "group_blocked")
            require(online(), "updates_disabled")
            self._staged = cached()
            try:
                record = updates.stable_manifest(updates.download, updates.ROOT)
                version, _ = updates.verify(record)
            except updates.ERRORS:
                self._available = None
                self._failed = True
                raise RequestError("update_check_failed") from None
            self._failed = False
            self._checked = int(time())
            self._available = version if number(version) > number(updates.VERSION) else None
            return record

    def poll(self, stop):
        while not stop.is_set():
            # An unavailable feed or a revoked profile must not stop stdio.
            with suppress(RequestError, OSError, ValueError, TypeError):
                self.check()
            if stop.wait(INTERVAL):
                break

    @asynccontextmanager
    async def lifespan(self, server):
        stop = Event()
        if portable() and online() and mcp_policy.capabilities() != "off":
            Thread(target=self.poll, args=(stop,), daemon=True, name="tnlx-updates").start()
        try:
            yield {}
        finally:
            stop.set()

    def status(self, level):
        staged, available = self._staged, self._available
        if staged and (not available or number(staged) >= number(available)):
            status = "restart_required"
        elif not online():
            status = "disabled"
        elif self._failed:
            status = "check_failed"
        elif available:
            status = "available"
        else:
            status = "current" if self._checked else "unchecked"
        return dict(
            current_version=updates.VERSION,
            available_version=available,
            staged_version=staged,
            restart_required=bool(staged),
            status=status,
            last_verified_at=self._checked,
            can_update=may_update(level),
            automatic_checks=portable() and online(),
        )

    def notify(self, tool):
        @wraps(tool)
        def run(*args, **kwargs):
            result = tool(*args, **kwargs)
            if result["_exit_code"] == 0 and (self._available or self._staged):
                # Keep the original result, including arrays and operation codes, intact.
                result["app_update"] = {
                    "current_version": updates.VERSION,
                    "available_version": self._available,
                    "staged_version": self._staged,
                    "restart_required": bool(self._staged),
                }
            return result

        return run

    def tools(self, level):
        @tool_result
        def app_version() -> dict:
            """Report the running TN-LX version and staged update without network access."""
            level = mcp_policy.capabilities()
            require(level != "off", "group_blocked")
            self._staged = cached()
            return self.status(level)

        @tool_result
        def app_check_update() -> dict:
            """Check the official signed stable manifest without downloading the app."""
            self.check()
            return self.status(mcp_policy.capabilities())

        @tool_result
        def app_update(version: str, confirm: bool) -> dict:
            """Stage a specific signed release after user consent. Reconnect MCP to activate."""
            authorize()
            require(confirm is True, "confirmation_required")
            record = self.check()
            target, _ = updates.verify(record)
            require(version == target and number(target) > number(updates.VERSION), "stale")
            if self._staged and number(self._staged) >= number(target):
                return self.status(mcp_policy.capabilities())
            require(
                local_approval.confirm(
                    f"Update TN-LX from {updates.VERSION} to {target}?\n\n"
                    "Download the signed application from GitHub for this account. "
                    "It takes effect on the next MCP or desktop launch. "
                    "Running tunnels and your profile will be preserved."
                ),
                "approval_denied",
            )
            authorize()
            try:
                updates.stage_approved(record, authorize)
            except updates.ERRORS:
                raise RequestError("update_failed") from None
            self._staged = cached()
            require(self._staged and number(self._staged) >= number(target), "update_failed")
            return self.status(mcp_policy.capabilities())

        tools = {"app_version": app_version, "app_check_update": app_check_update}
        if may_update(level):
            tools["app_update"] = app_update
        return tools
