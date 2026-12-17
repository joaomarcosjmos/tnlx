"""Hardening tests for the tunnel engine: BOM-tolerant CSV read, atomic save,
port-invalid tolerance in matching, and Windows key-ACL detection in doctor."""

from __future__ import annotations

from tnlx import doctor
from tnlx.csv_io import load_document_rows, save_document_rows
from tnlx.state import match_against_config


class TestCsvBom:
    def test_load_handles_utf8_bom_header(self, tmp_path):
        """A UTF-8 BOM must not stop the commented header from being skipped."""
        p = tmp_path / "t.csv"
        p.write_bytes(
            "﻿# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            "DEV;mongo;17017;192.0.2.4;27017\n".encode("utf-8"))
        rows, err = load_document_rows(str(p))
        assert err is None
        tunnels = [r for r in rows if not r.get("_separator")]
        assert len(tunnels) == 1
        assert tunnels[0]["grupo"] == "DEV"
        assert tunnels[0]["porta_local"] == "17017"


class TestCsvAtomicSave:
    def test_save_roundtrip_leaves_no_temp(self, tmp_path):
        p = tmp_path / "t.csv"
        rows = [{"grupo": "DEV", "servico": "mongo", "porta_local": "17017",
                 "ip_remoto": "192.0.2.4", "porta_remota": "27017"}]
        assert save_document_rows(str(p), rows) is None
        back, err = load_document_rows(str(p))
        assert err is None
        t = [r for r in back if not r.get("_separator")]
        assert t[0]["servico"] == "mongo"
        assert list(tmp_path.glob("*.tmp")) == []


class TestMatchInvalidPort:
    def test_non_numeric_local_port_is_invalid_not_crash(self):
        cfg = {"group": "X", "service": "y", "local_port": "abc",
               "remote_ip": "192.0.2.123", "remote_port": "22"}
        result = match_against_config([cfg], [])  # must not raise
        assert result[0]["state"] == "invalid"
        assert result[0]["pid"] is None


class TestWindowsKeyAcl:
    def test_flags_authenticated_users(self):
        out = "C:\\k : NT AUTHORITY\\Authenticated Users:(F)\n      JOAO\\me:(F)"
        assert "Authenticated Users" in doctor._windows_acl_risky_principals(out)

    def test_flags_builtin_users(self):
        out = "C:\\k : BUILTIN\\Users:(RX)\n      JOAO\\me:(F)"
        assert "BUILTIN\\Users" in doctor._windows_acl_risky_principals(out)

    def test_flags_everyone(self):
        out = "C:\\k : Everyone:(F)"
        assert "Everyone" in doctor._windows_acl_risky_principals(out)

    def test_clean_acl_has_no_risky_principals(self):
        out = ("C:\\k : JOAO\\me:(F)\n"
               "       NT AUTHORITY\\SYSTEM:(F)\n"
               "       BUILTIN\\Administrators:(F)")
        assert doctor._windows_acl_risky_principals(out) == []


class TestCsvPortCollisions:
    def test_detects_duplicate_local_port(self, tmp_path):
        p = tmp_path / "t.csv"
        p.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            "DEV;jenkins;18080;192.0.2.4;8080\n"
            "DEV;soladm;18080;192.0.2.5;8080\n"
            "DEV;mongo;17017;192.0.2.6;27017\n", encoding="utf-8")
        findings = doctor.check_csv_local_port_collisions(str(p), "host")
        warns = [f for f in findings if f["severity"] == "warn"]
        assert warns
        assert "18080" in warns[0]["message"]
        assert "jenkins" in warns[0]["message"]
        assert "soladm" in warns[0]["message"]

    def test_clean_csv_reports_ok(self, tmp_path):
        p = tmp_path / "t.csv"
        p.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            "DEV;jenkins;18080;192.0.2.4;8080\n"
            "DEV;mongo;17017;192.0.2.6;27017\n", encoding="utf-8")
        findings = doctor.check_csv_local_port_collisions(str(p), "host")
        assert all(f["severity"] == "ok" for f in findings)


class TestValidateHardening:
    def test_rejects_ip_starting_with_dash(self):
        from tnlx.csv_io import validate_tunnel_row
        row = {"grupo": "DEV", "servico": "x", "porta_local": "1234",
               "ip_remoto": "-oProxyCommand=calc", "porta_remota": "22"}
        assert validate_tunnel_row(row) is not None


class TestResolveSshHost:
    def test_falls_back_to_global(self):
        from tnlx import app_config
        cfg = {"ssh_host": "jspicoas"}
        assert app_config.resolve_ssh_host("DEV", cfg) == "jspicoas"

    def test_group_specific_wins(self):
        from tnlx import app_config
        cfg = {"ssh_host": "jspicoas", "jump_hosts": {"PRD": "jump-prod"}}
        assert app_config.resolve_ssh_host("PRD", cfg) == "jump-prod"
        assert app_config.resolve_ssh_host("DEV", cfg) == "jspicoas"

    def test_empty_group_entry_falls_back(self):
        from tnlx import app_config
        cfg = {"ssh_host": "jspicoas", "jump_hosts": {"PRD": ""}}
        assert app_config.resolve_ssh_host("PRD", cfg) == "jspicoas"

    def test_load_reads_jump_hosts(self, tmp_path, monkeypatch):
        from tnlx import app_config
        cfg_file = tmp_path / "app_config.json"
        cfg_file.write_text(
            '{"ssh_host": "jspicoas", "jump_hosts": {"PRD": "jump-prod"}}',
            encoding="utf-8")
        monkeypatch.setattr(app_config, "CONFIG_PATH", cfg_file)
        loaded = app_config.load_app_config()
        assert loaded["jump_hosts"] == {"PRD": "jump-prod"}
