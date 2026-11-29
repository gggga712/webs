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


def test_falls_back_when_primary_native_engine_fails(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa,python")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/" + default)
    monkeypatch.setattr(luau_backends, "_run_jte", lambda binary, data: (_ for _ in ()).throw(RuntimeError("bad bytecode")))
    monkeypatch.setattr(luau_backends, "_run_pumbaa", lambda binary, data: "print('from pumbaa')")
    monkeypatch.setattr(luau_backends, "python_decompile", lambda *args, **kwargs: "python fallback")
    assert luau_backends.decompile_luau(b"bytecode") == "print('from pumbaa')"


def test_falls_back_to_python_when_native_engines_are_missing(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa,python")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: None)
    monkeypatch.setattr(luau_backends, "python_decompile", lambda *args, **kwargs: "python fallback")
    assert luau_backends.decompile_luau(b"bytecode") == "python fallback"

def test_native_failure_banner_is_not_returned_as_luau_source():
    import pytest
    from engines.luau_backends import EngineExecutionError

    with pytest.raises(EngineExecutionError, match="reported a decompilation failure"):
        luau_backends._reject_failure_text(
            "--[[ Failed to decompile. Reason:\nDecompiler timed out\n]]",
            "Pumbaa",
        )


def test_luau_native_failure_banner_falls_through_to_next_engine(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "pumbaa,jte,python")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/" + default)
    monkeypatch.setattr(
        luau_backends,
        "_run_pumbaa",
        lambda binary, data: luau_backends._reject_failure_text(
            "--[[ Failed to decompile. Reason: Decompiler timed out ]]",
            "Pumbaa",
        ),
    )
    monkeypatch.setattr(luau_backends, "_run_jte", lambda binary, data: "local result = 42")
    monkeypatch.setattr(luau_backends, "python_decompile", lambda *args, **kwargs: "python fallback")

    assert luau_backends.decompile_luau(b"bytecode") == "local result = 42"


def test_engine_timeout_is_configurable_and_bounded(monkeypatch):
    monkeypatch.setenv("XYNX_ENGINE_TIMEOUT", "240")
    assert luau_backends._engine_timeout() == 240
    monkeypatch.setenv("XYNX_ENGINE_TIMEOUT", "9999")
    assert luau_backends._engine_timeout() == 300
    monkeypatch.setenv("XYNX_ENGINE_TIMEOUT", "not-a-number")
    assert luau_backends._engine_timeout() == 120


def test_default_luau_engine_order_prefers_native_decompiler(monkeypatch):
    monkeypatch.delenv("XYNX_LUAU_ENGINE_ORDER", raising=False)
    assert luau_backends._engine_order() == ["pumbaa", "jte", "python"]
