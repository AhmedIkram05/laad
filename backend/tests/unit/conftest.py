"""Unit-test isolation for process-global state."""

import pytest


@pytest.fixture(autouse=True)
def reset_redis_breaker():
    """Clear the process-global Redis cooldown between unit tests."""
    from backend.src.cache import redis_client

    redis_client._unavailable_until = 0.0
    yield
    redis_client._unavailable_until = 0.0
