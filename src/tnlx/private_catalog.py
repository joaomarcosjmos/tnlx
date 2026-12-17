"""Opt-in subscriptions to signed snapshots in a locally synced folder."""
import base64
import csv
import hashlib
import json
import secrets
import os
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from tnlx.desktop_catalog import RequestError, read_catalog
from tnlx.desktop_management import FIELDS, MAX, PT, atomic, initialize, line_for, merge_preview, require


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signed(data, version, key):
    require(0 < len(data) <= MAX // 2 and 0 < version <= 2**53 - 1)
    clean = []
    for line in data.decode("utf-8-sig").splitlines():
        if line.lstrip().startswith("#") or not line.strip():
            continue
        row = next(csv.reader([line], delimiter=";", strict=True))
        if tuple(x.strip().lower() for x in row) in (PT, FIELDS):
            continue
        require(all(len(x) <= 255 for x in row), "invalid_row")
        clean.append(line_for(row, "\n"))
    data = "".join(clean).encode()
    require(0 < len(clean) <= 1000 and len(data) <= MAX // 2, "catalog_size")
    body = b"TN-LX-CATALOG-1\n" + version.to_bytes(8, "big") + data
    return key.public_key().public_bytes_raw() + key.sign(body) + body


def read(folder):
    path = folder / "catalogo.tnlx"
    try:
        require(path.is_file() and not path.is_symlink(), "sync_missing")
        with path.open("rb") as stream:
            raw = stream.read(MAX // 2 + 121)
        public, signature, body = raw[:32], raw[32:96], raw[96:]
        Ed25519PublicKey.from_public_bytes(public).verify(signature, body)
        prefix = b"TN-LX-CATALOG-1\n"
        require(body.startswith(prefix), "sync_signature")
        version = int.from_bytes(body[len(prefix):len(prefix)+8], "big")
        data = body[len(prefix)+8:]
        require(0 < version <= 2**53 - 1 and 0 < len(data) <= MAX // 2, "sync_signature")
        return version, digest(public), digest(raw), base64.b64encode(data).decode()
    except OSError:
        raise RequestError("sync_missing") from None
    except (ValueError, InvalidSignature):
        raise RequestError("sync_signature") from None


def windows_folders():
    import winreg

    locations = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\OneDrive\Accounts") as accounts:
            for index in range(winreg.QueryInfoKey(accounts)[0]):
                try:
                    with winreg.OpenKey(accounts, winreg.EnumKey(accounts, index)) as account:
                        locations.append(winreg.QueryValueEx(account, "UserFolder")[0])
                except OSError:
                    continue
    except OSError:
        pass
    return locations


def drive_roots(platform, home, env, registered):
    candidates = []
    if platform == "win32":
        candidates.extend(env.get(k) for k in ("OneDriveCommercial", "OneDriveConsumer", "OneDrive"))
        candidates.extend(registered)
    elif platform != "darwin":
        return []
    bases = [home]
    if platform == "darwin":
        bases.insert(0, home / "Library" / "CloudStorage")
    for base in bases:
        try:
            candidates.extend(p for p in base.iterdir()
                              if p.name.casefold() == "onedrive" or
                              p.name.casefold().startswith(("onedrive-", "onedrive - ")))
        except OSError:
            continue
    roots = []
    for value in candidates:
        try:
            if not value or not Path(value).is_absolute():
                continue
            root = Path(value).resolve(strict=True)
            if root.is_dir() and root not in roots:
                roots.append(root)
        except (OSError, RuntimeError, ValueError):
            continue
    return roots


def synced_folders(roots):
    """Only inspect well-known locations and first-level shared shortcuts."""
    seen = set()
    for root in roots:
        folders = [root, root / "TN-LX" / "Catalogos", root / "Catalogos"]
        try:
            for path in root.iterdir():
                name = path.name.casefold()
                if name.endswith((" - catalogos", " - catálogos")) or name == "catálogos":
                    folders.append(path)
                elif name.endswith(" - tn-lx"):
                    folders.append(path / "Catalogos")
        except OSError:
            pass
        for path in folders:
            try:
                folder = path.resolve(strict=True)
                if folder in seen or not folder.is_relative_to(root):
                    continue
                file = folder / "catalogo.tnlx"
                if file.is_symlink() or not file.is_file():
                    continue
                seen.add(folder)
                yield folder, str(folder.relative_to(root.parent))
            except (OSError, RuntimeError):
                continue


class Subscription:
    def __init__(self, root):
        self.root = root
        self.offers = {}
        self.choice = self.pending = None

    def discover(self, cat, roots=None):
        if self.path(cat).exists():
            return []
        if roots is None:
            registered = windows_folders() if sys.platform == "win32" else []
            roots = drive_roots(sys.platform, Path.home(), os.environ, registered)
        offers = {}
        previous = {(rev, folder, stamp): token
                    for token, (rev, folder, stamp, _) in self.offers.items()}
        for folder, label in synced_folders(roots):
            try:
                version, fingerprint, stamp, content = read(folder)
                _, preview = merge_preview(cat, {"content": content}, allow_missing=True)
            except (RequestError, ValueError, OSError):
                continue
            token = previous.get((cat.revision, folder, stamp)) or secrets.token_hex(16)
            preview.update(token=token, label=label, version=version, fingerprint=fingerprint)
            offers[token] = (cat.revision, folder, stamp, preview)
        self.offers = offers
        return [entry[3] for entry in offers.values()]

    def setup(self, cat, token):
        offer = self.offers.get(token)
        require(offer and offer[0] == cat.revision, "stale")
        _, folder, expected, preview = offer
        path = self.path(cat)
        require(not path.exists(), "stale")
        version, fingerprint, stamp, content = read(folder)
        require(stamp == expected, "stale")
        missing = not cat.source.exists()
        draft, current = merge_preview(cat, {"content": content}, allow_missing=missing)
        require(current["changes"] == preview["changes"], "stale")
        state = dict(folder=str(folder), fingerprint=fingerprint, version=version, stamp=stamp,
                     applied=stamp)
        encoded = json.dumps(state).encode()
        # Claim only an unconfigured profile. Never replace another session's choice.
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with path.open("xb") as stream:
            try:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            except OSError:
                stream.close()
                path.unlink(missing_ok=True)
                raise
        try:
            if missing:
                require(cat.source == cat.profile / "tuneis.csv" and not cat.overlay, "stale")
                initialize(cat.profile)
                cat = read_catalog(cat.profile, None)
                draft, current = merge_preview(cat, {"content": content})
                require(current["changes"] == preview["changes"], "stale")
            if draft:
                draft.commit(cat, draft.token)
        except Exception:
            if path.exists() and path.read_bytes() == encoded:
                path.unlink()
            raise
        self.offers = {}
        self.pending = self.choice = None

    def path(self, cat):
        identity = json.dumps([str(cat.profile), str(cat.source)]).encode()
        return self.root / (digest(identity) + ".json")

    def pick(self, cat, folder):
        version, fingerprint, stamp, content = read(folder)
        merge_preview(cat, {"content": content})
        token = secrets.token_hex(16)
        self.choice = (cat.revision, folder, stamp, token)
        return dict(candidate=True, fingerprint=fingerprint, version=version, token=token)

    def run(self, cat, action, token=None):
        path = self.path(cat)
        if action == "disconnect":
            path.unlink(missing_ok=True)
            self.choice = self.pending = None
            return dict(connected=False)
        require(action in ("status", "connect", "apply", "check"))
        if action == "connect":
            require(self.choice and self.choice[0] == cat.revision and self.choice[3] == token, "stale")
            _, folder, expected, _ = self.choice
            self.choice = None
            require(not path.exists(), "stale")
            version, fingerprint, stamp, content = read(folder)
            require(expected == stamp, "stale")
            state = dict(folder=str(folder), fingerprint=fingerprint, version=0)
        else:
            if not path.exists():
                require(action != "apply", "stale")
                return dict(connected=False)
            state = json.loads(path.read_bytes())
            version, fingerprint, stamp, content = read(Path(state["folder"]))
            require(fingerprint == state["fingerprint"], "sync_signature")
            require(version > state["version"] or
                    (version == state["version"] and stamp == state["stamp"]), "sync_version")
        result = dict(connected=True, version=version, fingerprint=fingerprint)
        identity = (path, stamp, cat.revision)
        if action == "apply":
            require(self.pending and self.pending[0] == identity and state["stamp"] == stamp, "stale")
            require(self.pending[2].get("token") == token, "stale")
            draft = self.pending[1]
            self.pending = None
            require(draft is not None, "stale")
            draft.commit(cat, token)
            state["applied"] = stamp
            try:
                atomic(path, json.dumps(state).encode())
            except OSError:
                # The overlay has already been saved. A rescan will deduplicate it.
                result["rescan"] = True
            return result
        if action == "status" and state.get("applied") == stamp:
            return result
        if action == "status" and self.pending and self.pending[0] == identity and state["version"] == version:
            return self.pending[2]
        draft, preview = merge_preview(cat, {"content": content})
        if version > state["version"]:
            state.update(version=version, stamp=stamp)
            atomic(path, json.dumps(state).encode())
        result.update(preview)
        self.pending = (identity, draft, result)
        return result


if __name__ == "__main__":
    import argparse
    import sys
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    parser = argparse.ArgumentParser(description="Assinar catálogo com chave privada em base64 na entrada padrão")
    parser.add_argument("csv", type=Path)
    parser.add_argument("version", type=int)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(sys.stdin.buffer.readline().strip(), validate=True))
    target = args.folder / "catalogo.tnlx"
    if target.exists():
        previous, fingerprint, _, _ = read(args.folder)
        require(fingerprint == digest(key.public_key().public_bytes_raw()) and args.version > previous)
    atomic(target, signed(args.csv.read_bytes(), args.version, key))
    print("SHA-256", digest(key.public_key().public_bytes_raw()))
