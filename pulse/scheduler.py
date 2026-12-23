"""
Background scheduler lifecycle.

On Oracle Cloud the scheduler is the primary ping mechanism.
auto_ping_enabled defaults to False — enable via dashboard.
"""

from __future__ import annotations

import atexit
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from pulse import state
from pulse.checker import business_hours_check, scheduled_check
from pulse.config import (
    ADMIN_TOKEN,
    DISABLE_SCHEDULER,
    MAX_SERVICES,
    PORT,
    REQUEST_TIMEOUT,
    VERSION,
)
from pulse.persistence import load_services_from_env, load_state

logger = logging.getLogger("shellty-pulse")

_HEALTH_CHECK_JOB = "health_check_job"
_BUSINESS_HOURS_INTERVAL = 720

_scheduler = BackgroundScheduler(daemon=True)


def is_scheduler_running() -> bool:
    return _scheduler.running


def reschedule_health_check(seconds: int) -> None:
    """Apply a new auto-ping interval to the running scheduler."""
    if _scheduler.running:
        _scheduler.reschedule_job(
            _HEALTH_CHECK_JOB, trigger="interval", seconds=seconds
        )


def graceful_shutdown() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped.")


# ── Public entry point ───────────────────────────────────────────────────────


def start_background_services() -> None:
    """Seed services from env, restore persisted state, and start APScheduler."""
    logger.info("=" * 50)
    logger.info("  Starting Shellty Pulse — Service Health Monitor")
    logger.info("  Version: %s", VERSION)
    logger.info("=" * 50)
    logger.info("Configuration:")
    logger.info("  PORT:            %d", PORT)
    logger.info("  REQUEST_TIMEOUT: %d seconds", REQUEST_TIMEOUT)
    logger.info("  MAX_SERVICES:    %d", MAX_SERVICES)

    load_services_from_env()
    load_state()

    logger.info(
        "  PING_INTERVAL:   %d seconds (%d min)",
        state.ping_interval,
        state.ping_interval // 60,
    )
    logger.info(
        "  AUTO_PING:       %s",
        "enabled" if state.auto_ping_enabled else "disabled",
    )
    logger.info(
        "  BUSINESS_HOURS:  %s (%02d:00-%02d:00)",
        "enabled" if state.business_hours_enabled else "disabled",
        state.business_hours_start,
        state.business_hours_end,
    )

    if not ADMIN_TOKEN:
        logger.warning("ADMIN_TOKEN is not set — changes via the API are disabled.")

    if DISABLE_SCHEDULER:
        logger.info("DISABLE_SCHEDULER=true — scheduler will not start.")
        return

    _scheduler.add_job(
        func=scheduled_check,
        trigger="interval",
        seconds=state.ping_interval,
        id=_HEALTH_CHECK_JOB,
        name="Auto-Ping Health Check",
        replace_existing=True,
    )
    _scheduler.add_job(
        func=business_hours_check,
        trigger="interval",
        seconds=_BUSINESS_HOURS_INTERVAL,
        id="business_hours_job",
        name="Business Hours Keepalive",
        replace_existing=True,
    )
    _scheduler.start()
    atexit.register(graceful_shutdown)
    logger.info(
        "Scheduler started — auto_ping %s (%ds), BH keepalive %s (%ds).",
        "enabled" if state.auto_ping_enabled else "disabled",
        state.ping_interval,
        "enabled" if state.business_hours_enabled else "disabled",
        _BUSINESS_HOURS_INTERVAL,
    )
    logger.info("=" * 50)
