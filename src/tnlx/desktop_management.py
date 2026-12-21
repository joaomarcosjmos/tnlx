"""Preview, validate and atomically apply Desktop changes to existing profiles."""

import base64
import csv
import io
import json
import os
import secrets
import tempfile
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import urlopen

from tnlx import sessions, state
from tnlx.constants import CSV_HEADER_LINE
from tnlx.csv_io import default_local_overlay_path, validate_tunnel_row
from tnlx.application.tunnels import observe
from tnlx.desktop_actions import operate
from tnlx.desktop_catalog import RequestError, key, read_catalog
from tnlx.json_tunnels import parse_tunnels_json

FIELDS = ("group", "service", "local_port", "remote_ip", "remote_port")
PT = ("grupo", "servico", "porta_local", "ip_remoto", "porta_remota")
MAX = 1024 * 1024


def require(condition, reason="invalid"):
    if not condition:
        raise RequestError(reason)


def contents(path):
    if not path.exists():
        return None
    require(path.is_file() and path.stat().st_size <= MAX, "limit")
    return path.read_bytes()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.is_symlink(), "write")
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".tnlx-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "posix" and path.exists() and path.suffix == ".csv":
            os.chmod(name, path.stat().st_mode & 0o777)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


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


def validate(values):
    require(
        len(values) == 5
        and all(isinstance(s, str) and not any(x in s for x in ("\r", "\n", "\0")) for s in values)
    )
    fields = tuple(x.strip() for x in values)
    require(
        not fields[0].startswith("#")
        and not validate_tunnel_row(dict(zip(PT, fields, strict=False))),
        "invalid_row",
    )
    return fields


def line_for(fields, ending):
    out = io.StringIO()
    csv.writer(out, delimiter=";", lineterminator=ending).writerow(validate(fields))
    return out.getvalue()


def parse(data, strict=True):
    # Keep untouched lines byte-for-byte, including comments, BOM and separators.
    text = data.decode("utf-8-sig")
    lines = text.splitlines(keepends=True)
    rows = {}
    for i, line in enumerate(lines):
        if line.lstrip().startswith("#") or not line.strip("; \t\r\n"):
            continue
        try:
            values = next(csv.reader([line], delimiter=";", strict=True))
        except csv.Error as exc:
            raise RequestError("invalid_row") from exc
        fields = validate(values) if strict else tuple(s.strip() for s in (values + [""] * 5)[:5])
        require(len(fields) == 5, "invalid_row")
        target = fields[:2]
        require(target not in rows, "duplicate")
        rows[target] = (i, fields)
    return lines, rows


def edit(data, kind, payload):
    lines, rows = parse(data, False)
    ending = "\r\n" if b"\r\n" in data else "\n"
    if kind != "add":
        target = key(payload["target"])
        require(target in rows, "stale")
        index = rows.pop(target)[0]
    if kind == "remove":
        lines.pop(index)
    else:
        fields = validate([payload["row"][k] for k in FIELDS])
        require(fields[:2] not in rows, "duplicate")
        line = line_for(fields, ending)
        if kind == "add":
            if lines and not lines[-1].endswith(("\n", "\r")):
                lines[-1] += ending
            lines.append(line)
        else:
            lines[index] = line
    return (b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b"") + "".join(lines).encode()


def replacement(kind, catalog, payload, path):
    if kind == "restore":
        backup = contents(path.with_suffix(path.suffix + ".bak"))
        require(backup is not None, "backup")
        return backup
    if kind == "pull":
        url = payload.get("url") or profile_data(catalog).get("shared_csv_url")
        require(url, "url")
        try:
            with urlopen(validate_url(url), timeout=10) as response:
                data = response.read(MAX + 1)
        except OSError as exc:
            raise RequestError("network") from exc
        require(len(data) <= MAX, "limit")
        return data
    require(kind == "import")
    rows, err = parse_tunnels_json(payload["text"])
    require(not err, "json")
    return (CSV_HEADER_LINE + "".join(line_for([r[k] for k in PT], "\n") for r in rows)).encode()


