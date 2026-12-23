"""
Health-check engine.

On Oracle Cloud all checks happen locally via APScheduler or manual triggers.
No fire/verify phases needed (services respond immediately on a 24/7 server).
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import pytz
import requests

from pulse import http_client, state
from pulse.config import BUSINESS_HOURS_TIMEZONE
from pulse.models import determine_status

logger = logging.getLogger("shellty-pulse")

_RETRY_MAX: int = 3
_RETRY_WAIT: int = 10
_RETRY_STATUS_CODES = (429, 502, 503)

_check_lock = threading.Lock()


def is_check_running() -> bool:
    return _check_lock.locked()


def _probe(name: str, url: str) -> tuple[str, int | None]:
    """Request the URL with retries and return (status, response_time_ms)."""
    for attempt in range(1, _RETRY_MAX + 1):
        response_time_ms = None
        start = time.time()
        try:
            response = http_client.get(url)
        except requests.exceptions.Timeout:
            failure = "timeout"
        except requests.exceptions.RequestException as exc:
            failure = f"error ({str(exc)[:80]})"
        else:
            elapsed = time.time() - start
            response_time_ms = round(elapsed * 1000)
            if response.status_code not in _RETRY_STATUS_CODES:
                success = response.status_code == 200
                status = determine_status(elapsed, success)
                logger.log(
                    logging.INFO if success else logging.WARNING,
                    "  %s → %s (HTTP %d, %dms)",
                    name,
                    status,
                    response.status_code,
                    response_time_ms,
                )
                return status, response_time_ms
            failure = f"HTTP {response.status_code}"

        if attempt < _RETRY_MAX:
            logger.warning(
                "  %s → %s, retry %d/%d in %ds...",
                name,
                failure,
                attempt,
                _RETRY_MAX,
                _RETRY_WAIT,
            )
            time.sleep(_RETRY_WAIT)

    logger.error("  %s → down after %d attempts: %s", name, _RETRY_MAX, failure)
    return "down", response_time_ms


def _record_result(service_id: str, status: str, response_time_ms: int | None) -> None:
    with state.services_lock:
        svc = state.find_service(service_id)
        if svc is None or not svc["enabled"]:
            return
        svc["status"] = status
        svc["response_time_ms"] = response_time_ms
        svc["last_check"] = datetime.now(timezone.utc).isoformat()
        svc["total_checks"] += 1
        if status != "down":
            svc["successful_checks"] += 1
        svc["uptime_percent"] = round(
            svc["successful_checks"] / svc["total_checks"] * 100, 2
        )


def check_service(service: dict) -> None:
    """Full health check for one service with retries."""
    status, response_time_ms = _probe(service["name"], service["url"])
    _record_result(service["id"], status, response_time_ms)


def check_all_services() -> None:
    """Check all enabled services in parallel."""
    if not _check_lock.acquire(blocking=False):
        logger.warning("check_all_services() already running — skipping.")
        return

    try:
        with state.services_lock:
            snapshot = [svc.copy() for svc in state.services]

        active = [svc for svc in snapshot if svc["enabled"]]
        skipped = len(snapshot) - len(active)

        if not active:
            logger.info("No active services to check.")
            return

        logger.info(
            "Checking %d services (%d skipped)...",
            len(active),
            skipped,
        )

        with ThreadPoolExecutor(max_workers=len(active)) as ex:
            futures = {ex.submit(check_service, svc): svc["name"] for svc in active}
            for f in as_completed(futures):
                try:
                    f.result()
                except Exception as exc:
                    logger.warning("Check error for %s: %s", futures[f], exc)

        with state.services_lock:
            state.last_check_time = datetime.now(timezone.utc).isoformat()

        logger.info("All checks complete.")

    finally:
        _check_lock.release()


def scheduled_check() -> None:
    """Auto-ping scheduler callback — runs at ping_interval if auto_ping_enabled."""
    with state.services_lock:
        enabled = state.auto_ping_enabled

    if not enabled:
        logger.debug("Auto-ping disabled — skipping scheduled check.")
        return

    check_all_services()


def is_within_business_hours(hour: int, start: int, end: int) -> bool:
    """Check whether the hour falls in the window, which may span midnight."""
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def business_hours_check() -> None:
    """Business hours keepalive callback — runs every 12 min, independent of auto-ping.

    Pings all enabled services during the configured BH window.
    Does nothing outside the window or when BH is disabled.
    """
    with state.services_lock:
        bh_enabled = state.business_hours_enabled
        bh_start = state.business_hours_start
        bh_end = state.business_hours_end

    if not bh_enabled:
        return

    try:
        now = datetime.now(pytz.timezone(BUSINESS_HOURS_TIMEZONE))
    except pytz.UnknownTimeZoneError as exc:
        logger.warning("BH timezone check failed (%s) — skipping BH keepalive.", exc)
        return

    in_window = is_within_business_hours(now.hour, bh_start, bh_end)
    logger.debug(
        "BH keepalive: %s window (%02d:00-%02d:00 %s, now %02d:%02d).",
        "within" if in_window else "outside",
        bh_start,
        bh_end,
        BUSINESS_HOURS_TIMEZONE,
        now.hour,
        now.minute,
    )
    if in_window:
        check_all_services()
