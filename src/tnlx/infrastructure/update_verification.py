"""Validate the existing signed portable release format."""

import hashlib
import io
import re
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC = "709fa5f415ce59ade5af7d3e60e982ac03e24e9e6353443d42bdfbcd42ba90dc"


def verify_manifest(record, public_key):
    match = re.fullmatch(
        rb"tnlx-v1 ([0-9]{1,6}[.][0-9]{1,6}[.][0-9]{1,6}) ([0-9a-f]{64}) ([0-9a-f]{128})",
        record,
    )
    if not match:
        raise ValueError("manifest")
    version, digest, signature = (field.decode() for field in match.groups())
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key)).verify(
        bytes.fromhex(signature), record.rsplit(b" ", 1)[0]
    )
    return version, digest


def require_archive(body, digest):
    if hashlib.sha256(body).hexdigest() != digest:
        raise ValueError("digest")
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        if not {"__main__.py", "ui/index.html"} <= set(archive.namelist()) or archive.testzip():
            raise ValueError("archive")