def compare(before, after):
    changes = []
    for target, (_, fields) in after.items():
        label = " / ".join(target)
        destination = f"porta local {fields[2]}, destino {fields[3]}:{fields[4]}"
        if target not in before:
            changes.append(f"Adicionar {label} com {destination}")
        elif before[target][1] != fields:
            old = before[target][1]
            changes.append(
                f"Alterar {label}. Antes, porta local {old[2]}, destino {old[3]}:{old[4]}. Agora, {destination}"
            )
    changes.extend("Remover " + " / ".join(k) for k in before if k not in after)
    return changes or ["Atualizar formatação ou ordem do ficheiro"]


def require_available(catalog, port):
    require(
        not any(int(r["local_port"]) == port for r in catalog.rows if not r["invalid"])
        and not any(int(r["local_port"]) == port for r in state.list_running_tunnels())
        and not sessions.port_busy(port),
        "conflict",
    )


@dataclass
class Draft:
    path: Path
    before: bytes | None
    after: bytes
    token: str
    revision: str
    affected: set
    changes: list
    alternative: int | None = None
    added_ports: tuple[int, ...] = ()

    def commit(self, catalog, token):
        require(
            token == self.token
            and catalog.revision == self.revision
            and contents(self.path) == self.before,
            "stale",
        )
        rows, _ = observe(catalog.rows)
        require(
            not any(key(r) in self.affected and r["state"] in ("up", "unknown") for r in rows),
            "active",
        )
        if self.alternative is not None:
            require(
                any(key(r) in self.affected and r["state"] == "conflict" for r in rows), "stale"
            )
            require_available(catalog, self.alternative)
        if self.added_ports:
            for port in self.added_ports:
                require(not sessions.port_busy(port), "conflict")
            require(
                read_catalog(catalog.profile, catalog.source).revision == self.revision, "stale"
            )
        if self.before is not None:
            atomic(self.path.with_suffix(self.path.suffix + ".bak"), self.before)
        require(contents(self.path) == self.before, "stale")
        atomic(self.path, self.after)


def csv_path(catalog, scope):
    require(scope in ("shared", "local"))
    path = catalog.source if scope == "shared" else default_local_overlay_path(str(catalog.source))
    require(path.suffix.lower() == ".csv" and not path.is_symlink(), "write")
    return path


def document(catalog, scope):
    body = contents(csv_path(catalog, scope))
    return body.decode("utf-8-sig") if body is not None else CSV_HEADER_LINE


