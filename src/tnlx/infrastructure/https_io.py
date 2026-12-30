"""HTTPS-only retrieval for server-provided content and webhook requests."""

from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


def valid_https_url(url: str | None) -> bool:
    if not isinstance(url, str) or any(c.isspace() or c in "\\\x7f" or ord(c) < 32 for c in url):
        return False
    try:
        parts = urlsplit(url)
        return bool(
            parts.scheme == "https"
            and parts.hostname
            and parts.username is None
            and parts.password is None
            and not parts.fragment
            and (parts.port is None or 0 < parts.port <= 65535)
        )
    except ValueError:
        return False


class _HttpsRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.get_method() != "GET" or not valid_https_url(newurl):
            raise URLError("redirect refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_https(request, *, timeout):
    url = request if isinstance(request, str) else request.full_url
    if not valid_https_url(url):
        raise URLError("A valid HTTPS URL is required")
    return build_opener(_HttpsRedirect()).open(request, timeout=timeout)
