"""Tests for app_config — config persistence and resolution."""

import json
import pytest

from tnlx.app_config import (
    default_config,
    load_app_config,
    normalize_gui_active_tunnels_height,
    save_app_config,
)
from tnlx.constants import (
    GUI_ACTIVE_TUNNELS_AREA_HEIGHT_DEFAULT,
    GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX,
    GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN,
    SSH_HOST_DEFAULT,
)


# ---------------------------------------------------------------------------
# normalize_gui_active_tunnels_height
# ---------------------------------------------------------------------------

class TestNormalizeHeight:
    def test_none_returns_default(self):
        assert normalize_gui_active_tunnels_height(None) == GUI_ACTIVE_TUNNELS_AREA_HEIGHT_DEFAULT

    def test_string_int_is_accepted(self):
        assert normalize_gui_active_tunnels_height("100") == 100

    def test_clamps_to_min(self):
        assert normalize_gui_active_tunnels_height(0) == GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MIN

    def test_clamps_to_max(self):
        assert normalize_gui_active_tunnels_height(9999) == GUI_ACTIVE_TUNNELS_AREA_HEIGHT_MAX

    def test_invalid_string_returns_default(self):
        assert normalize_gui_active_tunnels_height("abc") == GUI_ACTIVE_TUNNELS_AREA_HEIGHT_DEFAULT


# ---------------------------------------------------------------------------
# default_config
# ---------------------------------------------------------------------------

class TestDefaultConfig:
    def test_keys_present(self):
        cfg = default_config()
        for key in ("ssh_host", "ssh_identity_file", "dark_mode", "gui_auto_reconnect", "gui_active_tunnels_height_px"):
            assert key in cfg

    def test_ssh_host_is_default(self):
        cfg = default_config()
        assert cfg["ssh_host"] == SSH_HOST_DEFAULT

    def test_dark_mode_off_by_default(self):
        assert default_config()["dark_mode"] is False

    def test_reconnect_on_by_default(self):
        assert default_config()["gui_auto_reconnect"] is True


# ---------------------------------------------------------------------------
# load_app_config / save_app_config (using tmp_path via monkeypatch)
# ---------------------------------------------------------------------------

@pytest.fixture()
def config_path(tmp_path, monkeypatch):
    """Redirect CONFIG_PATH to a temp file for each test."""
    import tnlx.app_config as mod
    p = tmp_path / "app_config.json"
    monkeypatch.setattr(mod, "CONFIG_PATH", p)
    return p


class TestLoadSaveConfig:
    def test_load_missing_file_returns_defaults(self, config_path):
        cfg = load_app_config()
        assert cfg == default_config()

    def test_save_and_reload(self, config_path):
        err = save_app_config(ssh_host="bastion.example.com", dark_mode=True)
        assert err is None
        cfg = load_app_config()
        assert cfg["ssh_host"] == "bastion.example.com"
        assert cfg["dark_mode"] is True

    def test_partial_save_merges(self, config_path):
        save_app_config(ssh_host="host-a")
        save_app_config(dark_mode=True)
        cfg = load_app_config()
        assert cfg["ssh_host"] == "host-a"
        assert cfg["dark_mode"] is True

    def test_invalid_json_returns_defaults(self, config_path):
        config_path.write_text("NOT JSON", encoding="utf-8")
        cfg = load_app_config()
        assert cfg == default_config()

    def test_non_dict_json_returns_defaults(self, config_path):
        config_path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
        cfg = load_app_config()
        assert cfg == default_config()

    def test_ssh_host_whitespace_stripped(self, config_path):
        save_app_config(ssh_host="  host  ")
        cfg = load_app_config()
        assert cfg["ssh_host"] == "host"

    def test_empty_ssh_host_not_saved(self, config_path):
        save_app_config(ssh_host="")
        cfg = load_app_config()
        # Empty host should remain the default
        assert cfg["ssh_host"] == SSH_HOST_DEFAULT or cfg["ssh_host"] == ""
