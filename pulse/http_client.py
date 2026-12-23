"""
Outgoing HTTP requests with SSRF protection.
"""

from __future__ import annotations

import socket
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter

from pulse.config import REQUEST_TIMEOUT
from pulse.validators import is_public_ip

_HEADERS = {
    "User-Agent": "ShelltyPulse/1.0",
    "Accept": "application/json, text/html, */*",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
}


def _resolve(url: str) -> list[str]:
    try:
        addresses = socket.getaddrinfo(urlsplit(url).hostname, None)
    except (OSError, UnicodeError) as exc:
        raise requests.exceptions.ConnectionError(exc) from exc
    return [str(sockaddr[0]) for *_, sockaddr in addresses]


class _PublicOnlyAdapter(HTTPAdapter):
    """Refuse non-public targets, including those reached through redirects."""

    def send(self, request, *args, **kwargs):
        if not all(is_public_ip(address) for address in _resolve(request.url)):
            raise requests.exceptions.InvalidURL("blocked or internal address")
        return super().send(request, *args, **kwargs)


def get(url: str) -> requests.Response:
    """Send a GET request, following redirects to public addresses only."""
    with requests.Session() as session:
        session.mount("http://", _PublicOnlyAdapter())
        session.mount("https://", _PublicOnlyAdapter())
        return session.get(url, timeout=REQUEST_TIMEOUT, headers=_HEADERS)
