"""On-demand local browser host for the compiled Desktop UI."""

import argparse
import json
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import Future
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from tnlx.constants import DATA_DIR, _user_data_dir
from tnlx.desktop_bridge import LIMIT, Session
from tnlx.application.catalog import RequestError

LANGUAGE_FILE = _user_data_dir() / ".desktop-language"
LANGUAGES = ("auto", "en-US", "pt-PT", "pt-BR", "es-ES")
TOUR_MARKER = _user_data_dir() / ".desktop-tour-v1"

TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}


def assets():
    archive = Path(sys.argv[0])
    if archive.suffix == ".pyz":
        with ZipFile(archive) as source:
            return {
                name[3:]: source.read(name)
                for name in source.namelist()
                if name.startswith("ui/") and Path(name).suffix in TYPES
            }
    folder = Path(__file__).resolve().parents[2] / "desktop" / "dist"
    return {
        f.relative_to(folder).as_posix(): f.read_bytes()
        for f in folder.rglob("*")
        if f.is_file() and f.suffix in TYPES
    }


MAC_PICKER = """
function run(args) {
  const app = Application.currentApplication();
  app.includeStandardAdditions = true;
  const kind = args[0];
  try {
    let path;
    if (kind === "json") {
      const selection = app.chooseFile({ofType: ["json"], multipleSelectionsAllowed: true});
      return JSON.stringify(selection.map(p => p.toString()));
    }
    if (kind === "profile") path = app.chooseFolder({});
    if (kind === "csv") path = app.chooseFile({ofType: ["csv"]});
    if (kind === "key") path = app.chooseFile({withPrompt: "Choose SSH private key"});
    if (kind === "md" || kind === "html") {
      path = app.chooseFileName({defaultName: kind === "md" ? "SKILL.md" : "apex.html"});
    }
    return JSON.stringify([path.toString()]);
  } catch (e) {
    if (e.errorNumber === -128) return "[]";
    throw e;
  }
}
"""


def mac_dialog(kind):
    if kind not in ("profile", "csv", "key", "json", "md", "html"):
        raise RequestError("invalid")
    try:
        picker = subprocess.run(
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", MAC_PICKER, kind],
            check=True,
            capture_output=True,
            encoding="utf-8",
        )
        paths = json.loads(picker.stdout)
        if not isinstance(paths, list) or not all(
            isinstance(path, str) and PurePosixPath(path).is_absolute() for path in paths
        ):
            raise ValueError("dialog")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise RequestError("dialog") from exc
    if kind == "json":
        return paths
    return paths[0] if paths else ""


def choose(kind):
    """Run all file dialogs on the main thread. Paths never come from the page."""
    if sys.platform == "darwin":
        return mac_dialog(kind)
    try:
        from tkinter import Tk, filedialog

        root = Tk()
    except Exception as exc:
        raise RequestError("dialog") from exc
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        if kind == "profile":
            return filedialog.askdirectory(parent=root, mustexist=True)
        if kind == "csv":
            return filedialog.askopenfilename(parent=root, filetypes=[("CSV", "*.csv")])
        if kind == "key":
            return filedialog.askopenfilename(parent=root, title="Choose SSH private key")
        if kind == "json":
            return filedialog.askopenfilenames(parent=root, filetypes=[("JSON", "*.json")])
        if kind in ("md", "html"):
            return filedialog.asksaveasfilename(
                parent=root,
                defaultextension="." + kind,
                initialfile="SKILL.md" if kind == "md" else "apex.html",
                filetypes=[(kind, "*." + kind)],
            )
        raise RequestError("invalid")
    finally:
        root.destroy()


def portable_updates():
    return (sys.platform in ("win32", "darwin")
            and os.getenv("TNLX_UPDATES") not in ("original", "offline")
            and str(getattr(__loader__, "archive", "")).endswith(".pyz"))


def cached_version():
    from tnlx.application import updates
    return updates.stage(updates.cache_dir(), None) if portable_updates() else None


CHECK_INTERVAL = 15 * 60
FOCUS_INTERVAL = 5 * 60


