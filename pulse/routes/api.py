"""
REST API blueprint — all /api/* endpoints.
"""

from __future__ import annotations

import hmac
import logging
import threading

from flask import Blueprint, jsonify, request

from pulse import state
from pulse.checker import (
    check_all_services,
    check_service,
    is_check_running,
)
from pulse.config import (
    ADMIN_TOKEN,
    AVAILABLE_INTERVALS,
    BUSINESS_HOURS_TIMEZONE,
    MAX_SERVICES,
)
from pulse.models import create_service, get_overall_status, set_enabled
from pulse.persistence import save_state
from pulse.scheduler import reschedule_health_check
from pulse.validators import validate_service_payload

logger = logging.getLogger("shellty-pulse")
api_bp = Blueprint("api", __name__, url_prefix="/api")


def _error(message: str, status_code: int = 400):
    return jsonify({"error": message}), status_code


def _json_object() -> dict | None:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) and data else None


@api_bp.before_request
def require_admin_token():
    """Allow anonymous reads; every other method needs the administrator token."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None

    if not ADMIN_TOKEN:
        return _error("Changes are disabled — ADMIN_TOKEN is not configured.", 403)

    provided = request.headers.get("Authorization", "")
    if not hmac.compare_digest(provided.encode(), f"Bearer {ADMIN_TOKEN}".encode()):
        return _error("Valid administrator token required.", 401)
    return None


# ── GET /api/services ────────────────────────────────────────────────────────


@api_bp.get("/services")
def get_services():
    """List all monitored services with current status and meta."""
    with state.services_lock:
        services_data = [svc.copy() for svc in state.services]
        current_interval = state.ping_interval
        current_auto_ping = state.auto_ping_enabled
        current_last_check = state.last_check_time
        bh_enabled = state.business_hours_enabled
        bh_start = state.business_hours_start
        bh_end = state.business_hours_end

    check_running = is_check_running()
    return jsonify(
        {
            "services": services_data,
            "meta": {
                "overall_status": get_overall_status(services_data, check_running),
                "auto_ping_enabled": current_auto_ping,
                "ping_interval": current_interval,
                "last_check": current_last_check,
                "total_services": len(services_data),
                "check_running": check_running,
                "business_hours_enabled": bh_enabled,
                "business_hours_start": bh_start,
                "business_hours_end": bh_end,
                "business_hours_timezone": BUSINESS_HOURS_TIMEZONE,
            },
        }
    )


# ── POST /api/services ───────────────────────────────────────────────────────


@api_bp.post("/services")
def add_service_route():
    """Add a new service to monitor."""
    data = _json_object()
    if data is None:
        return _error("Request body must be valid JSON.")

    fields = [data.get(key) or "" for key in ("name", "url", "frontend_url")]
    if not all(isinstance(field, str) for field in fields):
        return _error("'name', 'url' and 'frontend_url' must be strings.")

    name, url, frontend_url = (field.strip() for field in fields)
    frontend_url = frontend_url or None

    error = validate_service_payload(name, url, frontend_url)
    if error:
        return _error(error)

    svc = create_service(name, url, frontend_url)

    with state.services_lock:
        if len(state.services) >= MAX_SERVICES:
            return _error(f"Maximum {MAX_SERVICES} services allowed.")
        state.services.append(svc)

    logger.info("Added service: %s → %s (id: %s)", name, url, svc["id"])
    return jsonify(svc), 201


# ── DELETE /api/services/<id> ────────────────────────────────────────────────


@api_bp.delete("/services/<service_id>")
def delete_service_route(service_id: str):
    """Remove a service by ID."""
    with state.services_lock:
        svc = state.find_service(service_id)
        if svc is None:
            return _error("Service not found.", 404)
        state.services.remove(svc)

    logger.info("Deleted service: %s (id: %s)", svc["name"], service_id)
    return "", 204


# ── POST /api/services/<id>/check ────────────────────────────────────────────


@api_bp.post("/services/<service_id>/check")
def check_service_route(service_id: str):
    """Manually trigger a health check for a single service."""
    with state.services_lock:
        svc = state.find_service(service_id)
    if svc is None:
        return _error("Service not found.", 404)

    if not svc["enabled"]:
        return _error("Service is disabled — enable it before checking.", 409)

    check_service(svc)

    with state.services_lock:
        return jsonify(svc.copy())


# ── POST /api/services/<id>/toggle-enabled ───────────────────────────────────


@api_bp.post("/services/<service_id>/toggle-enabled")
def toggle_service_enabled_route(service_id: str):
    """Flip per-service kill switch."""
    with state.services_lock:
        svc = state.find_service(service_id)
        if svc is None:
            return _error("Service not found.", 404)
        set_enabled(svc, not svc["enabled"])
        snapshot = svc.copy()

    logger.info("Service %s: enabled → %s", snapshot["name"], snapshot["enabled"])
    return jsonify(snapshot)


# ── POST /api/check-all ──────────────────────────────────────────────────────


@api_bp.post("/check-all")
def check_all_route():
    """Trigger a health check for all enabled services."""
    if is_check_running():
        return (
            jsonify(
                {
                    "message": "Check already in progress.",
                    "check_running": True,
                }
            ),
            409,
        )

    threading.Thread(
        target=check_all_services,
        daemon=True,
        name="manual-check-all",
    ).start()

    with state.services_lock:
        services_data = [svc.copy() for svc in state.services]

    return (
        jsonify(
            {
                "message": "Health checks started in background.",
                "services": services_data,
                "overall_status": get_overall_status(services_data, is_check_running()),
                "check_running": True,
            }
        ),
        202,
    )


# ── POST /api/toggle-auto-ping ───────────────────────────────────────────────


@api_bp.post("/toggle-auto-ping")
def toggle_auto_ping_route():
    """Toggle automatic periodic health checking on / off."""
    with state.services_lock:
        state.auto_ping_enabled = not state.auto_ping_enabled
        new_state = state.auto_ping_enabled

    label = "enabled" if new_state else "disabled"
    logger.info("Auto-ping toggled: %s", label)
    save_state()
    return jsonify(
        {
            "auto_ping_enabled": new_state,
            "message": f"Auto-ping {label}.",
        }
    )


# ── POST /api/ping-interval ──────────────────────────────────────────────────


@api_bp.post("/ping-interval")
def set_ping_interval_route():
    """Change the auto-ping interval and reschedule the background job."""
    data = _json_object()
    if data is None:
        return _error("Request body must be valid JSON.")

    new_interval = data.get("interval")
    if not isinstance(new_interval, int) or new_interval not in AVAILABLE_INTERVALS:
        valid = [f"{v} ({k}s)" for k, v in AVAILABLE_INTERVALS.items()]
        return _error(f"Invalid interval. Valid: {', '.join(valid)}")

    with state.services_lock:
        state.ping_interval = new_interval

    reschedule_health_check(new_interval)

    label = AVAILABLE_INTERVALS[new_interval]
    logger.info("Ping interval changed to %s (%ds)", label, new_interval)
    save_state()
    return jsonify(
        {
            "interval": new_interval,
            "label": label,
            "message": f"Auto-ping interval set to {label}.",
        }
    )


# ── POST /api/business-hours ────────────────────────────────────────────────


@api_bp.post("/business-hours")
def set_business_hours_route():
    """Configure business hours."""
    data = _json_object()
    if data is None:
        return _error("Request body must be valid JSON.")

    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        return _error("'enabled' must be a boolean.")

    start = data.get("start")
    end = data.get("end")

    if not isinstance(start, int) or not isinstance(end, int):
        return _error("'start' and 'end' must be integers.")

    if not (0 <= start <= 23) or not (0 <= end <= 23):
        return _error("'start' and 'end' must be between 0 and 23.")

    if start == end:
        return _error("'start' and 'end' must be different hours.")

    with state.services_lock:
        state.business_hours_enabled = enabled
        state.business_hours_start = start
        state.business_hours_end = end

    next_day = "" if start < end else " (+1d)"
    label = f"{start:02d}:00 – {end:02d}:00 CET{next_day}"

    status_label = "enabled" if enabled else "disabled"
    logger.info(
        "Business hours %s: %s",
        status_label,
        label if enabled else "—",
    )
    save_state()

    return jsonify(
        {
            "business_hours_enabled": enabled,
            "business_hours_start": start,
            "business_hours_end": end,
            "business_hours_timezone": BUSINESS_HOURS_TIMEZONE,
            "label": label,
            "message": (
                f"Business hours {status_label}: {label}."
                if enabled
                else "Business hours disabled."
            ),
        }
    )
