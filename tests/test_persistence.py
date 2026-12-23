from __future__ import annotations

import json

import pytest

from pulse import persistence, state


@pytest.fixture
def state_file(monkeypatch, tmp_path):
    path = tmp_path / "data" / "state.json"
    monkeypatch.setattr(persistence, "TESTING", False)
    monkeypatch.setattr(persistence, "_STATE_FILE", path)
    return path


def current_settings():
    return (
        state.auto_ping_enabled,
        state.ping_interval,
        state.business_hours_enabled,
        state.business_hours_start,
        state.business_hours_end,
    )


def test_settings_survive_restart(state_file, client):
    client.post("/api/toggle-auto-ping")
    client.post("/api/ping-interval", json={"interval": 3600})
    client.post("/api/business-hours", json={"enabled": True, "start": 22, "end": 6})
    saved = current_settings()

    state.auto_ping_enabled = False
    state.ping_interval = 900
    state.business_hours_enabled = False
    state.business_hours_start = 9
    state.business_hours_end = 15
    persistence.load_state()

    assert current_settings() == saved == (True, 3600, True, 22, 6)


@pytest.mark.parametrize("content", [None, "{broken", '{"ping_interval": 5}'])
def test_unusable_file_keeps_defaults(state_file, content):
    if content is not None:
        state_file.parent.mkdir()
        state_file.write_text(content, encoding="utf-8")
    before = current_settings()
    persistence.load_state()
    assert current_settings() == before


def test_unwritable_location_does_not_break_requests(state_file, client):
    state_file.parent.write_text("not a directory", encoding="utf-8")
    assert client.post("/api/toggle-auto-ping").status_code == 200


def test_env_services_start_disabled(monkeypatch):
    services = [
        {"name": "A", "url": "https://a.example", "frontend_url": "https://a.app"},
        {"name": "missing url"},
        "not an object",
    ]
    monkeypatch.setattr(persistence, "SERVICES_JSON", json.dumps(services))
    persistence.load_services_from_env()
    assert [svc["name"] for svc in state.services] == ["A"]
    assert state.services[0]["enabled"] is False
    assert state.services[0]["status"] == "disabled"


@pytest.mark.parametrize("value", ["{broken", '{"name": "A"}'])
def test_invalid_services_env_is_ignored(monkeypatch, value):
    monkeypatch.setattr(persistence, "SERVICES_JSON", value)
    persistence.load_services_from_env()
    assert state.services == []