def update_bytes(content):
    """Read only one data file in memory. Never unpack paths or run archive contents."""
    require(isinstance(content, str) and len(content) <= 699052, "catalog_size")
    try:
        data = base64.b64decode(content, validate=True)
        require(0 < len(data) <= MAX // 2, "catalog_size")
        if not data.startswith(b"PK\x03\x04"):
            return data
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            require(len(archive.infolist()) <= 32, "catalog_file")
            choices = []
            for item in archive.infolist():
                parts = item.filename.replace("\\", "/").split("/")
                require(parts[0] and ".." not in parts, "catalog_file")
                name = parts[-1].casefold()
                if "__MACOSX" in parts or name.startswith("._"):
                    continue
                if name.endswith(".csv") or (
                    name.endswith(".txt")
                    and not any(mark in name for mark in ("leia-me", "readme", "ler-primeiro"))
                ):
                    choices.append(item)
            require(len(choices) == 1, "catalog_file")
            item = choices[0]
            require(
                item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and not item.flag_bits & 1,
                "catalog_file",
            )
            require(item.file_size <= MAX // 2, "catalog_size")
            with archive.open(item) as stream:
                return stream.read(MAX // 2 + 1)
    except (ValueError, EOFError, RuntimeError, zipfile.BadZipFile, zlib.error, OSError):
        raise RequestError("catalog_file") from None


def merge_preview(catalog, payload, *, allow_missing=False):
    """Append safe additions to the personal layer, keeping its original bytes."""
    data = update_bytes(payload["content"])
    require(len(data) <= MAX // 2, "catalog_size")
    try:
        lines = data.decode("utf-8-sig").splitlines()
    except UnicodeError:
        raise RequestError("catalog_file") from None
    path = csv_path(catalog, "local")
    before = contents(path)
    body = before if before is not None else CSV_HEADER_LINE.encode()
    parse(body)
    require(read_catalog(catalog.profile, catalog.source, allow_missing=allow_missing).revision == catalog.revision, "stale")

    def normalized(values):
        group, service, port, host, remote = values
        return group.casefold(), service.casefold(), int(port), host.casefold(), int(remote)

    def endpoint(row):
        return row[0], row[3], row[4]

    current = {}
    ports = set()
    destinations = set()
    for item in catalog.rows:
        require(not item["invalid"], "invalid_row")
        entry = normalized([item[k] for k in FIELDS])
        current[entry[:2]] = entry
        ports.add(entry[2])
        destinations.add(endpoint(entry))

    incoming = {}
    existing = 0
    for line in lines:
        if line.lstrip().startswith("#") or not line.strip("; \t"):
            continue
        try:
            values = next(csv.reader([line], delimiter=";", strict=True))
        except csv.Error:
            raise RequestError("invalid_row") from None
        if tuple(x.strip().lower() for x in values) in (PT, FIELDS):
            continue
        require(len(values) == 5 and all(len(x) <= 255 for x in values), "invalid_row")
        fields = validate(values)
        entry = normalized(fields)
        if entry in incoming:
            existing += 1
        else:
            incoming[entry] = fields
    require(incoming, "catalog_file")
    require(len(incoming) + existing <= 1000, "catalog_size")
    names = Counter(r[:2] for r in incoming)
    bindings = Counter(r[2] for r in incoming)
    targets = Counter(map(endpoint, incoming))
    changes, conflicts, added = [], [], []
    for row, fields in incoming.items():
        name, port = row[:2], row[2]
        label = " / ".join(fields[:2])
        if current.get(name) == row:
            existing += 1
            continue
        if name in current:
            reason = "configuração existente diferente"
        elif names[name] > 1:
            reason = "definições diferentes no ficheiro"
        elif port in ports or bindings[port] > 1:
            reason = f"porta {port} repetida"
        elif endpoint(row) in destinations or targets[endpoint(row)] > 1:
            reason = "destino repetido neste ambiente"
        elif sessions.port_busy(port):
            reason = f"porta {port} ocupada"
        else:
            added.append(fields)
            changes.append(f"{label} · porta {port} · {fields[3]}:{fields[4]}")
            continue
        conflicts.append(f"{label} · {reason}")

    preview = dict(
        file=path.name,
        token=None,
        changes=changes,
        conflicts=conflicts,
        existing=existing,
        preserved=len(catalog.rows),
    )
    if not added:
        return None, preview
    ending = "\r\n" if b"\r\n" in body else "\n"
    if body and not body.endswith((b"\r", b"\n")):
        body += ending.encode()
    after = body + "".join(line_for(row, ending) for row in added).encode()
    require(len(after) <= MAX, "limit")
    parse(after)
    draft = Draft(
        path,
        before,
        after,
        secrets.token_hex(16),
        catalog.revision,
        {row[:2] for row in added},
        changes,
        added_ports=tuple(int(row[2]) for row in added),
    )
    preview["token"] = draft.token
    return draft, preview


def prepare(catalog, req):
    alternative = None
    kind = req["kind"]
    payload = req["payload"]
    require(isinstance(payload, dict))
    if kind == "settings":
        path = catalog.profile / "app_config.json"
        before = contents(path)
        after, changes = configure(catalog, payload, req.get("identity"))
        affected = (
            {key(r) for r in catalog.rows}
            if any(
                x in changes
                for x in (
                    "Servidor SSH",
                    "Agente SSH",
                    "Bastiões por grupo",
                    "Alterar chave privada",
                    "Remover chave configurada",
                )
            )
            else set()
        )
    else:
        scope = payload.get("scope", "shared")
        require(scope in ("shared", "local") and (kind != "pull" or scope == "shared"))
        path = csv_path(catalog, scope)
        before = contents(path)
        body = before if before is not None else CSV_HEADER_LINE.encode()
        _, old = parse(body, False)
        if "alternative" in payload:
            require(kind == "edit" and scope == "local" and isinstance(payload.get("target"), dict))
            value = payload["alternative"]
            require(
                isinstance(value, str)
                and value.isascii()
                and value.isdecimal()
                and len(value) <= 5
                and 1024 <= int(value) <= 65535,
                "invalid_row",
            )
            alternative = int(value)
            target = key(payload["target"])
            original = next(
                (r for r in catalog.rows if key(r) == target and not r["invalid"]), None
            )
            require(original is not None, "stale")
            live, _ = observe([original], configured=catalog.rows)
            require(live[0]["state"] == "conflict", "stale")
            require_available(catalog, alternative)
            action = "edit" if target in old else "add"
            after = edit(
                body,
                action,
                {"target": original, "row": dict(original, local_port=str(alternative))},
            )
        elif kind == "document":
            require(isinstance(payload["text"], str))
            text = payload["text"].replace("\r\n", "\n")
            if b"\r\n" in body:
                text = text.replace("\n", "\r\n")
            after = text.encode("utf-8-sig" if body.startswith(b"\xef\xbb\xbf") else "utf-8")
        elif kind in ("add", "edit", "remove"):
            after = edit(body, kind, payload)
        else:
            after = replacement(kind, catalog, payload, path)
        _, new = parse(after)
        require(new or kind in ("remove", "restore"), "invalid_row")
        changes = compare(old, new)
        if alternative is not None:
            changes = [
                f"{' / '.join(target)}. Porta local de {original['local_port']} para {alternative}",
                "Apenas neste computador. O destino e o CSV partilhado mantêm-se.",
            ]
        affected = {
            k
            for k in old.keys() | new.keys()
            if k not in old or k not in new or old[k][1] != new[k][1]
        }
    require(len(after) <= MAX, "limit")
    require(before != after, "unchanged")
    return Draft(
        path, before, after, secrets.token_hex(16), catalog.revision, affected, changes, alternative
    )


class Reconnect:
    """Only reconnect services started here, while this profile stays unchanged."""

    def __init__(self):
        self.pending = {}

    def track(self, op, target, action, enabled, token=None):
        if op in ("down", "restart") or not enabled:
            self.pending.pop(target, None)
        if enabled and action == "started" and token:
            self.pending[target] = (monotonic() + 2, 0, token)

    def tick(self, catalog):
        from tnlx import sessions

        if not self.pending:
            return []
        rows, _ = observe(catalog.rows, catalog.source)
        events = []
        for row, source in zip(rows, catalog.rows, strict=True):
            target = key(row)
            if target not in self.pending:
                continue
            due, attempts, token = self.pending[target]
            if (
                sessions.read(source).get("token") != token
                or row.get("external")
                or row["state"] not in ("up", "down")
            ):
                self.pending.pop(target)
                continue
            if row["state"] == "up":
                if not row.get("starting") and not row.get("unverified"):
                    self.pending[target] = (monotonic() + 2, 0, token)
                continue
            if monotonic() < due:
                continue
            if attempts >= 5:
                self.pending.pop(target)
                events.append(" / ".join(target) + ". Limite de reconexões atingido")
                continue
            action, reason = operate("up", catalog, source, None, retry=token)
            if action in ("noop", "skipped") or (action == "failed" and reason != "ssh"):
                self.pending.pop(target)
                status = (
                    "interrompida. Verifica o acesso SSH." if action == "failed" else "cancelada"
                )
            else:
                self.pending[target] = (monotonic() + min(4 * 2**attempts, 60), attempts + 1, token)
                status = "solicitada" if action == "started" else "sem ligação"
            events.append(" / ".join(target) + ". Reconexão " + status)
            break
        return events


def initialize(profile):
    from tnlx.app_config import read_profile

    require(not read_profile(profile / "app_config.json", strict=True)["csv_path"], "profile")
    profile.mkdir(parents=True, exist_ok=True)
    with (profile / "tuneis.csv").open("xb") as stream:
        stream.write(CSV_HEADER_LINE.encode())


def apex(req):
    from tnlx import apex_lint, apex_report

    paths = req["paths"]
    require(isinstance(paths, list) and 1 <= len(paths) <= 32)
    for name in paths:
        path = Path(name)
        require(path.is_absolute() and path.is_file() and path.suffix.lower() == ".json")
    report = apex_lint.lint_files(paths)
    if req.get("html"):
        return dict(text=apex_report.render_html(report["individual"], report["cross"]))
    return dict(text=apex_lint.format_text_cross(report))
