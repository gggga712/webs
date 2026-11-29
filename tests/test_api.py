import base64
from pathlib import Path

from fastapi.testclient import TestClient

import main


client = TestClient(main.app)
SAMPLE = Path(__file__).parents[1] / "source-projects" / "xynx-decompiler" / "samples" / "test_hello.luauc"


def encoded_sample():
    return base64.b64encode(SAMPLE.read_bytes()).decode("ascii")


def test_health_reports_bundled_luau_parser():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["features"]["luau"] is True


def test_selected_api_decompile_contract():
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
    monkeypatch.setattr(main, "python_decompile", fake_decompile)
    response = client.post("/api/decompile", json={"script": encoded_sample()})
    assert response.status_code == 200
    assert captured["renamingType"] == "INFER"
    assert captured["upvalueComment"] is True
    assert captured["upvalueCommentInline"] is False
    assert captured["lineDefinedComment"] is True
    assert captured["resolveUnicode"] is True
    assert captured["parameterTypeAnnotations"] is True