class LocalApp:
    def __init__(self, profile, files, *, assisted=False):
        self.subscription = None
        self.scan = None
        self.update_version = None
        self.updates_enabled = portable_updates()
        self.check_job = None
        # Older launchers do not provide this timestamp. Check once in the background.
        bootstrap = sys.modules.get("_tnlx_update") if self.updates_enabled else None
        self.last_check = getattr(bootstrap, "last_verified", None)
        self.next_check = self.last_check + CHECK_INTERVAL if self.last_check else None
        self.check_failed = False
        self.restart = False
        self.assisted = assisted
        self.engine = Session(profile)
        self.files = files
        self.done = threading.Event()
        self.requests = queue.Queue(maxsize=8)
        self.token = secrets.token_urlsafe(32)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.app = self
        self.address = self.server.server_address
        self.origin = f"http://127.0.0.1:{self.address[1]}"
        self.url = self.origin + "/#tnlx=" + self.token

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.server.server_close()

    def update_status(self):
        return dict(ok=True, enabled=self.updates_enabled, version=self.update_version,
                    lastCheck=self.last_check, nextCheck=self.next_check, failed=self.check_failed)

    def check_updates(self, reason, now):
        """Share a single background download across tabs, focus and manual checks."""
        if not self.updates_enabled:
            return self.update_status()
        if self.check_job and not self.check_job.done():
            return self.check_job
        if reason == "timer" and self.next_check and now < self.next_check:
            return self.update_status()
        if reason == "focus" and self.last_check is not None and 0 <= now - self.last_check < FOCUS_INTERVAL:
            return self.update_status()

        future = Future()
        self.check_job = future
        self.last_check = now
        self.next_check = now + CHECK_INTERVAL

        def check():
            from tnlx.application import updates
            try:
                self.update_version = updates.stage(updates.cache_dir(), updates.download, strict=True)
                self.check_failed = False
            except Exception:
                self.check_failed = True
                self.update_version = None
                with suppress(Exception):
                    self.update_version = cached_version()
            finally:
                future.set_result(self.update_status())

        threading.Thread(target=check, daemon=True).start()
        return future

    def run(self):
        # Serialize SSH, file writes and Tk calls. Browser asset reads remain concurrent.
        listener = threading.Thread(target=self.server.serve_forever, args=(0.1,), daemon=True)
        listener.start()
        deadline = time.monotonic() + 120
        try:
            while not self.done.is_set() and time.monotonic() < deadline:
                if self.updates_enabled and (not self.next_check or time.time() >= self.next_check):
                    self.check_updates("timer", int(time.time()))
                try:
                    body, future = self.requests.get(timeout=0.25)
                except queue.Empty:
                    continue
                try:
                    value = self.invoke(body["command"], body["args"])
                except RequestError as exc:
                    value = dict(ok=False, error=str(exc))
                except (KeyError, ValueError, TypeError):
                    value = dict(ok=False, error="invalid")
                except Exception:
                    value = dict(ok=False, error="unavailable")
                deadline = time.monotonic() + 300
                if isinstance(value, Future):
                    value.add_done_callback(lambda job, reply=future: reply.set_result(job.result()))
                else:
                    future.set_result(value)
        finally:
            self.done.set()
            self.server.shutdown()
            listener.join()

    def send(self, op, **args):
        result = self.engine.request(dict(v=1, id="local", op=op, **args))
        if self.assisted and "rows" in result:
            result["assisted"] = True
        return result

    def find_catalogs(self, cat):
        # Cloud file hydration must not block heartbeat or tunnel operations.
        if self.scan and not self.scan.done():
            if self.scan_revision != cat.revision:
                raise RequestError("stale")
            return self.scan
        future = Future()
        self.scan, self.scan_revision = future, cat.revision

        def search():
            try:
                offers = self.subscription.discover(cat)
                future.set_result(dict(ok=True, connected=False, offers=offers))
            except Exception:
                future.set_result(dict(ok=False, error="sync_missing"))

        threading.Thread(target=search, daemon=True).start()
        return future

    def invoke(self, command, args):
        if not isinstance(args, dict):
            raise RequestError("invalid")
        if command == "privateCatalog":
            from tnlx.application.catalog import read_catalog
            from tnlx.application.catalog_subscription import Subscription
            if self.subscription is None:
                self.subscription = Subscription(_user_data_dir() / "catalog-subscriptions")
            action = args["action"]
            fresh = (args.get("revision") == "" and self.engine.revision is None
                     and self.engine.selected is None and action in ("status", "setup"))
            cat = read_catalog(self.engine.profile, self.engine.selected, allow_missing=fresh)
            if fresh:
                if cat.cfg.get("csv_path") or cat.source.exists() or cat.overlay:
                    return dict(ok=True, connected=False) if action == "status" else dict(ok=False, error="stale")
            elif args.get("revision") != cat.revision or cat.revision != self.engine.revision:
                raise RequestError("stale")
            if action == "setup":
                self.subscription.setup(cat, args.get("token"))
                return dict(ok=True, connected=True, snapshot=self.send("snapshot"))
            if (action == "status" and args.get("discover") is True
                    and not self.subscription.path(cat).exists()):
                return self.find_catalogs(cat)
            if action == "pick":
                folder = choose("profile")
                if not folder:
                    raise RequestError("cancelled")
                return dict(ok=True, **self.subscription.pick(cat, Path(folder)))
            result = self.subscription.run(cat, action, args.get("token"))
            if action == "apply":
                result["snapshot"] = self.send("snapshot")
            return dict(ok=True, **result)
        if command == "updateStatus":
            reason = args.get("check")
            if reason in ("manual", "focus"):
                return self.check_updates(reason, int(time.time()))
            if self.check_job and not self.check_job.done():
                return self.check_job
            return self.update_status()
        if command == "restartUpdate":
            if (args.get("confirm") is not True or not self.update_version
                    or args.get("version") != self.update_version
                    or cached_version() != self.update_version):
                return dict(ok=False, error="unavailable")
            self.restart = True
            return dict(ok=True)
        if command == "language":
            if "language" not in args:
                try:
                    with LANGUAGE_FILE.open(encoding="ascii") as stream:
                        choice = stream.read(8)
                except (OSError, UnicodeError):
                    choice = "auto"
                return dict(ok=True, language=choice if choice in LANGUAGES else "auto")
            choice = args["language"]
            if choice not in LANGUAGES:
                return dict(ok=False, error="invalid")
            temporary = LANGUAGE_FILE.with_suffix("." + secrets.token_hex(8))
            try:
                LANGUAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
                with temporary.open("x", encoding="ascii") as stream:
                    stream.write(choice)
                temporary.replace(LANGUAGE_FILE)
            except OSError:
                with suppress(OSError):
                    temporary.unlink()
                return dict(ok=False, error="write")
            return dict(ok=True, language=choice)
        if command == "tour":
            # Browser storage is isolated by port. Keep this preference outside SSH profiles.
            if args.get("dismiss") is True and not TOUR_MARKER.exists():
                TOUR_MARKER.parent.mkdir(parents=True, exist_ok=True)
                TOUR_MARKER.touch(exist_ok=False)
            return dict(ok=True, seen=self.assisted or TOUR_MARKER.is_file())
        if command in ("heartbeat", "shutdown"):
            return dict(ok=True)
        if command == "snapshot":
            return (
                self.send("tick", revision=args["tick"])
                if "tick" in args
                else self.send("snapshot")
            )
        if command == "doctor":
            return self.send("doctor")
        if command == "open_tunnel":
            return self.send(
                "open_tunnel",
                revision=args["revision"],
                target=args["target"],
                instance=args["instance"],
                scheme=args["scheme"],
                path=args["path"],
            )
        if command == "operate" and args["op"] in ("up", "down", "check", "restart"):
            return self.send(args["op"], revision=args["revision"], targets=args["targets"])
        if command == "select_source" and args["kind"] in ("profile", "csv"):
            path = choose(args["kind"])
            return self.send("selectSource", kind=args["kind"], path=path) if path else None
        if command == "prepare":
            payload = args["payload"]
            if not isinstance(payload, dict):
                raise RequestError("invalid")
            identity = None
            if args["kind"] == "settings" and payload.pop("choose_identity", False):
                identity = choose("key")
                if not identity:
                    return None
            return self.send(
                "prepare",
                kind=args["kind"],
                payload=payload,
                revision=args["revision"],
                identity=identity,
            )
        if command == "commit":
            return self.send("commit", token=args["token"])
        if command == "tools":
            kind = args["kind"]
            if kind in ("initialize", "preferences", "document", "version", "releases"):
                return self.send(kind, revision=args["revision"], scope=args.get("scope"))
            if kind in ("apex", "report"):
                files = choose("json")
                if not files:
                    return None
                data = self.send("apex", paths=list(files), html=kind == "report")
                if kind == "apex":
                    return data
                ext = "html"
            elif kind == "export":
                data = self.send("export", revision=args["revision"])
                ext = "md"
            else:
                raise RequestError("invalid")
            if not data["ok"]:
                return data
            name = choose(ext)
            if not name:
                return None
            path = Path(name)
            if path.suffix != "." + ext or path.is_symlink():
                raise RequestError("write")
            path.write_text(data["text"], encoding="utf-8")
            return dict(ok=True)
        raise RequestError("invalid")


