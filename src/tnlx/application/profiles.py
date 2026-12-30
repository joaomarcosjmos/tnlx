"""Read profile preferences and prepare validated changes."""

import json
from pathlib import Path

from tnlx.constants import CSV_HEADER_LINE
from tnlx.domain.errors import require
from tnlx.infrastructure import enterprise
from tnlx.infrastructure.https_io import valid_https_url
from tnlx.infrastructure.local_files import contents
from tnlx.infrastructure.profile_store import read_profile

MCP_LEVELS = enterprise.LEVELS


def valid_access(value):
    return isinstance(value, dict) and all(
        isinstance(group, str) and group and group == group.strip() and level in MCP_LEVELS
        for group, level in value.items()
    )


def profile_data(catalog):
    return json.loads(contents(catalog.profile / "app_config.json") or b"{}")


def settings(catalog):
    cfg = catalog.cfg
    raw = profile_data(catalog)
    limits = enterprise.policy().get("mcp_max", {})
    groups = {r["group"] for r in catalog.rows if r["group"]}
    if valid_access(raw.get("mcp_access")):
        groups.update(raw["mcp_access"])
    return dict(
        mcp_limits={g: enterprise.ceiling(g, "manage", limits) for g in groups
                    if limits and enterprise.ceiling(g, "manage", limits) != "manage"},
        mcp_configured="mcp_access" in raw,
        mcp_access=raw.get("mcp_access") if valid_access(raw.get("mcp_access")) else {},
        has_host=bool(cfg["ssh_host"] or cfg["jump_hosts"]),
        has_identity=bool(cfg["ssh_identity_file"]),
        has_url=bool(raw.get("shared_csv_url")),
        protect_urls=raw.get("protect_urls") is True,
        gui_active_tunnels_height_px=cfg["gui_active_tunnels_height_px"],
        gui_auto_reconnect=cfg["gui_auto_reconnect"],
        dark_mode=catalog.dark,
        autoreload=bool(raw.get("autoreload", True)),
        refresh_interval=interval(raw),
        saved_source=bool(cfg["csv_path"]) and Path(cfg["csv_path"]).expanduser() == catalog.source,
        default_group=raw.get("default_group", "")
        if isinstance(raw.get("default_group", ""), str)
        else "",
        pause_on_blur=bool(raw.get("pause_on_blur", True)),
    )


def interval(raw):
    value = raw.get("refresh_interval", 8)
    return value if type(value) is int and 1 <= value <= 3600 else 8


def validate_url(url):
    require(valid_https_url(url), "url")
    return url


def validate_host(host):
    require(
        isinstance(host, str)
        and host
        and not host.startswith("-")
        and not any(c.isspace() or c == "\0" for c in host),
        "host",
    )


def configure(catalog, values, identity):
    cfg = profile_data(catalog)
    labels = {
        "mcp_access": "MCP permissions",
        "protect_urls": "Protect saved URLs",
        "default_group": "Startup group",
        "pause_on_blur": "Pause in background",
        "autoreload": "Reload CSV automatically",
        "ssh_host": "SSH server",
        "ssh_agent": "SSH agent",
        "jump_hosts": "Bastions by group",
        "dark_mode": "Theme",
        "gui_auto_reconnect": "Reconnection",
        "gui_active_tunnels_height_px": "Active list height",
        "refresh_interval": "Refresh interval",
        "shared_csv_url": "Sync source",
        "webhook_url": "Monitoring webhook",
        "ssh_user": "Web interface user",
        "auto_check": "Automatic check",
        "show_latency": "Latency",
        "confirm_delete": "Confirm removal",
        "remember": "Startup CSV",
        "remove_identity": "Remove configured key",
    }
    require(set(values) <= labels.keys())
    changes = []
    for field, value in values.items():
        if field == "mcp_access":
            require(valid_access(value))
            previous = cfg.get(field, {})
            if not valid_access(previous):
                previous = {}
            groups = {r["group"] for r in catalog.rows if r["group"]}
            require(set(value) == groups | set(previous))
            for group, level in value.items():
                if previous.get(group) != level:
                    changes.append(f"MCP | {group} | {level}")
            cfg[field] = value
            continue
        name = field
        if field == "protect_urls":
            require(value is True)
        elif field == "ssh_host":
            if value != "":
                validate_host(value)
        elif field == "jump_hosts":
            require(isinstance(value, dict))
            for group, host in value.items():
                require(group.strip() and group == group.strip())
                validate_host(host)
        elif field == "default_group":
            require(value == "" or any(r["group"] == value for r in catalog.rows))
        elif field == "ssh_user":
            if value:
                validate_host(value)
        elif field in (
            "ssh_agent",
            "dark_mode",
            "gui_auto_reconnect",
            "autoreload",
            "pause_on_blur",
            "auto_check",
            "show_latency",
            "confirm_delete",
        ):
            require(type(value) is bool)
        elif field == "gui_active_tunnels_height_px":
            require(type(value) is int and 48 <= value <= 400, "height")
        elif field == "refresh_interval":
            require(type(value) is int and 1 <= value <= 3600, "interval")
        elif field in ("shared_csv_url", "webhook_url"):
            if value != "":
                validate_url(value)
        elif field == "remember":
            require(type(value) is bool)
            name = "csv_path"
            value = str(catalog.source) if value else ""
        elif field == "remove_identity":
            require(value is True and not identity)
            name = "ssh_identity_file"
            value = ""
        if cfg.get(name) != value:
            cfg[name] = value
            changes.append(labels[field])
    if identity:
        require(Path(identity).is_absolute() and Path(identity).is_file(), "identity")
        cfg["ssh_identity_file"] = identity
        changes.append("Change private key")
    require(changes, "unchanged")
    return (json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode(), changes


def initialize(profile):
    require(not read_profile(profile / "app_config.json", strict=True)["csv_path"], "profile")
    profile.mkdir(parents=True, exist_ok=True)
    with (profile / "tuneis.csv").open("xb") as stream:
        stream.write(CSV_HEADER_LINE.encode())
