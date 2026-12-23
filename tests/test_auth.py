from __future__ import annotations

import pytest

from pulse import state
from pulse.models import create_service
from pulse.routes import api


@pytest.fixture
def service():
    svc = create_service("Test", "https://example.com")
    state.services.append(svc)
    return svc


def test_every_api_change_requires_token(app, anonymous_client, service):
    changes = [
        (method, rule.rule.replace("<service_id>", service["id"]))
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/api/")
        for method in rule.methods - {"GET", "HEAD", "OPTIONS"}
    ]
    assert len(changes) == 8
    for method, path in changes:
        r = anonymous_client.open(path, method=method, json={"enabled": True})
        assert r.status_code == 401, (method, path)
        assert r.get_json()["error"]

    assert state.services == [service]
    assert service["enabled"] is True
    assert service["total_checks"] == 0
    assert state.auto_ping_enabled is False


@pytest.mark.parametrize("path", ["/", "/health", "/api/services"])
def test_reading_is_public(anonymous_client, path):
    assert anonymous_client.get(path).status_code == 200


@pytest.mark.parametrize(
    "header",
    ["", "Bearer", "Bearer ", "Bearer wrong", "Basic test-token", "Bearer t\u00f3ken"],
)
def test_invalid_token_is_rejected(anonymous_client, header):
    r = anonymous_client.post(
        "/api/toggle-auto-ping", headers={"Authorization": header}
    )
    assert r.status_code == 401


def test_changes_are_disabled_without_configured_token(client, monkeypatch):
    monkeypatch.setattr(api, "ADMIN_TOKEN", "")
    for header in ("Bearer test-token", "Bearer "):
        r = client.post("/api/toggle-auto-ping", headers={"Authorization": header})
        assert r.status_code == 403
    assert state.auto_ping_enabled is False
