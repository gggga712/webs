"""Shared pytest fixtures."""
import pytest


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Start every test with a clean per-IP rate-limit table.

    The in-memory limiter is module-global and every TestClient request comes
    from the same client address, so POSTs accumulate across test files and
    later tests fail with HTTP 429 depending on execution order.
    """
    from backend import app as backend_app

    backend_app._rate_hits.clear()
    yield
    backend_app._rate_hits.clear()
