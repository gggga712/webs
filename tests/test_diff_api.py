import base64

from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def test_diff_returns_unified_diff_for_two_luau_sources(monkeypatch):
    outputs = iter(["local value = 1\nreturn value\n", "local value = 2\nreturn value\n"])
    monkeypatch.setattr(main, "hybrid_luau_decompile", lambda *args, **kwargs: next(outputs))
    response = client.post("/api/diff", json={
        "script1": b64(b"luau-bytecode-a"),
        "script2": b64(b"luau-bytecode-b"),
        "dialect": "luau",
    })
    assert response.status_code == 200
    payload = response.json()
    assert payload["identical"] is False
    assert "-local value = 1" in payload["diff"]
    assert "+local value = 2" in payload["diff"]


def test_diff_rejects_different_detected_dialects():
    lua = b"\x1bLua\x54fixture"
    luau = b"\x0e\x00\x01"
    response = client.post("/api/diff", json={
        "script1": b64(lua),
        "script2": b64(luau),
        "dialect": "auto",
    })
    assert response.status_code == 422
    assert "same dialect" in response.json()["detail"]


def test_diff_rejects_invalid_base64():
    response = client.post("/api/diff", json={
        "script1": "not base64!",
        "script2": b64(b"bytecode"),
        "dialect": "luau",
    })
    assert response.status_code == 400
