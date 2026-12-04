import asyncio

import pytest
from redis.exceptions import RedisError

import main


class FakeRedis:
    """Minimal stand-in that mimics the atomic INCR+TTL script."""

    def __init__(self, ttl=42):
        self.counts = {}
        self.ttl = ttl
        self.calls = []

    async def eval(self, script, numkeys, key, *args):
        self.calls.append((key, args))
        self.counts[key] = self.counts.get(key, 0) + 1
        return [self.counts[key], self.ttl]


class BrokenRedis:
    async def eval(self, *args, **kwargs):
        raise RedisError("down")


def run(coro):
    return asyncio.run(coro)


def test_redis_counter_is_shared_and_keyed_by_hashed_ip(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(main, "_redis_queue", lambda: fake)
    assert run(main._rate_limit_hit("198.51.100.7")) == (1, 42)
    assert run(main._rate_limit_hit("198.51.100.7")) == (2, 42)
    assert run(main._rate_limit_hit("198.51.100.8")) == (1, 42)
    keys = {key for key, _ in fake.calls}
    assert len(keys) == 2
    assert all(key.startswith("xynx:api:rate:") and "198.51" not in key for key in keys)
    assert main._rate_hits == {}  # nothing stored in-process when Redis works


def test_retry_after_is_at_least_one_second(monkeypatch):
    monkeypatch.setattr(main, "_redis_queue", lambda: FakeRedis(ttl=0))
    assert run(main._rate_limit_hit("203.0.113.1"))[1] == 1


def test_falls_back_to_memory_when_redis_errors(monkeypatch):
    monkeypatch.setattr(main, "_redis_queue", lambda: BrokenRedis())
    count, retry = run(main._rate_limit_hit("203.0.113.2"))
    assert count == 1 and retry >= 1
    assert run(main._rate_limit_hit("203.0.113.2"))[0] == 2
    assert "203.0.113.2" in main._rate_hits


def test_falls_back_to_memory_when_redis_misconfigured(monkeypatch):
    def boom():
        raise ValueError("bad url")

    monkeypatch.setattr(main, "_redis_queue", boom)
    assert run(main._rate_limit_hit("203.0.113.3"))[0] == 1
    assert "203.0.113.3" in main._rate_hits


def test_no_redis_uses_memory(monkeypatch):
    monkeypatch.setattr(main, "_redis_queue", lambda: None)
    assert run(main._rate_limit_hit("203.0.113.4"))[0] == 1
    assert run(main._rate_limit_hit("203.0.113.4"))[0] == 2


def test_middleware_returns_429_with_redis_counter(monkeypatch):
    from fastapi.testclient import TestClient

    fake = FakeRedis(ttl=17)
    monkeypatch.setattr(main, "_redis_queue", lambda: fake)
    monkeypatch.setattr(main, "RATE_LIMIT_PER_MIN", 2)
    client = TestClient(main.app)
    headers = {"x-forwarded-for": "198.51.100.99"}
    codes = [
        client.post("/v1/decompile", json={"script": "not valid base64!"}, headers=headers).status_code
        for _ in range(3)
    ]
    assert codes == [400, 400, 429]
    last = client.post("/v1/decompile", json={"script": "x"}, headers=headers)
    assert last.status_code == 429
    assert last.headers["retry-after"] == "17"