class Handler(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *args):
        pass

    def reply(self, status, data=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        try:
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            # The request may already have taken effect. Never replay it.
            self.close_connection = True

    def valid_host(self):
        return self.headers.get_all("Host") == [self.server.app.origin[7:]]

    def do_GET(self):
        if not self.valid_host():
            return self.reply(403)
        name = "index.html" if self.path == "/" else self.path[1:]
        if name not in self.server.app.files:
            return self.reply(404)
        self.reply(200, self.server.app.files[name], TYPES[Path(name).suffix])

    def do_POST(self):
        app = self.server.app
        # Consume bounded request bodies before closing even rejected connections.
        # Windows can otherwise reset the socket before its response is delivered.
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.reply(400)
        if not 0 < length < LIMIT:
            return self.reply(413)
        raw = self.rfile.read(length)
        if (
            self.path != "/invoke"
            or not self.valid_host()
            or self.headers.get_all("Origin") != [app.origin]
            or self.headers.get_content_type() != "application/json"
            or not secrets.compare_digest(
                self.headers.get("Authorization", "").encode(), ("Bearer " + app.token).encode()
            )
        ):
            return self.reply(403)
        try:
            body = json.loads(raw)
            if not isinstance(body, dict):
                return self.reply(400)
        except (ValueError, RecursionError):
            return self.reply(400)
        future = Future()
        try:
            app.requests.put_nowait((body, future))
        except queue.Full:
            return self.reply(429)
        result = future.result()
        data = json.dumps(result, ensure_ascii=False).encode()
        if len(data) >= LIMIT:
            data = b'{"ok":false,"error":"limit"}'
        # A daemon request thread can disappear as soon as the main loop exits.
        try:
            self.reply(200, data, "application/json")
            self.wfile.flush()
        finally:
            if body.get("command") in ("shutdown", "restartUpdate") and result == {"ok": True}:
                app.done.set()


def main():
    parser = argparse.ArgumentParser(description="TN-LX Desktop local")
    parser.add_argument(
        "--profile", type=Path, default=DATA_DIR, help="TN-LX configuration folder"
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Show the private session address without opening the browser",
    )
    parser.add_argument(
        "--assisted", action="store_true", help="Monitor tunnel status in assisted mode"
    )
    args = parser.parse_args()
    files = assets()
    if "index.html" not in files:
        parser.error("Build the interface with npm --prefix desktop run build.")
    with LocalApp(args.profile.expanduser().resolve(), files, assisted=args.assisted) as app:
        print("TN-LX Desktop local. Choose End session or press Ctrl+C to exit.", flush=True)
        if args.assisted:
            if not webbrowser.open(app.url):
                raise SystemExit(
                    "Could not open browser. Use the standard launcher to open the interface."
                )
            print("Local interface sent to browser.", flush=True)
        elif args.no_browser or not webbrowser.open(app.url):
            print("Private session address (do not share)", app.url, flush=True)
        with suppress(KeyboardInterrupt):
            app.run()
    if app.restart:
        # Keep the launcher environment and interpreter flags, including isolated mode.
        raise SystemExit(subprocess.call([sys.executable, *sys.orig_argv[1:]]))


if __name__ == "__main__":
    main()
