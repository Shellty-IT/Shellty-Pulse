from __future__ import annotations

import pytest

from pulse.models import create_service, determine_status, get_overall_status, set_enabled


def make_services(*statuses: str) -> list[dict]:
    services = []
    for status in statuses:
        svc = create_service("Test", "https://example.com")
        svc["status"] = status
        services.append(svc)
    return services


@pytest.mark.parametrize(
    ("elapsed", "success", "expected"),
    [
        (0.99, True, "operational"),
        (1.0, True, "degraded"),
        (3.0, True, "degraded"),
        (3.01, True, "slow"),
        (0.1, False, "down"),
    ],
)
def test_determine_status(elapsed, success, expected):
    assert determine_status(elapsed, success) == expected


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([], "unknown"),
        (["unknown", "unknown"], "unknown"),
        (["unknown", "operational"], "operational"),
        (["operational", "degraded"], "degraded"),
        (["degraded", "slow"], "slow"),
        (["slow", "down", "operational"], "down"),
    ],
)
def test_overall_status_is_the_worst_one(statuses, expected):
    assert get_overall_status(make_services(*statuses), False) == expected


def test_overall_status_ignores_disabled_services():
    services = make_services("operational", "down")
    set_enabled(services[1], False)
    assert get_overall_status(services, False) == "operational"


def test_overall_status_while_check_is_running():
    assert get_overall_status(make_services("down"), True) == "checking"


def test_set_enabled_resets_last_result():
    svc = make_services("slow")[0]
    svc["response_time_ms"] = 4000

    set_enabled(svc, False)
    assert (svc["enabled"], svc["status"]) == (False, "disabled")
    assert svc["response_time_ms"] is None

    set_enabled(svc, True)
    assert (svc["enabled"], svc["status"]) == (True, "unknown")
