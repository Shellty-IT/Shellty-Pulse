"""
Dashboard route — serves the main HTML page.
"""

from __future__ import annotations

from flask import Blueprint, render_template

from pulse.config import AVAILABLE_INTERVALS

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/")
def dashboard():
    """Serve the Shellty Pulse dashboard."""
    return render_template("dashboard.html", intervals=AVAILABLE_INTERVALS)
