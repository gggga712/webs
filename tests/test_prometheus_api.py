from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


def test_prometheus_api_returns_selected_preset(monkeypatch):
    def fake_obfuscate(source, *, filename, preset):
        assert source == "return 42"
        assert filename == "script.luau"
        assert preset == "Medium"
        return "return(function(...) return 42 end)(...)", "0123456789abcdef"

    monkeypatch.setattr(main, "obfuscate_with_prometheus", fake_obfuscate)
    response = client.post(
        "/api/obfuscate/prometheus",
        json={"source": "return 42", "filename": "script.luau", "preset": "Medium"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["engine"] == "Prometheus"
    assert payload["preset"] == "Medium"
    assert payload["target"] == "LuaU"
    assert payload["buildId"] == "0123456789abcdef"
    assert payload["data"].startswith("return(function")


def test_prometheus_api_maps_unavailable_engine_to_503(monkeypatch):
    def unavailable(*args, **kwargs):
        raise main.PrometheusUnavailable("LuaJIT is not installed")

    monkeypatch.setattr(main, "obfuscate_with_prometheus", unavailable)
    response = client.post("/api/obfuscate/prometheus", json={"source": "return 42"})
    assert response.status_code == 503
    assert "LuaJIT" in response.json()["detail"]


def test_prometheus_api_rejects_unknown_preset():
    response = client.post(
        "/api/obfuscate/prometheus",
        json={"source": "return 42", "preset": "Cff"},
    )
    assert response.status_code == 422


def test_engine_status_includes_prometheus(monkeypatch):
    monkeypatch.setattr(
        main,
        "prometheus_status",
        lambda: {"available": True, "engine": "Prometheus"},
    )
    response = client.get("/api/engines")
    assert response.status_code == 200
    assert response.json()["prometheus"]["available"] is True
