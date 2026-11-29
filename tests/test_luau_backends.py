from engines import luau_backends


def test_python_fallback_is_always_available(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "python")
    monkeypatch.setattr(luau_backends, "python_decompile", lambda data, filename=None, options=None: "--!strict\nprint('ok')")
    assert luau_backends.decompile_luau(b"bytecode", filename="test.luau") == "--!strict\nprint('ok')"


def test_engine_status_marks_python_fallback(monkeypatch):
    monkeypatch.setenv("XYNX_JTE_DECOMPILER_BIN", "/missing/jte")
    monkeypatch.setenv("XYNX_PUMBAA_DECOMPILER_BIN", "/missing/pumbaa")
    status = luau_backends.engine_status()
    assert status["python"]["available"] is True
    assert status["xgladius_luauDec"]["available"] is False
