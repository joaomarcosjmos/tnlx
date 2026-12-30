"""Use disposable profiles for all command and integration tests."""

import pytest

from tnlx import app_config


@pytest.fixture(autouse=True)
def isolated_profile(tmp_path_factory, request, monkeypatch):
    folder = tmp_path_factory.mktemp("profile")
    for name in ("APPDATA", "LOCALAPPDATA", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setenv("LOCALAPPDATA", str(folder.parent / (folder.name + "-local")))
    monkeypatch.setattr("tnlx.infrastructure.audit.directory", lambda: folder.parent / (folder.name + "-audit"))
    monkeypatch.setattr(app_config, "CONFIG_PATH", folder / "app_config.json")
    if hasattr(request.module, "CSV_PATH"):
        source = folder / "tuneis.csv"
        source.write_text(
            "DEV;mongo;17017;192.0.2.2;27017\n"
            "DEV;demo;1337;192.0.2.8;1337\n"
            "DEVOPS;one;15001;one.example.test;80\n"
            "DEVOPS;two;15002;two.example.test;80\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(request.module, "CSV_PATH", source)

import pytest as _pytest


@_pytest.fixture(autouse=True)
def isolated_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr("tnlx.sessions.ROOT", tmp_path / "runtime")
