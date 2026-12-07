"""Shared fixtures."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow loading custom_components in all tests."""
    yield


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The sun integration (a dependency) leaves its own platform timers behind."""
    return True
