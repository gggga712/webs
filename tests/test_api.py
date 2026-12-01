import base64
from pathlib import Path

from fastapi.testclient import TestClient

import main


client = TestClient(main.app)
SAMPLE = Path(__file__).parents[1] / "source-projects" / "xynx-decompiler" / "samples" / "test_hello.luauc"


def encoded_sample():
    return base64.b64encode(SAMPLE.read_bytes()).decode("ascii")


def test_health_does_not_treat_analysis_parser_as_native_decompiler(monkeypatch):
    from engines import luau_backends

    monkeypatch.setattr(
        luau_backends,
        "engine_status",
        lambda: {
            "order": ["jte", "pumbaa"],
            "primary": "none",
            "jte": {"available": False},
            "pumbaa": {"available": False},
            "python": {"available": True, "fallback": "analysis-only", "source_recovery": False},
            "lua_family": {"available": False},
        },
    )
    response = client.get("/health")
    assert response.status_code == 503
    payload = response.json()
    assert payload["ok"] is False
    assert payload["status"] == "degraded"
    assert payload["features"]["luau"] is False
    assert payload["features"]["analysis"] is True


def test_selected_api_decompile_contract(monkeypatch):
    monkeypatch.setattr(main, "hybrid_luau_decompile", lambda *args, **kwargs: "-- Luau bytecode test source")
    response = client.post(
        "/api/decompile",
        json={"script": encoded_sample(), "options": {"renamingType": "INFER"}},
    )
    assert response.status_code == 200
    payload = response.json()
    assert isinstance(payload["data"], str)
    assert "Luau bytecode" in payload["data"]
    assert payload["queuePosition"] == 0
    assert set(payload) == {"data", "queuePosition"}


def test_api_decompile_invalid_base64_uses_error_envelope():
    response = client.post("/api/decompile", json={"script": "not base64!"})
    assert response.status_code == 400
    assert "error" in response.json()
    assert "detail" not in response.json()


def test_api_decompile_rejects_unsupported_luau_bytecode_version_before_native_engine():
    unsupported = base64.b64encode(bytes([45]) + b"not-luau-bytecode").decode("ascii")
    response = client.post("/api/decompile", json={"script": unsupported})
    assert response.status_code == 422
    assert response.json() == {
        "error": "Invalid or unsupported bytecode: unsupported Luau bytecode version 45 (supported: 3-14)"
    }


def test_api_decompile_rejects_raw_binary_luau_version_45_before_native_engine():
    response = client.post(
        "/api/decompile",
        content=bytes([45]) + b"not-luau-bytecode",
        headers={"content-type": "application/octet-stream"},
    )
    assert response.status_code == 422
    assert response.json() == {
        "error": "Invalid or unsupported bytecode: unsupported Luau bytecode version 45 (supported: 3-14)"
    }


def test_api_decompile_rejects_non_object_options():
    response = client.post("/api/decompile", json={"script": encoded_sample(), "options": []})
    assert response.status_code == 400
    assert response.json()["error"] == '"options" must be a JSON object'


def test_disassemble_sample():
    response = client.post("/api/disassemble", json={"bytecodeBase64": encoded_sample()})
    assert response.status_code == 200
    assert "GETIMPORT" in response.text or "RETURN" in response.text



def test_api_decompile_rejects_invalid_renaming_type():
    response = client.post(
        "/api/decompile",
        json={"script": encoded_sample(), "options": {"renamingType": "INVALID"}},
    )
    assert response.status_code == 400
    assert "error" in response.json()
    assert '"renamingType"' in response.json()["error"]


def test_api_decompile_applies_documented_option_defaults(monkeypatch):
    captured = {}
    def fake_decompile(data, filename=None, options=None):
        captured.update(options or {})
        return "-- mocked"
    monkeypatch.setattr(main, "hybrid_luau_decompile", fake_decompile)
    response = client.post("/api/decompile", json={"script": encoded_sample()})
    assert response.status_code == 200
    assert captured["renamingType"] == "INFER"
    assert captured["upvalueComment"] is True
    assert captured["upvalueCommentInline"] is False
    assert captured["lineDefinedComment"] is True
    assert captured["resolveUnicode"] is True
    assert captured["parameterTypeAnnotations"] is True



