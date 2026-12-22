from importlib import import_module

import pytest


@pytest.mark.parametrize(
    ("legacy", "canonical"),
    [
        ("tunnel", "openssh"),
        ("sessions", "sessions"),
        ("ssh_auth", "ssh_auth"),
    ],
)
def test_legacy_and_infrastructure_imports_share_one_module(legacy, canonical):
    assert import_module(f"tnlx.{legacy}") is import_module(f"tnlx.infrastructure.{canonical}")


@pytest.mark.parametrize(
    ("legacy", "canonical"),
    [
        ("app_config", "infrastructure.profile_store"),
        ("csv_io", "infrastructure.csv_catalog"),
        ("json_tunnels", "infrastructure.json_catalog"),
        ("desktop_catalog", "application.catalog"),
        ("desktop_management", "application.catalog_management"),
        ("private_catalog", "application.catalog_subscription"),
    ],
)
def test_profile_and_catalog_imports_share_one_module(legacy, canonical):
    assert import_module(f"tnlx.{legacy}") is import_module(f"tnlx.{canonical}")
