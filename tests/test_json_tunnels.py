"""Tests for json_tunnels — JSON parsing and alias resolution."""

import json
import pytest

from tnlx.json_tunnels import parse_tunnels_json


def _make_json(**overrides):
    obj = {
        "grupo": "DEV",
        "servico": "app",
        "porta_local": "3000",
        "ip_remoto": "192.0.2.4",
        "porta_remota": "3000",
    }
    obj.update(overrides)
    return json.dumps([obj])


class TestParseTunnelsJSON:
    def test_valid_pt_keys(self):
        rows, err = parse_tunnels_json(_make_json())
        assert err is None
        assert len(rows) == 1
        assert rows[0]["grupo"] == "DEV"

    def test_valid_en_aliases(self):
        obj = {
            "group": "DEV",
            "service": "app",
            "local_port": "3000",
            "remote_ip": "192.0.2.4",
            "remote_port": "3000",
        }
        rows, err = parse_tunnels_json(json.dumps([obj]))
        assert err is None
        assert rows[0]["grupo"] == "DEV"
        assert rows[0]["servico"] == "app"

    def test_single_object_accepted(self):
        obj = {
            "grupo": "DEV",
            "servico": "x",
            "porta_local": "1",
            "ip_remoto": "192.0.2.4",
            "porta_remota": "1",
        }
        rows, err = parse_tunnels_json(json.dumps(obj))
        assert err is None
        assert len(rows) == 1

    def test_empty_text_returns_error(self):
        rows, err = parse_tunnels_json("")
        assert err is not None
        assert rows == []

    def test_empty_array_returns_error(self):
        rows, err = parse_tunnels_json("[]")
        assert rows == []
        assert err is not None

    def test_invalid_json_returns_error(self):
        rows, err = parse_tunnels_json("{not valid json")
        assert rows == []
        assert err is not None

    def test_missing_required_field_returns_error(self):
        obj = {"grupo": "DEV", "servico": "x", "porta_local": "1", "ip_remoto": "192.0.2.4"}
        rows, err = parse_tunnels_json(json.dumps([obj]))
        assert rows == []
        assert err is not None

    def test_invalid_port_returns_error(self):
        rows, err = parse_tunnels_json(_make_json(porta_local="abc"))
        assert rows == []
        assert err is not None

    def test_multiple_tunnels(self):
        data = [
            {"grupo": "DEV", "servico": "a", "porta_local": "1", "ip_remoto": "x", "porta_remota": "1"},
            {"grupo": "TST", "servico": "b", "porta_local": "2", "ip_remoto": "x", "porta_remota": "2"},
        ]
        rows, err = parse_tunnels_json(json.dumps(data))
        assert err is None
        assert len(rows) == 2

    def test_non_list_non_dict_returns_error(self):
        rows, err = parse_tunnels_json('"just a string"')
        assert rows == []
        assert err is not None
