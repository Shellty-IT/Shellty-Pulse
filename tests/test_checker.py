from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest
import requests

from pulse import checker, state
from pulse.models import create_service, set_enabled


@pytest.fixture
def service():
    svc = create_service("Test", "https://example.com/health")
    state.services.append(svc)
    return svc


@pytest.fixture
def sleeps(monkeypatch):
    calls = []
    monkeypatch.setattr(checker.time, "sleep", calls.append)
    return calls


@pytest.fixture
def respond(monkeypatch, sleeps):
    def configure(*outcomes):
        pending = list(outcomes)

        def fake_get(url):
            outcome = pending.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return SimpleNamespace(status_code=outcome)

        monkeypatch.setattr(checker.http_client, "get", fake_get)
        return pending

    return configure


class TestCheckService:
    def test_success_is_recorded(self, service, respond, sleeps):
        respond(200)
        checker.check_service(service)
        assert service["status"] == "operational"
        assert service["response_time_ms"] is not None
        assert service["last_check"] is not None
        assert service["uptime_percent"] == 100.0
        assert sleeps == []

    def test_error_status_is_down_without_retry(self, service, respond, sleeps):
        respond(500)
        checker.check_service(service)
        assert service["status"] == "down"
        assert service["response_time_ms"] is not None
        assert sleeps == []

    @pytest.mark.parametrize(
        "failure",
        [429, 502, 503, requests.Timeout(), requests.ConnectionError()],
    )
    def test_transient_failure_is_retried(self, service, respond, sleeps, failure):
        pending = respond(failure, 200)
        checker.check_service(service)
        assert service["status"] == "operational"
        assert service["total_checks"] == 1
        assert pending == []
        assert len(sleeps) == 1

    @pytest.mark.parametrize(
        ("failure", "has_response_time"),
        [(503, True), (requests.Timeout(), False), (requests.ConnectionError(), False)],
    )
    def test_persistent_failure_is_down(
        self, service, respond, sleeps, failure, has_response_time
    ):
        respond(failure, failure, failure)
        checker.check_service(service)
        assert service["status"] == "down"
        assert (service["response_time_ms"] is not None) is has_response_time
        assert service["uptime_percent"] == 0.0
        assert len(sleeps) == 2

    def test_uptime_accumulates(self, service, respond):
        respond(200, 404, 200)
        for _ in range(3):
            checker.check_service(service)
        assert service["uptime_percent"] == 66.67

    def test_service_disabled_during_check(self, service, respond):
        respond(200)
        set_enabled(service, False)
        checker.check_service(service)
        assert service["status"] == "disabled"
        assert service["total_checks"] == 0

    def test_service_deleted_during_check(self, service, respond):
        respond(200)
        state.services.clear()
        checker.check_service(service)
        assert service["total_checks"] == 0


class TestCheckAll:
    def test_skips_disabled_services(self, service, respond):
        disabled = create_service("Off", "https://example.com/off")
        set_enabled(disabled, False)
        state.services.append(disabled)
        respond(200)
        checker.check_all_services()
        assert service["total_checks"] == 1
        assert disabled["total_checks"] == 0
        assert state.last_check_time is not None
        assert not checker.is_check_running()

    def test_does_not_overlap(self, service, respond):
        pending = respond(200)
        with checker._check_lock:
            assert checker.is_check_running()
            checker.check_all_services()
        assert pending == [200]


class TestScheduledChecks:
    @pytest.fixture
    def runs(self, monkeypatch):
        calls = []
        monkeypatch.setattr(checker, "check_all_services", lambda: calls.append(1))
        return calls

    @pytest.mark.parametrize("enabled", [True, False])
    def test_auto_ping_flag(self, runs, enabled):
        state.auto_ping_enabled = enabled
        checker.scheduled_check()
        assert bool(runs) is enabled

    @pytest.mark.parametrize(
        ("enabled", "hour", "expected"),
        [(True, 9, True), (True, 15, False), (False, 9, False)],
    )
    def test_business_hours(self, runs, monkeypatch, enabled, hour, expected):
        state.business_hours_enabled = enabled
        clock = SimpleNamespace(now=lambda tz: datetime(2026, 1, 1, hour, 30))
        monkeypatch.setattr(checker, "datetime", clock)
        checker.business_hours_check()
        assert bool(runs) is expected

    def test_unknown_timezone_skips_check(self, runs, monkeypatch):
        state.business_hours_enabled = True
        monkeypatch.setattr(checker, "BUSINESS_HOURS_TIMEZONE", "Nowhere/City")
        checker.business_hours_check()
        assert runs == []

    @pytest.mark.parametrize(
        ("hour", "start", "end", "expected"),
        [
            (7, 8, 20, False),
            (8, 8, 20, True),
            (19, 8, 20, True),
            (20, 8, 20, False),
            (23, 22, 6, True),
            (5, 22, 6, True),
            (6, 22, 6, False),
        ],
    )
    def test_window(self, hour, start, end, expected):
        assert checker.is_within_business_hours(hour, start, end) is expected
