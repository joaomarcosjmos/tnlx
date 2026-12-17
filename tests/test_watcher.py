"""Tests for `tnlx watch` (Tier 4 — T4.2)."""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

import pytest

from tnlx import cli, state, watcher

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write_csv(path: Path, rows: list[str]):
    path.write_text(
        "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
        + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------
class TestSnapshotStates:
    def test_returns_dict_keyed_by_group_service(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, [
            "DEV;mongo;17017;192.0.2.2;27017",
            "DEV;pg;15432;192.0.2.3;5432",
        ])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [
            {"pid": 1234, "local_port": 17017,
             "remote_ip": "192.0.2.2", "remote_port": 27017},
        ])
        snap = watcher.snapshot_states(str(csv))
        assert snap[("DEV", "mongo")]["state"] == "up"
        assert snap[("DEV", "pg")]["state"] == "down"
        assert snap[("DEV", "mongo")]["pid"] == 1234


class TestDiffStates:
    def test_no_changes_returns_empty(self):
        a = {("DEV", "mongo"): {"state": "up", "pid": 1}}
        assert watcher.diff_states(a, a) == []

    def test_detects_transition(self):
        prev = {("DEV", "mongo"): {"state": "down", "pid": None}}
        curr = {("DEV", "mongo"): {"state": "up", "pid": 9}}
        events = watcher.diff_states(prev, curr)
        assert len(events) == 1
        ev = events[0]
        assert ev["event"] == "state_change"
        assert ev["group"] == "DEV"
        assert ev["service"] == "mongo"
        assert ev["previous"] == "down"
        assert ev["current"] == "up"
        assert ev["pid"] == 9

    def test_ignores_new_keys_only_present_in_curr(self):
        """A service that appeared only in the latest snapshot is treated as
        new — we don't emit a state_change for it (we have no 'previous')."""
        prev = {}
        curr = {("DEV", "mongo"): {"state": "up", "pid": 9}}
        assert watcher.diff_states(prev, curr) == []

    def test_handles_removed_keys(self):
        prev = {("DEV", "mongo"): {"state": "up", "pid": 9}}
        curr = {}
        # Removed services are not emitted (CSV change, not a tunnel event).
        assert watcher.diff_states(prev, curr) == []


# ---------------------------------------------------------------------------
# Webhook POST
# ---------------------------------------------------------------------------
class TestPostWebhook:
    def test_posts_json_body(self, monkeypatch):
        captured = {}

        class _FakeResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self): return b""

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["body"] = req.data
            captured["headers"] = dict(req.headers)
            return _FakeResp()

        monkeypatch.setattr(watcher, "_urlopen", fake_urlopen)
        ok = watcher.post_to_webhook(
            "https://example.com/hook",
            {"event": "state_change", "group": "DEV", "service": "mongo"},
        )
        assert ok is True
        assert captured["url"] == "https://example.com/hook"
        assert json.loads(captured["body"])["event"] == "state_change"
        # Content-Type header set so e.g. Slack/Teams parse it.
        assert any(
            k.lower() == "content-type" and "json" in v.lower()
            for k, v in captured["headers"].items()
        )

    def test_returns_false_on_network_error(self, monkeypatch):
        from urllib.error import URLError
        def boom(req, timeout=None):
            raise URLError("no route")
        monkeypatch.setattr(watcher, "_urlopen", boom)
        ok = watcher.post_to_webhook("https://x/y", {"event": "x"})
        assert ok is False

    def test_refuses_non_http_scheme(self, monkeypatch):
        called = []
        monkeypatch.setattr(watcher, "_urlopen",
                            lambda *a, **k: called.append(1))
        assert watcher.post_to_webhook("file:///etc/passwd", {"x": 1}) is False
        assert called == []  # never attempted the request


# ---------------------------------------------------------------------------
# run_watch (single-iteration mode)
# ---------------------------------------------------------------------------
class TestRunWatch:
    def test_once_emits_initial_snapshot_event(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        events = []
        watcher.run_watch(
            csv_path=str(csv),
            interval=60,
            webhook=None,
            once=True,
            on_event=events.append,
        )
        kinds = [e["event"] for e in events]
        assert "watch_started" in kinds
        # First snapshot also includes a 'snapshot' event so the consumer
        # always sees baseline state, even without changes.
        assert "snapshot" in kinds

    def test_posts_state_changes_to_webhook(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])

        snapshots = [
            [],  # first iteration: down
            [{"pid": 99, "local_port": 17017,
              "remote_ip": "192.0.2.2", "remote_port": 27017}],  # second: up
        ]
        monkeypatch.setattr(
            state, "list_running_tunnels",
            lambda: snapshots.pop(0) if snapshots else [],
        )
        # Skip real sleeps.
        monkeypatch.setattr(watcher.time, "sleep", lambda _s: None)

        posted = []
        monkeypatch.setattr(
            watcher, "post_to_webhook",
            lambda url, payload: posted.append((url, payload)) or True,
        )

        events = []
        watcher.run_watch(
            csv_path=str(csv),
            interval=1,
            webhook="https://example.com/hook",
            iterations=2,
            on_event=events.append,
        )

        change_events = [e for e in events if e["event"] == "state_change"]
        assert len(change_events) == 1
        assert change_events[0]["service"] == "mongo"
        assert change_events[0]["previous"] == "down"
        assert change_events[0]["current"] == "up"
        # Webhook hit once (one change event), with the same payload.
        assert len(posted) == 1
        assert posted[0][0] == "https://example.com/hook"
        assert posted[0][1]["service"] == "mongo"

    def test_group_filter(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, [
            "DEV;mongo;17017;192.0.2.2;27017",
            "TST;mongo;27017;192.0.2.7;27017",
        ])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        events = []
        watcher.run_watch(
            csv_path=str(csv),
            interval=60,
            webhook=None,
            once=True,
            group="DEV",
            on_event=events.append,
        )
        snap_event = next(e for e in events if e["event"] == "snapshot")
        groups = {item["group"] for item in snap_event["tunnels"]}
        assert groups == {"DEV"}

    def test_http_webhook_emits_insecure_warning(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        events = []
        watcher.run_watch(csv_path=str(csv), once=True,
                          webhook="http://hooks.example.com/x",
                          on_event=events.append)
        assert any(e["event"] == "webhook_insecure" for e in events)


# ---------------------------------------------------------------------------
# cmd_watch integration
# ---------------------------------------------------------------------------
def _ns(**kwargs):
    base = dict(file=None, json_output=True, interval=60,
                webhook=None, group=None, once=True, iterations=None)
    base.update(kwargs)
    return argparse.Namespace(**base)


class TestCmdWatch:
    def test_emits_jsonl_to_stdout(self, tmp_path, capsys, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        cli.cmd_watch(_ns(file=str(csv), once=True))
        out = capsys.readouterr().out
        # Each line should be valid JSON.
        lines = [ln for ln in out.splitlines() if ln.strip()]
        assert len(lines) >= 2
        parsed = [json.loads(ln) for ln in lines]
        assert parsed[0]["event"] == "watch_started"
        assert any(p["event"] == "snapshot" for p in parsed)
