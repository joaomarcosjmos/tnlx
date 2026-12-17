"""Tests for csv_io — CSV read/write and validation."""

import pytest

from tnlx.csv_io import (
    load_document_rows,
    load_tunnels_from_csv,
    normalize_tunnel_rows,
    save_document_rows,
    validate_tunnel_row,
)


# ---------------------------------------------------------------------------
# normalize_tunnel_rows
# ---------------------------------------------------------------------------

class TestNormalizeTunnelRows:
    def test_empty(self):
        assert normalize_tunnel_rows([]) == []

    def test_single_group_no_separator(self):
        rows = [
            {"grupo": "DEV", "servico": "a", "porta_local": "1", "ip_remoto": "x", "porta_remota": "1"},
            {"grupo": "DEV", "servico": "b", "porta_local": "2", "ip_remoto": "x", "porta_remota": "2"},
        ]
        result = normalize_tunnel_rows(rows)
        assert len(result) == 2
        assert not any(r.get("_separator") for r in result)

    def test_two_groups_inserts_separator(self):
        rows = [
            {"grupo": "DEV", "servico": "a", "porta_local": "1", "ip_remoto": "x", "porta_remota": "1"},
            {"grupo": "TST", "servico": "b", "porta_local": "2", "ip_remoto": "x", "porta_remota": "2"},
        ]
        result = normalize_tunnel_rows(rows)
        assert len(result) == 3
        assert result[1].get("_separator") is True

    def test_existing_separators_are_stripped_then_reinserted(self):
        rows = [
            {"grupo": "DEV", "servico": "a", "porta_local": "1", "ip_remoto": "x", "porta_remota": "1"},
            {"_separator": True},
            {"grupo": "TST", "servico": "b", "porta_local": "2", "ip_remoto": "x", "porta_remota": "2"},
        ]
        result = normalize_tunnel_rows(rows)
        seps = [i for i, r in enumerate(result) if r.get("_separator")]
        assert len(seps) == 1
        assert seps[0] == 1


# ---------------------------------------------------------------------------
# validate_tunnel_row
# ---------------------------------------------------------------------------

class TestValidateTunnelRow:
    def _valid(self, **overrides):
        row = {
            "grupo": "DEV",
            "servico": "test",
            "porta_local": "8080",
            "ip_remoto": "192.0.2.4",
            "porta_remota": "8080",
        }
        row.update(overrides)
        return row

    def test_valid_row_returns_none(self):
        assert validate_tunnel_row(self._valid()) is None

    def test_separator_returns_none(self):
        assert validate_tunnel_row({"_separator": True}) is None

    def test_missing_grupo(self):
        assert validate_tunnel_row(self._valid(grupo="")) is not None

    def test_missing_servico(self):
        assert validate_tunnel_row(self._valid(servico="")) is not None

    def test_missing_porta_local(self):
        assert validate_tunnel_row(self._valid(porta_local="")) is not None

    def test_missing_ip_remoto(self):
        assert validate_tunnel_row(self._valid(ip_remoto="")) is not None

    def test_missing_porta_remota(self):
        assert validate_tunnel_row(self._valid(porta_remota="")) is not None

    def test_non_numeric_port(self):
        assert validate_tunnel_row(self._valid(porta_local="abc")) is not None

    def test_port_zero_invalid(self):
        assert validate_tunnel_row(self._valid(porta_local="0")) is not None

    def test_port_65536_invalid(self):
        assert validate_tunnel_row(self._valid(porta_remota="65536")) is not None

    def test_port_boundaries_valid(self):
        assert validate_tunnel_row(self._valid(porta_local="1", porta_remota="65535")) is None


# ---------------------------------------------------------------------------
# load_document_rows / save_document_rows (round-trip)
# ---------------------------------------------------------------------------

class TestCSVRoundTrip:
    def _rows(self):
        return [
            {"grupo": "DEV", "servico": "jenkins", "porta_local": "18080", "ip_remoto": "192.0.2.4", "porta_remota": "8080"},
            {"grupo": "DEV", "servico": "sonar", "porta_local": "9000", "ip_remoto": "192.0.2.4", "porta_remota": "9000"},
            {"grupo": "TST", "servico": "jenkins", "porta_local": "28080", "ip_remoto": "192.0.2.5", "porta_remota": "8080"},
        ]

    def test_save_and_load(self, tmp_path):
        csv_file = str(tmp_path / "tunnels.csv")
        rows = self._rows()
        err = save_document_rows(csv_file, rows)
        assert err is None

        loaded, err = load_document_rows(csv_file)
        assert err is None
        tunnel_rows = [r for r in loaded if not r.get("_separator")]
        assert len(tunnel_rows) == 3
        assert tunnel_rows[0]["servico"] == "jenkins"
        assert tunnel_rows[0]["grupo"] == "DEV"

    def test_separator_inserted_between_groups(self, tmp_path):
        csv_file = str(tmp_path / "tunnels.csv")
        save_document_rows(csv_file, self._rows())
        loaded, _ = load_document_rows(csv_file)
        seps = [r for r in loaded if r.get("_separator")]
        assert len(seps) == 1

    def test_missing_file_returns_empty(self, tmp_path):
        rows, err = load_document_rows(str(tmp_path / "nonexistent.csv"))
        assert rows == []
        assert err is None

    def test_header_comment_skipped(self, tmp_path):
        csv_file = tmp_path / "t.csv"
        csv_file.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            "DEV;svc;1234;192.0.2.4;1234\n",
            encoding="utf-8",
        )
        rows, err = load_document_rows(str(csv_file))
        assert err is None
        data = [r for r in rows if not r.get("_separator")]
        assert len(data) == 1
        assert data[0]["grupo"] == "DEV"


# ---------------------------------------------------------------------------
# load_tunnels_from_csv
# ---------------------------------------------------------------------------

class TestLoadTunnelsFromCSV:
    def test_returns_tunnel_objects(self, tmp_path):
        csv_file = tmp_path / "t.csv"
        csv_file.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            "DEV;app;3000;192.0.2.4;3000\n",
            encoding="utf-8",
        )
        tunnels, err = load_tunnels_from_csv(str(csv_file), "bastion.example.com")
        assert err is None
        assert len(tunnels) == 1
        t = tunnels[0]
        assert t.group == "DEV"
        assert t.service == "app"
        assert t.local_port == "3000"
        assert t.ssh_host == "bastion.example.com"

    def test_missing_file_returns_error(self, tmp_path):
        tunnels, err = load_tunnels_from_csv(str(tmp_path / "missing.csv"), "host")
        assert tunnels == []
        assert err is not None

    def test_comment_rows_skipped(self, tmp_path):
        csv_file = tmp_path / "t.csv"
        csv_file.write_text(
            "# grupo;servico;porta_local;ip_remoto;porta_remota\n"
            "# DEV;old;9999;192.0.2.4;9999\n"
            "DEV;real;3000;192.0.2.4;3000\n",
            encoding="utf-8",
        )
        tunnels, err = load_tunnels_from_csv(str(csv_file), "host")
        assert err is None
        assert len(tunnels) == 1
        assert tunnels[0].service == "real"
