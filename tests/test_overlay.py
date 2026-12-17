"""Tests for layered CSV loading (Tier 2 — T2.1).

A shared `tuneis.csv` (versioned by the team) can be overlaid by an optional
per-user `tuneis.local.csv` next to it. Rows in the local file replace shared
rows that share the same (group, service) key. New (group, service) pairs in
the local file are appended. The result is what `tnlx list/status/...` see.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnlx import cli
from tnlx.csv_io import (
    load_tunnels_layered,
    merge_overlay_rows,
)


# ---------------------------------------------------------------------------
# merge_overlay_rows (pure function)
# ---------------------------------------------------------------------------
def _row(group, service, local_port, remote_ip="192.0.2.4", remote_port="1234"):
    return {
        "grupo": group,
        "servico": service,
        "porta_local": str(local_port),
        "ip_remoto": remote_ip,
        "porta_remota": str(remote_port),
    }


class TestMergeOverlayRows:
    def test_empty_local_returns_shared_unchanged(self):
        shared = [_row("DEV", "mongo", 17017)]
        assert merge_overlay_rows(shared, []) == shared

    def test_empty_shared_returns_local(self):
        local = [_row("DEV", "kibana", 5601)]
        assert merge_overlay_rows([], local) == local

    def test_local_overrides_matching_pair(self):
        shared = [_row("DEV", "mongo", 17017)]
        local = [_row("DEV", "mongo", 18888)]
        merged = merge_overlay_rows(shared, local)
        assert len(merged) == 1
        assert merged[0]["porta_local"] == "18888"

    def test_local_appends_new_pair(self):
        shared = [_row("DEV", "mongo", 17017)]
        local = [_row("DEV", "kibana", 5601)]
        merged = merge_overlay_rows(shared, local)
        assert len(merged) == 2
        services = {r["servico"] for r in merged}
        assert services == {"mongo", "kibana"}

    def test_preserves_shared_order(self):
        shared = [
            _row("DEV", "mongo", 17017),
            _row("DEV", "pg", 15432),
            _row("TST", "mongo", 27017),
        ]
        local = [_row("DEV", "pg", 19999)]
        merged = merge_overlay_rows(shared, local)
        # mongo (DEV), pg (DEV, overridden), mongo (TST)
        assert [r["servico"] for r in merged] == ["mongo", "pg", "mongo"]
        assert merged[1]["porta_local"] == "19999"

    def test_skips_separator_markers(self):
        shared = [_row("DEV", "mongo", 17017), {"_separator": True}]
        local = [_row("DEV", "kibana", 5601)]
        merged = merge_overlay_rows(shared, local)
        assert not any(r.get("_separator") for r in merged)


# ---------------------------------------------------------------------------
# load_tunnels_layered (file-level)
# ---------------------------------------------------------------------------
class TestLoadTunnelsLayered:
    def _write(self, path: Path, rows: list[str]):
        path.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            + "\n".join(rows) + "\n",
            encoding="utf-8",
        )

    def test_missing_local_falls_back_to_shared(self, tmp_path):
        shared = tmp_path / "tuneis.csv"
        self._write(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        local = tmp_path / "tuneis.local.csv"  # does not exist

        tunnels, err = load_tunnels_layered(str(shared), str(local), "fake.host")
        assert err is None
        assert len(tunnels) == 1
        assert tunnels[0].service == "mongo"
        assert tunnels[0].local_port == "17017"

    def test_local_overrides_local_port(self, tmp_path):
        shared = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        self._write(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        self._write(local, ["DEV;mongo;18888;192.0.2.2;27017"])

        tunnels, err = load_tunnels_layered(str(shared), str(local), "fake.host")
        assert err is None
        assert len(tunnels) == 1
        assert tunnels[0].local_port == "18888"

    def test_local_adds_new_service(self, tmp_path):
        shared = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        self._write(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        self._write(local, ["DEV;kibana;5601;192.0.2.1;5601"])

        tunnels, err = load_tunnels_layered(str(shared), str(local), "fake.host")
        services = {t.service for t in tunnels}
        assert services == {"mongo", "kibana"}

    def test_missing_shared_returns_error(self, tmp_path):
        _, err = load_tunnels_layered(
            str(tmp_path / "missing.csv"), None, "fake.host"
        )
        assert err is not None


# ---------------------------------------------------------------------------
# TunnelManager auto-detect overlay
# ---------------------------------------------------------------------------
class TestTunnelManagerOverlay:
    def _write(self, path: Path, rows: list[str]):
        path.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            + "\n".join(rows) + "\n",
            encoding="utf-8",
        )

    def test_auto_detects_adjacent_local_csv(self, tmp_path, monkeypatch):
        # Force app_config to a minimal dict so we don't read the user's real one.
        monkeypatch.setattr(cli, "load_app_config", lambda: {})

        shared = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        self._write(shared, ["DEV;mongo;17017;192.0.2.2;27017"])
        self._write(local, ["DEV;mongo;18888;192.0.2.2;27017"])

        manager = cli.TunnelManager(str(shared))
        data = manager.list_tunnels_json()
        assert len(data) == 1
        assert data[0]["local_port"] == 18888

    def test_no_overlay_when_local_missing(self, tmp_path, monkeypatch):
        monkeypatch.setattr(cli, "load_app_config", lambda: {})

        shared = tmp_path / "tuneis.csv"
        self._write(shared, ["DEV;mongo;17017;192.0.2.2;27017"])

        manager = cli.TunnelManager(str(shared))
        data = manager.list_tunnels_json()
        assert len(data) == 1
        assert data[0]["local_port"] == 17017
