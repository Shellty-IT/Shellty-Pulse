"""
Shellty Pulse — Flask application factory.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from flask import Flask, jsonify

# Track app start time for uptime calculation
_start_time = time.time()


def create_app(testing: bool = False) -> Flask:
    """Application factory."""
    from pulse import state
    from pulse.config import VERSION
    from pulse.routes.api import api_bp
    from pulse.routes.dashboard import dashboard_bp
    from pulse.scheduler import is_scheduler_running

    app = Flask(__name__)
    app.config["TESTING"] = testing

    @app.get("/health")
    def health_check():
        """Health check for Docker and CI tests."""
        with state.services_lock:
            total = len(state.services)

        return jsonify(
            {
                "status": "ok",
                "service": "shellty-pulse",
                "version": VERSION,
                "uptime_seconds": int(time.time() - _start_time),
                "monitored_services": total,
                "scheduler_running": is_scheduler_running(),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    app.register_blueprint(api_bp)
    app.register_blueprint(dashboard_bp)

    return app
