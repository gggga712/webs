import base64

import pytest
from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


@pytest.fixture(autouse=True)
def reset_rate_limiter_between_tests():
    # Each test is an isolated client scenario; don't leak the in-process
    # production rate-limit counter across unrelated unit tests.
    main._rate_hits.clear()



def test_v1_decompile_returns_plain_text_for_lua54(monkeypatch):
    captured = {}
    bytecode = b"\x1bLua\x54fixture-lua54"

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "print('lua 5.4')\n"

    monkeypatch.setattr(main, "decompile_standard_lua", fake_decompile)
    response = client.post(
        "/v1/decompile",
        json={"script": base64.b64encode(bytecode).decode("ascii")},
        headers={"Accept": "text/plain"},
    )

    assert response.status_code == 200
    assert response.text == "print('lua 5.4')\n"
    assert response.headers["content-type"].startswith("text/plain")
    assert captured["data"] == bytecode


def test_v1_decompile_detects_luajit_signature(monkeypatch):
    captured = {}
    bytecode = b"\x1bLJ\x02\x00fixture-luajit"

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "print('luajit')\n"

    monkeypatch.setattr(main, "decompile_standard_lua", fake_decompile)
    response = client.post(
        "/v1/decompile",
        json={"script": base64.b64encode(bytecode).decode("ascii")},
    )

    assert response.status_code == 200
    assert response.text == "print('luajit')\n"
    assert captured["data"] == bytecode


def test_v1_decompile_routes_luau_to_luau_engine(monkeypatch):
    captured = {}
    bytecode = b"not-a-standard-lua-header"

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- recovered Luau\n"

    monkeypatch.setattr(main, "hybrid_luau_decompile", fake_decompile)
    response = client.post(
        "/v1/decompile",
        json={"script": base64.b64encode(bytecode).decode("ascii")},
    )

    assert response.status_code == 200
    assert response.text == "-- recovered Luau\n"
    assert captured["data"] == bytecode


def test_v1_decompile_rejects_invalid_base64():
    response = client.post("/v1/decompile", json={"script": "not valid base64!"})
    assert response.status_code == 400
