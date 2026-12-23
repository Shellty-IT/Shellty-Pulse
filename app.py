"""
Shellty Pulse — application entry point.
"""

from __future__ import annotations

import logging

from pulse import create_app
from pulse.config import PORT, TESTING
from pulse.scheduler import start_background_services

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

app = create_app(testing=TESTING)

if not TESTING:
    start_background_services()

if __name__ == "__main__":
    logging.getLogger("shellty-pulse").info(
        "Development mode — Dashboard: http://0.0.0.0:%d", PORT
    )
    app.run(host="0.0.0.0", port=PORT, debug=False)
