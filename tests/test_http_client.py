from __future__ import annotations

import socket
from io import BytesIO

import pytest
import requests
from requests.adapters import HTTPAdapter
from urllib3 import HTTPResponse

from pulse import http_client

ADDRESSES = {
    "public.example": ["93.184.215.14"],
    "internal.example": ["10.0.0.5"],
    "mixed.example": ["93.184.215.14", "127.0.0.1"],
    "metadata.example": ["169.254.169.254"],
}


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host not in ADDRESSES:
            raise socket.gaierror("unknown host")
        return [(None, None, None, "", (ip, 0)) for ip in ADDRESSES[host]]

    monkeypatch.setattr(http_client.socket, "getaddrinfo", fake_getaddrinfo)


@pytest.fixture
def sent(monkeypatch):
    urls = []

    def fake_send(self, request, **kwargs):
        urls.append(request.url)
        response = requests.Response()
        response.request = request
        response.url = request.url
        response.raw = HTTPResponse(body=BytesIO(), preload_content=False)
        response.status_code = 200
        if "?to=" in request.url:
            response.status_code = 302
            response.headers["Location"] = request.url.split("?to=")[1]
        return response

    monkeypatch.setattr(HTTPAdapter, "send", fake_send)
    return urls


def test_public_address_is_requested(sent):
    assert http_client.get("https://public.example/health").status_code == 200
    assert sent == ["https://public.example/health"]


@pytest.mark.parametrize(
    "host", ["internal.example", "mixed.example", "metadata.example"]
)
def test_name_resolving_to_internal_address_is_blocked(sent, host):
    with pytest.raises(requests.exceptions.InvalidURL):
        http_client.get(f"https://{host}/")
    assert sent == []


def test_redirect_to_public_address_is_followed(sent):
    r = http_client.get("https://public.example/?to=http://public.example/next")
    assert r.status_code == 200
    assert len(sent) == 2


def test_redirect_to_internal_address_is_blocked(sent):
    with pytest.raises(requests.exceptions.InvalidURL):
        http_client.get("https://public.example/?to=http://internal.example/")
    assert len(sent) == 1


def test_unknown_host_is_a_connection_error(sent):
    with pytest.raises(requests.exceptions.ConnectionError):
        http_client.get("https://missing.example/")
    assert sent == []