def test_api_decompile_rejects_sixth_inflight_request(monkeypatch):
    monkeypatch.setattr(main, "API_QUEUE_PER_IP", 1)
    ip = "198.51.100.7"
    main._api_queue_counts[ip] = 1
    try:
        response = client.post(
            "/api/decompile",
            json={"script": encoded_sample()},
            headers={"x-forwarded-for": ip},
        )
        assert response.status_code == 429
        assert response.json() == {"error": "Too many queued requests for your IP"}
    finally:
        main._api_queue_counts.pop(ip, None)


def test_api_decompile_request_body_limit_uses_error_envelope(monkeypatch):
    monkeypatch.setattr(main, "MAX_REQUEST_BYTES", 64)
    response = client.post(
        "/api/decompile",
        content=b'{"script":"' + b"A" * 100 + b'"}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert "error" in response.json()
    assert "detail" not in response.json()



def test_languages_lists_lua_family_and_luau():
    response = client.get("/languages")
    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["languages"]}
    assert {"luau", "lua51", "lua52", "lua53", "lua54", "lua55", "luajit", "auto"} <= ids


def test_auto_detect_standard_lua_routes_to_jte(monkeypatch):
    captured = {}
    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- standard Lua output"
    monkeypatch.setattr(main, "decompile_standard_lua", fake_decompile)
    bytecode = bytes([27]) + b"Lua" + bytes([0x54]) + b"mock-bytecode"
    encoded = base64.b64encode(bytecode).decode("ascii")
    response = client.post("/api/decompile", json={"script": encoded, "dialect": "auto"})
    assert response.status_code == 200
    assert response.json()["data"] == "-- standard Lua output"
    assert captured["data"] == bytecode


def test_auto_detect_luajit_routes_to_jte(monkeypatch):
    captured = {}
    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- LuaJIT output"
    monkeypatch.setattr(main, "decompile_standard_lua", fake_decompile)
    bytecode = b"\x1bLJ\x02\x00mock-bytecode"
    encoded = base64.b64encode(bytecode).decode("ascii")
    response = client.post("/api/decompile", json={"script": encoded, "dialect": "auto"})
    assert response.status_code == 200
    assert response.json()["data"] == "-- LuaJIT output"
    assert captured["data"] == bytecode

def test_api_decompile_engine_execution_failure_is_502(monkeypatch):
    from engines.luau_backends import EngineExecutionError

    def fail(*args, **kwargs):
        raise EngineExecutionError("private native stderr should not leak")

    monkeypatch.setattr(main, "hybrid_luau_decompile", fail)
    response = client.post("/api/decompile", json={"script": encoded_sample()})
    assert response.status_code == 502
    assert response.json() == {"error": "The decompiler engine could not process this bytecode"}
    assert "private native stderr" not in response.text


def test_api_decompile_missing_engine_is_503(monkeypatch):
    from engines.luau_backends import EngineUnavailableError

    def fail(*args, **kwargs):
        raise EngineUnavailableError("internal install path")

    monkeypatch.setattr(main, "hybrid_luau_decompile", fail)
    response = client.post("/api/decompile", json={"script": encoded_sample()})
    assert response.status_code == 503
    assert response.json() == {"error": "The required decompiler engine is not installed on this server"}
    assert "internal install path" not in response.text


