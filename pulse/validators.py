"""
Input validation and SSRF protection.

All functions are pure (no side effects).
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from pulse.config import BLOCKED_HOSTS, MAX_NAME_LENGTH, MAX_URL_LENGTH


def is_public_ip(address: str) -> bool:
    """Check whether the IP address is reachable only over the public internet."""
    ip = ipaddress.ip_address(address)
    return ip.is_global and not ip.is_multicast


def is_safe_url(url: str) -> bool:
    """
    Guard against SSRF — block internal, loopback, and metadata URLs.

    Domain names are not resolved here; ``http_client`` checks the resolved
    addresses before every request.

    Rejects:
    - Missing or empty hostname
    - Hostnames listed in ``config.BLOCKED_HOSTS``
    - Non-public IPs, including shorthand notations such as ``127.1``

    Args:
        url: URL string to validate.

    Returns:
        ``True`` if the URL is safe to request externally.
    """
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname

        if not hostname:
            return False

        if hostname.rstrip(".") in BLOCKED_HOSTS:
            return False

        if ":" in hostname:
            return is_public_ip(hostname)

        try:
            return is_public_ip(socket.inet_ntoa(socket.inet_aton(hostname)))
        except OSError:
            return True  # Hostname is a domain name — not an IP, that's fine

    except Exception:
        return False


def validate_service_payload(
    name: str,
    url: str,
    frontend_url: str | None,
) -> str | None:
    """
    Validate fields for adding a new service.

    Args:
        name:         Service display name.
        url:          Health-check URL.
        frontend_url: Optional frontend URL (``None`` = not provided).

    Returns:
        An error message string if validation fails, ``None`` if all OK.
    """
    if not name or not url:
        return "Both 'name' and 'url' are required."

    if len(name) > MAX_NAME_LENGTH:
        return f"Name must be at most {MAX_NAME_LENGTH} characters."

    if len(url) > MAX_URL_LENGTH:
        return f"URL must be at most {MAX_URL_LENGTH} characters."

    if not url.startswith(("http://", "https://")):
        return "URL must start with http:// or https://"

    if not is_safe_url(url):
        return "URL points to a blocked or internal address."

    if frontend_url:
        if not frontend_url.startswith(("http://", "https://")):
            return "Frontend URL must start with http:// or https://"
        if len(frontend_url) > MAX_URL_LENGTH:
            return f"Frontend URL must be at most {MAX_URL_LENGTH} characters."

    return None
