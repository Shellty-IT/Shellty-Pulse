"""
Configuration — all constants and environment variables in one place.

Never import from other pulse modules here (avoid circular imports).
"""

from __future__ import annotations

import os


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in ("1", "true")


# ── Application metadata ────────────────────────────────────────────────────
VERSION = "1.0.0"

# ── Runtime settings from environment ───────────────────────────────────────
PORT = int(os.environ.get("PORT", 5000))
REQUEST_TIMEOUT = int(os.environ.get("REQUEST_TIMEOUT", 90))
MAX_SERVICES = int(os.environ.get("MAX_SERVICES", 50))
PING_INTERVAL_DEFAULT = int(os.environ.get("PING_INTERVAL", 720))
SERVICES_JSON = os.environ.get("SERVICES", "[]")
DATA_DIR: str = os.environ.get("DATA_DIR", "/data")
TESTING = _env_flag("TESTING")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "").strip()

# ── Scheduler control ───────────────────────────────────────────────────────
DISABLE_SCHEDULER = _env_flag("DISABLE_SCHEDULER")
AUTO_PING_ENABLED_DEFAULT = _env_flag("AUTO_PING_ENABLED")

# ── Input length limits ──────────────────────────────────────────────────────
MAX_NAME_LENGTH = 100
MAX_URL_LENGTH = 2048

# ── Available ping intervals: seconds → human label ─────────────────────────
AVAILABLE_INTERVALS: dict[int, str] = {
    600: "10 min",
    720: "12 min",
    900: "15 min",
    1800: "30 min",
    3600: "1 hour",
    86400: "24 hours",
    172800: "48 hours",
}

# ── SSRF protection — blocked hostnames ─────────────────────────────────────
BLOCKED_HOSTS: frozenset[str] = frozenset(
    {
        "localhost",
        "127.0.0.1",
        "0.0.0.0",
        "169.254.169.254",
        "metadata.google.internal",
    }
)

# ── Business Hours defaults ──────────────────────────────────────────────────
BUSINESS_HOURS_ENABLED_DEFAULT = _env_flag("BUSINESS_HOURS_ENABLED")
BUSINESS_HOURS_START_DEFAULT: int = int(os.environ.get("BUSINESS_HOURS_START", 8))
BUSINESS_HOURS_END_DEFAULT: int = int(os.environ.get("BUSINESS_HOURS_END", 20))
BUSINESS_HOURS_TIMEZONE: str = os.environ.get(
    "BUSINESS_HOURS_TIMEZONE", "Europe/Warsaw"
)
