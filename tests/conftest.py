from __future__ import annotations

import os

import pytest

os.environ["TESTING"] = "1"
os.environ["DISABLE_SCHEDULER"] = "true"
os.environ["ADMIN_TOKEN"] = "test-token"

from pulse import create_app, state


@pytest.fixture(autouse=True)
def reset_state():
    """Reset in-memory state before each test."""
    with state.services_lock:
        state.services.clear()
        state.auto_ping_enabled = False
        state.ping_interval = 900
        state.last_check_time = None
        state.business_hours_enabled = False
        state.business_hours_start = 9
        state.business_hours_end = 15
    yield


@pytest.fixture
def app():
    return create_app(testing=True)


@pytest.fixture
def anonymous_client(app):
    return app.test_client()


@pytest.fixture
def client(app):
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer test-token"
    return client
