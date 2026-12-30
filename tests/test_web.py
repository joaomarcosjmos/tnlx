"""Tests for the local web UI (Tier 4 — T4.3, formerly deferred)."""

from __future__ import annotations

from pathlib import Path

import pytest

# Skip the whole module if fastapi isn't available — keeps the suite green
# for users who don't install the `web` extra.
fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from tnlx import state
from tnlx.web import create_app

REPO_ROOT = Path(__file__).resolve().parents[1]


def _local_client(app):
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))



def _write_csv(path: Path, rows: list[str]):
    path.write_text(
        "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
        + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


@pytest.fixture
def app_with_csv(tmp_path, monkeypatch):
    csv = tmp_path / "tuneis.csv"
    _write_csv(csv, [
        "DEV;mongo;17017;192.0.2.2;27017",
        "DEV;pg;15432;192.0.2.3;5432",
        "TST;mongo;27017;192.0.2.7;27017",
    ])
    monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
    return create_app(csv_path=str(csv))


# ---------------------------------------------------------------------------
# Index page
# ---------------------------------------------------------------------------
class TestIndex:
    def test_index_renders_html(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.get("/")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]
        assert "tnlx" in r.text.lower()

    def test_index_includes_htmx_and_tailwind(self, app_with_csv):
        client = _local_client(app_with_csv)
        body = client.get("/").text
        assert "htmx" in body.lower()
        assert "https://" not in body
        for file in ("htmx.min.js", "json-enc.js", "tailwind.css"):
            assert client.get("/static/" + file).status_code == 200
        assert "https://" not in client.get("/api/docs").text
        assert "tailwind" in body.lower()

    def test_index_contains_status_partial_target(self, app_with_csv):
        client = _local_client(app_with_csv)
        body = client.get("/").text
        # The page must include the HTMX-driven status region.
        assert "/partials/status-table" in body


# ---------------------------------------------------------------------------
# JSON API
# ---------------------------------------------------------------------------
class TestJsonApi:
    def test_api_list(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.get("/api/list")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list)
        assert len(data) == 3
        assert {item["service"] for item in data} == {"mongo", "pg"}

    def test_api_status_returns_state_per_tunnel(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.get("/api/status")
        assert r.status_code == 200
        data = r.json()
        assert all("state" in item for item in data)
        assert all(item["state"] == "down" for item in data)

    def test_api_status_respects_group_filter(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.get("/api/status", params={"group": "DEV"})
        data = r.json()
        assert all(item["group"] == "DEV" for item in data)

    def test_api_which(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.get("/api/which/15432")
        assert r.status_code == 200
        payload = r.json()
        assert payload["service"] == "pg"

    def test_api_which_not_mapped_returns_404(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.get("/api/which/63999")
        assert r.status_code == 404
        assert r.json()["error"] == "port_not_mapped"

    def test_api_doctor_returns_findings(self, app_with_csv, monkeypatch):
        import subprocess

        from tnlx import doctor as doctor_mod
        monkeypatch.setattr(doctor_mod.shutil, "which", lambda _: "/usr/bin/ssh")
        monkeypatch.setattr(
            doctor_mod.subprocess, "run",
            lambda *a, **kw: subprocess.CompletedProcess(
                args=a, returncode=0, stdout="", stderr=""
            ),
        )
        client = _local_client(app_with_csv)
        r = client.get("/api/doctor")
        assert r.status_code == 200
        findings = r.json()
        assert isinstance(findings, list)
        assert all("severity" in f for f in findings)


# ---------------------------------------------------------------------------
# Actions (up/down/check) via JSON POST
# ---------------------------------------------------------------------------
class TestActions:
    def test_up_calls_start_detached(self, app_with_csv, monkeypatch):
        monkeypatch.setattr("tnlx.sessions.port_busy", lambda port: False)
        from tnlx.web import app as web_app_mod
        calls = {"started": 0}

        class _FakeTunnel:
            def __init__(self, *a, **k): pass
            def start_detached(self):
                calls["started"] += 1
                return True, "", 4242

        monkeypatch.setattr(web_app_mod, "Tunnel", _FakeTunnel)
        client = _local_client(app_with_csv)
        r = client.post("/api/up", json={"target": "DEV/mongo"})
        assert r.status_code == 200
        assert calls["started"] == 1
        body = r.json()
        assert body[0]["action"] == "started"
        assert body[0]["pid"] == 4242

    def test_down_uses_stop_helper(self, app_with_csv, monkeypatch):
        monkeypatch.setattr(
            state, "list_running_tunnels",
            lambda: [
                {"pid": 4242, "local_port": 17017,
                 "remote_ip": "192.0.2.2", "remote_port": 27017}
            ],
        )
        killed = []
        monkeypatch.setattr(
            "tnlx.sessions.stop",
            lambda source, row: (killed.append(row["pid"]) or ("stopped", None)) if row["pid"] else ("noop", "already_down"),
        )
        client = _local_client(app_with_csv)
        r = client.post("/api/down", json={"target": "DEV/mongo"})
        assert r.status_code == 200
        assert killed == [4242]
        assert r.json()[0]["action"] == "stopped"


# ---------------------------------------------------------------------------
# HTMX partials
# ---------------------------------------------------------------------------
class TestPartials:
    def test_status_table_partial_is_html_fragment(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.get("/partials/status-table")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]
        # Must contain rows for the configured tunnels but NOT a full <html> doc.
        assert "<html" not in r.text.lower()
        assert "mongo" in r.text
        assert "pg" in r.text

    def test_status_table_partial_filters_by_group(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.get("/partials/status-table", params={"group": "DEV"})
        assert "TST" not in r.text  # filter excluded the TST row
        assert "DEV" in r.text

    def test_status_table_has_data_state_attribute(self, app_with_csv):
        """The state filter on the client reads tr.dataset.state — it must
        be set by the partial."""
        client = _local_client(app_with_csv)
        body = client.get("/partials/status-table").text
        assert 'data-state="down"' in body or 'data-state="up"' in body


# ---------------------------------------------------------------------------
# Group target: "tnlx up DEV" should iterate the whole DEV group
# ---------------------------------------------------------------------------
class TestGroupTarget:
    def test_up_with_bare_group_starts_all_in_group(
        self, app_with_csv, monkeypatch
    ):
        monkeypatch.setattr("tnlx.sessions.port_busy", lambda port: False)
        from tnlx.web import app as web_app_mod
        starts = []

        class _FakeTunnel:
            def __init__(self, **kw): self.kw = kw
            def start_detached(self):
                starts.append((self.kw["group"], self.kw["service"]))
                return True, "", 9000 + len(starts)

        monkeypatch.setattr(web_app_mod, "Tunnel", _FakeTunnel)
        client = _local_client(app_with_csv)
        r = client.post("/api/up", json={"target": "DEV"})
        assert r.status_code == 200
        # Two DEV tunnels in the fixture CSV (mongo + pg).
        services_started = {s for _, s in starts}
        assert services_started == {"mongo", "pg"}


# ---------------------------------------------------------------------------
# CRUD: POST /api/tunnels, PUT /api/tunnels/{g}/{s}, DELETE /api/tunnels/{g}/{s}
# ---------------------------------------------------------------------------
class TestCrudTunnels:
    def test_add_writes_to_local_overlay_by_default(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        from tnlx.web import create_app
        app = create_app(csv_path=str(csv))
        client = _local_client(app)
        r = client.post("/api/tunnels", json={
            "group": "DEV", "service": "kibana",
            "local_port": 5601, "remote_ip": "192.0.2.1", "remote_port": 5601,
        })
        assert r.status_code == 201
        payload = r.json()
        assert payload["action"] == "added"
        # The local overlay file should now exist next to the shared CSV
        overlay = tmp_path / "tuneis.local.csv"
        assert overlay.exists()
        assert "kibana" in overlay.read_text(encoding="utf-8")
        # Shared CSV untouched
        assert "kibana" not in csv.read_text(encoding="utf-8")

    def test_add_rejects_duplicate(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        from tnlx.web import create_app
        app = create_app(csv_path=str(csv))
        client = _local_client(app)
        r = client.post("/api/tunnels", json={
            "group": "DEV", "service": "mongo",
            "local_port": 18888, "remote_ip": "192.0.2.2", "remote_port": 27017,
        })
        assert r.status_code == 409
        assert r.json()["detail"]["error"] == "duplicate"

    def test_add_rejects_invalid_port(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, [])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        from tnlx.web import create_app
        app = create_app(csv_path=str(csv))
        client = _local_client(app)
        r = client.post("/api/tunnels", json={
            "group": "DEV", "service": "kibana",
            "local_port": 99999, "remote_ip": "192.0.2.1", "remote_port": 5601,
        })
        assert r.status_code == 400
        assert r.json()["detail"]["error"] == "invalid_row"

    def test_delete_removes_row(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        _write_csv(local, ["DEV;kibana;5601;192.0.2.1;5601"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        from tnlx.web import create_app
        app = create_app(csv_path=str(csv))
        client = _local_client(app)
        r = client.delete("/api/tunnels/DEV/kibana")
        assert r.status_code == 200
        assert r.json()["action"] == "deleted"
        assert "kibana" not in local.read_text(encoding="utf-8")
        # Shared CSV untouched
        assert "mongo" in csv.read_text(encoding="utf-8")

    def test_delete_noop_when_absent(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        from tnlx.web import create_app
        app = create_app(csv_path=str(csv))
        client = _local_client(app)
        r = client.delete("/api/tunnels/DEV/ghost")
        assert r.status_code == 200
        assert r.json()["action"] == "noop"

    def test_update_replaces_row(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        local = tmp_path / "tuneis.local.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        _write_csv(local, ["DEV;jenkins;18080;192.0.2.8;8080"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        from tnlx.web import create_app
        app = create_app(csv_path=str(csv))
        client = _local_client(app)
        r = client.put("/api/tunnels/DEV/jenkins", json={
            "group": "DEV", "service": "jenkins",
            "local_port": 28080,  # changed from 18080
            "remote_ip": "192.0.2.8", "remote_port": 8080,
        })
        assert r.status_code == 200
        assert r.json()["action"] == "updated"
        local_text = local.read_text(encoding="utf-8")
        assert "28080" in local_text
        assert "18080" not in local_text


# ---------------------------------------------------------------------------
# Settings PATCH + reload
# ---------------------------------------------------------------------------
class TestConfig:
    def test_patch_merges_into_app_config(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        # Redirect CONFIG_PATH so we don't clobber the user's real config.
        from tnlx import app_config
        fake_cfg = tmp_path / "app_config.json"
        monkeypatch.setattr(app_config, "CONFIG_PATH", fake_cfg)

        from tnlx.web import create_app
        app = create_app(csv_path=str(csv))
        client = _local_client(app)
        r = client.patch("/api/config", json={
            "bastion_host": "mybastion",
            "refresh_interval": 15,
        })
        assert r.status_code == 200
        cfg = r.json()
        assert cfg["ssh_host"] == "mybastion"
        assert cfg["refresh_interval"] == 15

    def test_reload_returns_count(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, [
            "DEV;mongo;17017;192.0.2.2;27017",
            "DEV;pg;15432;192.0.2.3;5432",
        ])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])

        from tnlx.web import create_app
        app = create_app(csv_path=str(csv))
        client = _local_client(app)
        r = client.post("/api/config/reload")
        assert r.status_code == 200
        assert r.json()["tunnels"] == 2


# ---------------------------------------------------------------------------
# POST /api/check — the button that was 404ing
# ---------------------------------------------------------------------------
class TestCheck:
    def test_check_returns_probe_result(self, app_with_csv, monkeypatch):
        import tnlx.cli
        monkeypatch.setattr(tnlx.cli, "_probe_tcp",
                            lambda host, port, **k: {"state": "refused"})
        client = _local_client(app_with_csv)
        r = client.post("/api/check", json={"target": "DEV/mongo"})
        assert r.status_code == 200
        data = r.json()
        assert data[0]["service"] == "mongo"
        assert data[0]["state"] == "refused"

    def test_check_unknown_target_returns_404(self, app_with_csv):
        client = _local_client(app_with_csv)
        r = client.post("/api/check", json={"target": "DEV/ghost"})
        assert r.status_code == 404

    def test_check_latency_appears_in_status_partial(self, app_with_csv, monkeypatch):
        import tnlx.cli
        monkeypatch.setattr(tnlx.cli, "_probe_tcp",
                            lambda host, port, **k: {"state": "reachable",
                                                     "latency_ms": 3.5})
        client = _local_client(app_with_csv)
        client.post("/api/check", json={"target": "DEV/mongo"})
        body = client.get("/partials/status-table").text
        assert "3.5" in body


class TestFormsSendJson:
    def test_config_and_tunnel_forms_use_json_enc(self, app_with_csv):
        """Both write forms must carry json-enc, else pydantic endpoints 422."""
        body = _local_client(app_with_csv).get("/").text
        for anchor in ('hx-patch="/api/config"', 'id="tunnel-form"'):
            i = body.index(anchor)
            assert "json-enc" in body[i - 140:i + 300]


class TestBindGuard:
    def _args(self, **ov):
        import argparse
        base = dict(file=None, host="127.0.0.1", port=18080,
                    json_output=True, allow_remote=False)
        base.update(ov)
        return argparse.Namespace(**base)

    def test_non_loopback_refused_without_flag(self):
        from tnlx import cli
        with pytest.raises(SystemExit):
            cli.cmd_web(self._args(host="0.0.0.0"))

    def test_loopback_ok(self, monkeypatch):
        import sys as _sys
        import types

        from tnlx import cli
        fake = types.ModuleType("uvicorn")
        fake.run = lambda *a, **k: None
        monkeypatch.setitem(_sys.modules, "uvicorn", fake)
        cli.cmd_web(self._args(host="127.0.0.1"))  # must not raise


class TestConfigHardening:
    def test_patch_rejects_host_starting_with_dash(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["DEV;mongo;17017;192.0.2.2;27017"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        from tnlx import app_config
        monkeypatch.setattr(app_config, "CONFIG_PATH", tmp_path / "app_config.json")
        from tnlx.web import create_app
        client = _local_client(create_app(csv_path=str(csv)))
        r = client.patch("/api/config", json={"bastion_host": "-oProxyCommand=x"})
        assert r.status_code == 400

    def test_up_uses_group_jump_host(self, tmp_path, monkeypatch):
        csv = tmp_path / "tuneis.csv"
        _write_csv(csv, ["PRD;cluster-demo;36437;192.0.2.9;6443"])
        monkeypatch.setattr(state, "list_running_tunnels", lambda: [])
        from tnlx.web import app as web_app_mod
        monkeypatch.setattr(
            web_app_mod, "load_app_config",
            lambda: {"ssh_host": "jspicoas", "jump_hosts": {"PRD": "jump-prod"}})
        captured = {}

        class _FakeTunnel:
            def __init__(self, **kw): captured.update(kw)
            def start_detached(self): return True, "", 1

        monkeypatch.setattr(web_app_mod, "Tunnel", _FakeTunnel)
        from tnlx.web import create_app
        client = _local_client(create_app(csv_path=str(csv)))
        client.post("/api/up", json={"target": "PRD/cluster-demo"})
        assert captured.get("ssh_host") == "jump-prod"
