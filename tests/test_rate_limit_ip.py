from types import SimpleNamespace

import pytest

import main


def fake_request(forwarded=None, peer="203.0.113.9"):
    headers = {} if forwarded is None else {"x-forwarded-for": forwarded}
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=peer))


def test_single_proxy_uses_address_added_by_proxy():
    assert main._request_ip(fake_request("198.51.100.7")) == "198.51.100.7"


def test_spoofed_leading_entries_are_ignored():
    # The client sent "1.1.1.1"; our proxy appended the real address.
    request = fake_request("1.1.1.1, 198.51.100.7")
    assert main._request_ip(request) == "198.51.100.7"


def test_missing_header_falls_back_to_peer():
    assert main._request_ip(fake_request(None)) == "203.0.113.9"


def test_zero_hops_ignores_header(monkeypatch):
    monkeypatch.setattr(main, "TRUSTED_PROXY_HOPS", 0)
    assert main._request_ip(fake_request("198.51.100.7")) == "203.0.113.9"


def test_two_hops_skips_second_proxy(monkeypatch):
    monkeypatch.setattr(main, "TRUSTED_PROXY_HOPS", 2)
    request = fake_request("1.1.1.1, 198.51.100.7, 10.0.0.1")
    assert main._request_ip(request) == "198.51.100.7"


def test_rotating_spoofed_header_does_not_bypass_limit(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(main, "RATE_LIMIT_PER_MIN", 3)
    client = TestClient(main.app)
    statuses = [
        client.post(
            "/v1/decompile",
            json={"script": "not valid base64!"},
            headers={"x-forwarded-for": f"10.0.0.{i}, 198.51.100.50"},
        ).status_code
        for i in range(5)
    ]
    assert statuses[:3] == [400, 400, 400]
    assert statuses[3:] == [429, 429]


def test_prune_drops_expired_but_keeps_active(monkeypatch):
    monkeypatch.setattr(main, "RATE_LIMIT_MAX_TRACKED_IPS", 3)
    main._rate_hits.update({
        "expired": (5, 90.0),
        "active-a": (2, 200.0),
        "active-b": (1, 210.0),
        "current": (1, 220.0),
    })
    main._prune_rate_hits(now=100.0, keep="current")
    assert set(main._rate_hits) == {"active-a", "active-b", "current"}
    assert main._rate_hits["active-a"] == (2, 200.0)


def test_prune_evicts_soonest_expiring_when_still_too_large(monkeypatch):
    monkeypatch.setattr(main, "RATE_LIMIT_MAX_TRACKED_IPS", 2)
    main._rate_hits.update({
        "a": (1, 150.0),
        "b": (1, 160.0),
        "c": (1, 170.0),
        "current": (1, 180.0),
    })
    main._prune_rate_hits(now=100.0, keep="current")
    assert len(main._rate_hits) == 2
    assert "current" in main._rate_hits
    assert "c" in main._rate_hits
