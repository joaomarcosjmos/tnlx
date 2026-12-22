"""Encoding and verification for the existing signed catalog format."""

import base64
import csv
import hashlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from tnlx.domain.catalog import FIELDS, PT
from tnlx.domain.errors import RequestError, require
from tnlx.infrastructure.csv_catalog import line_for
from tnlx.infrastructure.local_files import MAX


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
