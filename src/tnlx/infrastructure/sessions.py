"""Per-user coordination for detached, single-forward OpenSSH processes."""

import errno
import hashlib
import json
import os
import secrets
import socket
import time
from contextlib import contextmanager
from pathlib import Path

import psutil

from tnlx import state
from tnlx.constants import _user_data_dir
from tnlx.infrastructure import audit

ROOT = _user_data_dir() / "sessions"


def identity(proc):
    return proc.pid, proc.create_time(), proc.username()


def digest(values):
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def target(source, row):
    return digest(
        [
            os.path.normcase(str(Path(source).resolve())),
            row["group"],
            row["service"],
            int(row["local_port"]),
            row["remote_ip"],
            int(row["remote_port"]),
        ]
    )


def path_for(row):
    port = int(row["local_port"])
    if not 1 <= port <= 65535:
        raise ValueError("port")
    return ROOT / f"{port}.json"


@contextmanager
def locked(row):
    """The OS releases the per-port lock even if a client crashes."""
    path = path_for(row)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield path


def read(row):
    path = path_for(row)
    try:
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def save(path, data):
    temp = path.with_suffix("." + secrets.token_hex(10) + ".tmp")
    try:
        with temp.open("x", encoding="utf-8") as file:
            json.dump(data, file)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def owned(proc, data, source, row):
    if data.get("target") != target(source, row) or data.get("instance") != list(identity(proc)):
        return False
    argv = proc.cmdline()
    return (
        proc.username() == psutil.Process().username()
        and proc.name().lower() in ("ssh", "ssh.exe")
        and len(state.parse_ssh_forward_args(argv)) == 1
        and data.get("command") == digest(argv[1:])
        and proc.is_running()
    )


def describe(proc, source, row):
    data = read(row)
    if not owned(proc, data, source, row):
        return {"external": True}
    try:
        connections = getattr(proc, "net_connections", None) or proc.connections
        listening = any(
            c.status == psutil.CONN_LISTEN and c.laddr.port == int(row["local_port"])
            for c in connections(kind="tcp")
        )
    except (psutil.Error, OSError, NotImplementedError):
        return {"unverified": True}
    if listening:
        return {}
    return {"starting": True} if time.time() - proc.create_time() < 12 else {"unverified": True}


def port_busy(port):
    """Test loopback availability without connecting to any service."""
    addresses = [(socket.AF_INET, "127.0.0.1")]
    if socket.has_ipv6:
        addresses.append((socket.AF_INET6, "::1"))
    for family, address in addresses:
        try:
            with socket.socket(family, socket.SOCK_STREAM) as probe:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                probe.bind((address, port))
        except OSError as exc:
            if family == socket.AF_INET6 and exc.errno in (errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT):
                continue
            return True
    return False


@audit.lifecycle("tunnel.start")
def start(tunnel, source, row, *, retry=None, remember=None):
    """Commit launch intent before spawning. A retry must still own that intent."""
    try:
        with locked(row) as path:
            data = read(row)
            target_id = target(source, row)
            if retry is not None and (
                data.get("token") != retry or data.get("target") != target_id
            ):
                return False, "cancelled", None
            if port_busy(int(row["local_port"])) or any(
                int(r["local_port"]) == int(row["local_port"]) for r in state.list_running_tunnels()
            ):
                return False, "conflict", None
            token = retry or secrets.token_hex(16)
            data = {"target": target_id, "token": token}
            save(path, data)
            ok, err, pid = tunnel.start_detached()
            if ok:
                try:
                    proc = psutil.Process(pid)
                    argv = proc.cmdline()
                    if (
                        argv[1:] == tunnel._build_ssh_cmd()[0][1:]
                        and len(state.parse_ssh_forward_args(argv)) == 1
                    ):
                        data.update(instance=list(identity(proc)), command=digest(argv[1:]))
                        save(path, data)
                except (psutil.Error, OSError):
                    # An unverifiable process stays visible but cannot be stopped.
                    pass
                if remember is not None:
                    remember(token)
            return ok, err, pid
    except (OSError, ValueError, psutil.Error):
        return False, "unavailable", None


@audit.lifecycle("tunnel.stop")
def stop(source, row, expected=None, *, require_instance=False):
    """Never adopt an observed PID, even if its command matches this profile."""
    try:
        with locked(row) as path:
            data = read(row)
            matches = data.get("target") == target(source, row)
            running = state.list_running_tunnels()
            live = state.match_against_config([row], running)[0]
            if live["state"] == "conflict":
                return "skipped", "conflict"
            if live["state"] == "down":
                if matches:
                    save(path, {})
                return "noop", "already_down"
            pid = live["pid"]
            if (
                not matches
                or not pid
                or (row.get("pid", pid) != pid)
                or sum(
                    1
                    for r in running
                    if r["pid"] == pid or int(r["local_port"]) == int(row["local_port"])
                )
                != 1
            ):
                return "skipped", "unsafe"
            proc = psutil.Process(pid)
            if (require_instance and identity(proc) != expected) or not owned(
                proc, data, source, row
            ):
                return "skipped", "unsafe"
            data.pop("token", None)
            save(path, data)
            proc.terminate()
            proc.wait(timeout=3)
            return "stopped", None
    except (psutil.Error, OSError, ValueError):
        return "failed", "stop"


def stop_result(source, item):
    result = {k: item[k] for k in ("group", "service", "local_port")}
    if item["state"] in ("conflict", "invalid"):
        return dict(result, action="skipped", reason=item["state"], holder_pid=item["pid"])
    action, reason = stop(source, item)
    result["action"] = action
    if reason:
        result["reason"] = reason
    if action == "failed":
        result["error"] = "could_not_stop"
    if item["pid"] and action in ("failed", "stopped"):
        result["pid"] = item["pid"]
    return result