def test_api_decompile_unexpected_failure_is_sanitized_500(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("secret traceback detail")

    monkeypatch.setattr(main, "hybrid_luau_decompile", fail)
    response = client.post("/api/decompile", json={"script": encoded_sample()})
    assert response.status_code == 500
    assert "reference" in response.json()["error"]
    assert "secret traceback detail" not in response.text


def test_api_decompile_queue_limit_includes_retry_after(monkeypatch):
    monkeypatch.setattr(main, "API_QUEUE_PER_IP", 1)
    ip = "198.51.100.8"
    main._api_queue_counts[ip] = 1
    try:
        response = client.post(
            "/api/decompile",
            json={"script": encoded_sample()},
            headers={"x-forwarded-for": ip},
        )
        assert response.status_code == 429
        assert response.headers["retry-after"] == "10"
        assert response.json() == {"error": "Too many queued requests for your IP"}
    finally:
        main._api_queue_counts.pop(ip, None)


def test_xapi_decompile_alias_uses_same_json_contract(monkeypatch):
    monkeypatch.setattr(main, "hybrid_luau_decompile", lambda *args, **kwargs: "-- Luau bytecode test source")
    response = client.post("/xapi/decompile", json={"script": encoded_sample()})
    assert response.status_code == 200
    assert isinstance(response.json()["data"], str)
    assert response.json()["queuePosition"] == 0


def test_cfg_rejects_non_luau_bytecode_with_client_error():
    bytecode = bytes([0x1B]) + b"Lua" + bytes([0x54]) + b"mock-bytecode"
    encoded = base64.b64encode(bytecode).decode("ascii")
    response = client.post("/api/cfg", json={"script": encoded})
    assert response.status_code == 422
    assert "only" in response.json()["detail"]


def test_non_api_decompile_engine_failure_uses_gateway_status(monkeypatch):
    from engines.luau_backends import EngineExecutionError

    def fail(*args, **kwargs):
        raise EngineExecutionError("private native stderr")

    monkeypatch.setattr(main, "hybrid_luau_decompile", fail)
    response = client.post("/decompile", json={"script": encoded_sample()})
    assert response.status_code == 502
    assert "private native stderr" not in response.text



def test_luau_source_text_gets_actionable_bytecode_error():
    response = client.post(
        "/luau/decompile",
        content=b"return game:GetService('Players')",
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 422
    assert "source text, not compiled bytecode" in response.json()["detail"]
    assert "ReleaseLuau" in response.json()["detail"]


def test_release_luau_api_reports_missing_native_binary(monkeypatch):
    monkeypatch.delenv("RELEASE_LUAU_COMMAND", raising=False)
    from engines import release_luau
    monkeypatch.setattr(release_luau, "_binary_path", lambda: None)
    response = client.post("/api/obfuscate", json={"source": "print('hello')"})
    assert response.status_code == 503
    assert "C++17" in response.json()["detail"]


def test_luau_raw_binary_transport_preserves_every_byte(monkeypatch):
    captured = {}
    payload = bytes([14, 0x00, 0xFF, 0x81, 0x7F, 0x0A])

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- raw binary accepted"

    monkeypatch.setattr(main, "hybrid_luau_decompile", fake_decompile)
    response = client.post(
        "/luau/decompile",
        content=payload,
        headers={
            "content-type": "application/octet-stream",
            "x-xynx-bytecode-length": str(len(payload)),
        },
    )
    assert response.status_code == 200
    assert response.text == "-- raw binary accepted"
    assert captured["data"] == payload


def test_luau_base64_transport_decodes_to_identical_bytes(monkeypatch):
    captured = {}
    payload = bytes([14, 0x00, 0xFF, 0x81, 0x7F, 0x0A])

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- base64 accepted"

    monkeypatch.setattr(main, "hybrid_luau_decompile", fake_decompile)
    response = client.post(
        "/luau/decompile",
        content=base64.b64encode(payload),
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 200
    assert response.text == "-- base64 accepted"
    assert captured["data"] == payload


def test_luau_raw_binary_transport_rejects_wrong_declared_length():
    payload = bytes([14, 0x00, 0xFF, 0x81, 0x7F])
    response = client.post(
        "/luau/decompile",
        content=payload,
        headers={
            "content-type": "application/octet-stream",
            "x-xynx-bytecode-length": str(len(payload) + 1),
        },
    )
    assert response.status_code == 400
    assert "Byte length mismatch" in response.json()["detail"]


def test_api_accepts_luau_bytecode_version_14(monkeypatch):
    captured = {}
    payload = bytes([14, 0x00, 0xFF, 0x81, 0x7F, 0x0A])

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- v14 accepted"

    monkeypatch.setattr(main, "hybrid_luau_decompile", fake_decompile)
    response = client.post(
        "/api/decompile",
        content=payload,
        headers={"content-type": "application/octet-stream"},
    )
    assert response.status_code == 200
    assert response.json()["data"] == "-- v14 accepted"
    assert captured["data"] == payload
