import pytest

from engines import luau_backends
from engines.luau_backends import EngineExecutionError, EngineUnavailableError


def test_engine_status_marks_python_as_analysis_only(monkeypatch):
    monkeypatch.setenv("XYNX_JTE_DECOMPILER_BIN", "/missing/jte")
    monkeypatch.setenv("XYNX_PUMBAA_DECOMPILER_BIN", "/missing/pumbaa")
    status = luau_backends.engine_status()
    assert status["python"]["available"] is True
    assert status["python"]["source_recovery"] is False
    assert status["primary"] == "none"


def test_default_luau_engine_order_prefers_v14_capable_jte(monkeypatch):
    monkeypatch.delenv("XYNX_LUAU_ENGINE_ORDER", raising=False)
    assert luau_backends._engine_order() == ["jte", "pumbaa"]


def test_falls_back_to_pumbaa_when_jte_fails(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/" + default)
    monkeypatch.setattr(
        luau_backends,
        "_run_jte",
        lambda binary, data: (_ for _ in ()).throw(RuntimeError("bad bytecode")),
    )
    monkeypatch.setattr(luau_backends, "_run_pumbaa", lambda binary, data: "print('from pumbaa')")
    assert luau_backends.decompile_luau(b"bytecode") == "print('from pumbaa')"


def test_no_native_engine_returns_actionable_503_error(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: None)
    monkeypatch.setattr(
        luau_backends,
        "python_decompile",
        lambda *args, **kwargs: pytest.fail("analysis parser must never be used as source recovery"),
        raising=False,
    )
    with pytest.raises(EngineUnavailableError, match="Dockerfile.http"):
        luau_backends.decompile_luau(b"bytecode")


def test_native_failure_banner_is_not_returned_as_luau_source():
    with pytest.raises(EngineExecutionError, match="reported a decompilation failure"):
        luau_backends._reject_failure_text(
            "--[[ Failed to decompile. Reason:\nDecompiler timed out\n]]",
            "Pumbaa",
        )


def test_native_failure_banner_falls_through_to_next_engine(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "pumbaa,jte")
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
    assert luau_backends.decompile_luau(b"bytecode") == "local result = 42"


def test_engine_timeout_is_configurable_and_bounded(monkeypatch):
    monkeypatch.setenv("XYNX_ENGINE_TIMEOUT", "240")
    assert luau_backends._engine_timeout() == 240
    monkeypatch.setenv("XYNX_ENGINE_TIMEOUT", "9999")
    assert luau_backends._engine_timeout() == 300
    monkeypatch.setenv("XYNX_ENGINE_TIMEOUT", "not-a-number")
    assert luau_backends._engine_timeout() == 120


def test_all_native_engines_failing_returns_execution_error(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/" + default)
    monkeypatch.setattr(
        luau_backends,
        "_run_jte",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("JTE failed")),
    )
    monkeypatch.setattr(
        luau_backends,
        "_run_pumbaa",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("Pumbaa failed")),
    )
    with pytest.raises(EngineExecutionError, match="All installed Luau decompilers failed"):
        luau_backends.decompile_luau(b"bytecode")


def test_native_value_error_falls_back_to_secondary_engine(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/" + default)

    def truncated_jte(binary, data):
        raise ValueError("Unexpected end of bytecode")

    monkeypatch.setattr(luau_backends, "_run_jte", truncated_jte)
    monkeypatch.setattr(
        luau_backends,
        "_run_pumbaa",
        lambda binary, data: "return game:GetService('Players')",
    )

    assert luau_backends.decompile_luau(b"realistic-bytecode") == "return game:GetService('Players')"


def test_all_native_value_errors_become_engine_execution_error(monkeypatch):
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/" + default)

    def truncated(*args, **kwargs):
        raise ValueError("Unexpected end of bytecode")

    monkeypatch.setattr(luau_backends, "_run_jte", truncated)
    monkeypatch.setattr(luau_backends, "_run_pumbaa", truncated)

    with pytest.raises(EngineExecutionError, match="All installed Luau decompilers failed"):
        luau_backends.decompile_luau(b"truncated-bytecode")


def test_standard_lua_value_error_is_reported_as_engine_failure(monkeypatch):
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/jte")
    monkeypatch.setattr(
        luau_backends,
        "_run_jte",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("Unexpected end of bytecode")),
    )

    with pytest.raises(EngineExecutionError, match="JTE could not decompile"):
        luau_backends.decompile_standard_lua(b"truncated-lua-bytecode")


def test_jte_error_includes_stdout_when_stderr_is_empty(monkeypatch):
    import subprocess
    from pathlib import Path

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=b"Unsupported Luau bytecode version 15",
            stderr=b"",
        )

    monkeypatch.setattr(luau_backends.subprocess, "run", fake_run)
    with pytest.raises(EngineExecutionError, match="Unsupported Luau bytecode version 15"):
        luau_backends._run_jte("/fake/jte", b"bytecode")



def test_prefers_richer_output_when_both_native_engines_succeed(monkeypatch):
    from engines import luau_backends

    weak = "local _t0 = {}\nfunction _t0.Run()\n local _v0 = _t0\nend\nreturn _t0"
    strong = "local Controller = {}\nfunction Controller.Run()\n if game:GetService('RunService'):IsClient() then\n  print('ready')\n end\n return true\nend\nreturn Controller"
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/" + default)
    monkeypatch.setattr(luau_backends, "_run_jte", lambda *args, **kwargs: weak)
    monkeypatch.setattr(luau_backends, "_run_pumbaa", lambda *args, **kwargs: strong)
    assert luau_backends.decompile_luau(b"bytecode") == strong


def test_equal_quality_preserves_configured_engine_order(monkeypatch):
    from engines import luau_backends

    jte_source = "local A = 1\nreturn A"
    pumbaa_source = "local B = 2\nreturn B"
    monkeypatch.setenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa")
    monkeypatch.setattr(luau_backends, "_resolve_binary", lambda env, default: "/fake/" + default)
    monkeypatch.setattr(luau_backends, "_run_jte", lambda *args, **kwargs: jte_source)
    monkeypatch.setattr(luau_backends, "_run_pumbaa", lambda *args, **kwargs: pumbaa_source)
    assert luau_backends.decompile_luau(b"bytecode") == jte_source
