import pytest

import backend.app as api


@pytest.fixture(autouse=True)
def clear_rate_limit_state():
    """Keep the in-memory per-IP limiter isolated between API tests."""
    api._rate_hits.clear()
    yield
    api._rate_hits.clear()
