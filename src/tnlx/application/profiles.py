"""Read profile preferences and prepare validated changes."""

import json
from pathlib import Path
from urllib.parse import urlsplit

from tnlx.constants import CSV_HEADER_LINE
from tnlx.domain.errors import require
from tnlx.infrastructure.local_files import contents
from tnlx.infrastructure.profile_store import read_profile


def profile_data(catalog):
    return json.loads(contents(catalog.profile / "app_config.json") or b"{}")


def settings(catalog):
    cfg = catalog.cfg
    raw = profile_data(catalog)
    return dict(
        has_host=bool(cfg["ssh_host"] or cfg["jump_hosts"]),
        has_identity=bool(cfg["ssh_identity_file"]),
        has_url=bool(raw.get("shared_csv_url")),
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
    parsed = urlsplit(url)
    require(
        parsed.scheme in ("https", "http")
        and parsed.hostname
        and not parsed.username
        and not parsed.password
        and not any(c.isspace() for c in url),
        "url",
    )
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
        "default_group": "Grupo inicial",
        "pause_on_blur": "Pausa em segundo plano",
        "autoreload": "Recarregar CSV automaticamente",
        "ssh_host": "Servidor SSH",
        "ssh_agent": "Agente SSH",
        "jump_hosts": "Bastiões por grupo",
        "dark_mode": "Tema",
        "gui_auto_reconnect": "Reconexão",
        "gui_active_tunnels_height_px": "Altura da área de ativos",
        "refresh_interval": "Intervalo de atualização",
        "shared_csv_url": "Origem de sincronização",
        "webhook_url": "Webhook de monitorização",
        "ssh_user": "Utilizador da interface web",
        "auto_check": "Verificação automática",
        "show_latency": "Latência",
        "confirm_delete": "Confirmação de remoção",
        "remember": "CSV de arranque",
        "remove_identity": "Remover chave configurada",
    }
    require(set(values) <= labels.keys())
    changes = []
    for field, value in values.items():
        name = field
        if field == "ssh_host":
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
        changes.append("Alterar chave privada")
    require(changes, "unchanged")
    return (json.dumps(cfg, ensure_ascii=False, indent=2) + "\n").encode(), changes


def initialize(profile):
    require(not read_profile(profile / "app_config.json", strict=True)["csv_path"], "profile")
    profile.mkdir(parents=True, exist_ok=True)
    with (profile / "tuneis.csv").open("xb") as stream:
        stream.write(CSV_HEADER_LINE.encode())
