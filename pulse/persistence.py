"""
Initial and persistent state — seeds services from the environment and
saves/loads runtime settings to a JSON file.

Settings persist across container restarts via a Docker volume mounted at
DATA_DIR. Services are always reloaded from the SERVICES env var on start;
only mutable runtime settings (auto-ping flag, interval, business hours)
are stored in the file.

File location: DATA_DIR/state.json  (default: /data/state.json)
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pulse import state
from pulse.config import AVAILABLE_INTERVALS, DATA_DIR, SERVICES_JSON, TESTING
from pulse.models import create_service, set_enabled

logger = logging.getLogger("shellty-pulse")

_STATE_FILE = Path(DATA_DIR) / "state.json"


def load_services_from_env() -> None:
    """Parse the SERVICES environment variable and seed the service list.

    Seeded services start disabled so a fresh build/restart never pings
    anything until someone opts a service back in via the dashboard.
    """
    try:
        parsed = json.loads(SERVICES_JSON)
    except json.JSONDecodeError as exc:
        logger.error("Failed to parse SERVICES env var: %s", exc)
        return

    if not isinstance(parsed, list):
        logger.error("SERVICES env var is not a JSON array — ignoring.")
        return

    for item in parsed:
        if isinstance(item, dict) and "name" in item and "url" in item:
            svc = create_service(
                name=item["name"],
                url=item["url"],
                frontend_url=item.get("frontend_url"),
            )
            set_enabled(svc, False)
            with state.services_lock:
                state.services.append(svc)
            logger.info("  Preloaded: %s → %s", item["name"], item["url"])
        else:
            logger.warning("  Skipping invalid entry: %s", item)

    with state.services_lock:
        count = len(state.services)
    logger.info("Loaded %d services from environment.", count)


def save_state() -> None:
    """
    Persist current runtime settings to disk.

    Writes the JSON file under the services_lock so that concurrent
    saves cannot overwrite newer settings with older ones.
    No-op when TESTING=1.
    """
    if TESTING:
        return

    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with state.services_lock:
            payload = {
                "version": 1,
                "auto_ping_enabled": state.auto_ping_enabled,
                "ping_interval": state.ping_interval,
                "business_hours_enabled": state.business_hours_enabled,
                "business_hours_start": state.business_hours_start,
                "business_hours_end": state.business_hours_end,
            }
            _STATE_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        logger.debug("State saved to %s.", _STATE_FILE)
    except Exception as exc:
        logger.warning("Could not save state to %s: %s", _STATE_FILE, exc)


def load_state() -> None:
    """
    Load persisted settings into state.

    No-op when TESTING=1 or when no state file exists yet.
    """
    if TESTING:
        return

    if not _STATE_FILE.exists():
        logger.info("No persisted state at %s — using env defaults.", _STATE_FILE)
        return

    try:
        payload = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning(
            "Could not read state from %s: %s — using env defaults.",
            _STATE_FILE,
            exc,
        )
        return

    with state.services_lock:
        if "auto_ping_enabled" in payload:
            state.auto_ping_enabled = bool(payload["auto_ping_enabled"])

        if "ping_interval" in payload:
            interval = int(payload["ping_interval"])
            if interval in AVAILABLE_INTERVALS:
                state.ping_interval = interval
            else:
                logger.warning(
                    "Persisted interval %ds not in allowed list — keeping default.",
                    interval,
                )

        if "business_hours_enabled" in payload:
            state.business_hours_enabled = bool(payload["business_hours_enabled"])

        if "business_hours_start" in payload:
            state.business_hours_start = int(payload["business_hours_start"])

        if "business_hours_end" in payload:
            state.business_hours_end = int(payload["business_hours_end"])

    logger.info(
        "State loaded: auto_ping=%s, interval=%ds, BH=%s (%02d:00-%02d:00).",
        state.auto_ping_enabled,
        state.ping_interval,
        state.business_hours_enabled,
        state.business_hours_start,
        state.business_hours_end,
    )
