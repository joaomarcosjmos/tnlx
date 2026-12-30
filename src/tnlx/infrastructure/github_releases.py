"""Access the stable GitHub release feed for portable updates."""

import json
import re
from .https_io import open_https

ROOT = "https://github.com/joaomarcosjmos/tnlx/releases/"


def download(url, limit):
    with open_https(url, timeout=4) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("https")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("size")
        return data


def stable_manifest(fetch, root):
    return fetch(root + "latest/download/tnlx.sig", 512)


def stable_archive(fetch, root, version, limit):
    return fetch(root + "download/v" + version + "/tnlx-local.pyz", limit)


def stable_tag():
    """Read the latest stable version for the native update notice."""
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    url = "https://api.github.com/repos/joaomarcosjmos/tnlx/releases/latest"
    try:
        with urlopen(
            Request(url, headers={"Accept": "application/vnd.github+json"}), timeout=6
        ) as response:
            data = json.loads(response.read(256 * 1024))
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    tag = data.get("tag_name", "") if isinstance(data, dict) else ""
    if not isinstance(tag, str) or not re.fullmatch(r"v?[0-9]{1,6}(?:[.][0-9]{1,6}){2}", tag):
        raise ValueError("tag")
    return tag.removeprefix("v")
