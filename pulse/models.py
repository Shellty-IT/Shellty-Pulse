"""
Service data model and overall status calculation.

All functions operate only on the data passed in.
"""

from __future__ import annotations

import uuid


def create_service(
    name: str,
    url: str,
    frontend_url: str | None = None,
) -> dict:
    """Create a new service record with default values."""
    return {
        "id": str(uuid.uuid4()),
        "name": name,
        "url": url,
        "frontend_url": frontend_url,
        "status": "unknown",
        "response_time_ms": None,
        "last_check": None,
        "total_checks": 0,
        "successful_checks": 0,
        "uptime_percent": None,
        "enabled": True,
    }


def set_enabled(service: dict, enabled: bool) -> None:
    """Switch a service on or off and reset its last measured result."""
    service["enabled"] = enabled
    service["status"] = "unknown" if enabled else "disabled"
    service["response_time_ms"] = None


def determine_status(elapsed_seconds: float, success: bool) -> str:
    """Determine service status based on response time."""
    if not success:
        return "down"
    if elapsed_seconds < 1.0:
        return "operational"
    if elapsed_seconds <= 3.0:
        return "degraded"
    return "slow"


def get_overall_status(services: list[dict], check_running: bool) -> str:
    """Return the worst status among enabled services."""
    if check_running:
        return "checking"

    statuses = {svc["status"] for svc in services if svc["enabled"]}
    for status in ("down", "slow", "degraded", "operational"):
        if status in statuses:
            return status
    return "unknown"
