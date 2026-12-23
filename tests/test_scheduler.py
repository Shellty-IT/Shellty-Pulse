from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from apscheduler.schedulers.background import BackgroundScheduler

from pulse import scheduler


@pytest.fixture
def background_scheduler(monkeypatch):
    instance = BackgroundScheduler(daemon=True)
    monkeypatch.setattr(scheduler, "_scheduler", instance)
    monkeypatch.setattr(scheduler, "DISABLE_SCHEDULER", False)
    yield instance
    scheduler.graceful_shutdown()


def test_start_reschedule_and_shutdown(background_scheduler, client):
    scheduler.start_background_services()
    assert client.get("/health").get_json()["scheduler_running"] is True

    client.post("/api/ping-interval", json={"interval": 3600})
    intervals = {
        job.id: job.trigger.interval.total_seconds()
        for job in background_scheduler.get_jobs()
    }
    assert intervals == {"health_check_job": 3600, "business_hours_job": 720}

    scheduler.graceful_shutdown()
    assert client.get("/health").get_json()["scheduler_running"] is False


def test_import_does_not_replace_sigterm_handler():
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL


def test_disabled_scheduler_still_loads_services(tmp_path):
    env = os.environ | {
        "TESTING": "",
        "DISABLE_SCHEDULER": "true",
        "DATA_DIR": str(tmp_path),
        "SERVICES": '[{"name": "A", "url": "https://a.example"}]',
    }
    code = (
        "from app import app; h = app.test_client().get('/health').get_json(); "
        "print(h['monitored_services'], h['scheduler_running'])"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).parent.parent,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.split() == ["1", "False"]
