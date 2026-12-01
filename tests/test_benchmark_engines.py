import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from tools import benchmark_engines


def test_resolve_binary_returns_none_for_missing_absolute_path(tmp_path):
    missing = tmp_path / "missing-engine"
    assert benchmark_engines.resolve_binary("XYNX_TEST_ENGINE", str(missing)) is None


def test_run_jte_uses_output_file_contract(tmp_path, monkeypatch):
    def fake_run(command, **kwargs):
        input_path = Path(command[1])
        output_path = Path(command[2])
        assert input_path.read_bytes() == b"bytecode"
        assert command[3:] == ["--decompile"]
        output_path.write_text("return 42\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")

    monkeypatch.setattr(benchmark_engines.subprocess, "run", fake_run)
    source, elapsed, stderr = benchmark_engines.run_engine("jte", "/fake/jte", b"bytecode", 5)
    assert source == "return 42\n"
    assert elapsed >= 0
    assert stderr == ""


def test_run_jte_fails_if_output_file_missing(monkeypatch):
    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=b"looks valid", stderr=b"")

    monkeypatch.setattr(benchmark_engines.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="did not create its output file"):
        benchmark_engines.run_engine("jte", "/fake/jte", b"bytecode", 5)


def test_run_pumbaa_uses_stdout(monkeypatch):
    def fake_run(command, **kwargs):
        assert command == ["/fake/pumbaa", command[1]]
        return subprocess.CompletedProcess(command, 0, stdout=b"return 7\n", stderr=b"")

    monkeypatch.setattr(benchmark_engines.subprocess, "run", fake_run)
    source, elapsed, stderr = benchmark_engines.run_engine("pumbaa", "/fake/pumbaa", b"bytecode", 5)
    assert source == "return 7\n"
    assert elapsed >= 0
    assert stderr == ""


def test_run_engine_rejects_failure_banner(monkeypatch):
    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=b"--[[ Failed to decompile. Reason: timeout ]]", stderr=b"")

    monkeypatch.setattr(benchmark_engines.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="failure banner"):
        benchmark_engines.run_engine("pumbaa", "/fake/pumbaa", b"bytecode", 5)


def test_run_engine_rejects_nonzero_exit(monkeypatch):
    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 2, stdout=b"", stderr=b"bad bytecode")

    monkeypatch.setattr(benchmark_engines.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="exit=2"):
        benchmark_engines.run_engine("pumbaa", "/fake/pumbaa", b"bytecode", 5)


def test_run_engine_propagates_timeout(monkeypatch):
    def fake_run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 5)

    monkeypatch.setattr(benchmark_engines.subprocess, "run", fake_run)
    with pytest.raises(subprocess.TimeoutExpired):
        benchmark_engines.run_engine("pumbaa", "/fake/pumbaa", b"bytecode", 5)

def test_verify_semantics_passes_when_runtime_outputs_match(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark_engines, "ROOT", tmp_path)
    fixture_root = tmp_path / "tests" / "fixtures" / "engine_benchmark"
    source = fixture_root / "source" / "luau-basic-arithmetic.luau"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("print(42)\n", encoding="utf-8")
    monkeypatch.setattr(benchmark_engines, "resolve_binary", lambda env, default: "/fake/luau")
    monkeypatch.setattr(
        benchmark_engines,
        "run_runtime",
        lambda runtime, path: (0, b"42\n", b""),
    )
    result = benchmark_engines.verify_semantics(
        {"dialect": "luau", "source": "source/luau-basic-arithmetic.luau"},
        "print(42)\n",
    )
    assert result["status"] == "semantic_pass"


def test_verify_semantics_reports_mismatch(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark_engines, "ROOT", tmp_path)
    fixture_root = tmp_path / "tests" / "fixtures" / "engine_benchmark"
    source = fixture_root / "source" / "luau-basic-arithmetic.luau"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("print(42)\n", encoding="utf-8")
    monkeypatch.setattr(benchmark_engines, "resolve_binary", lambda env, default: "/fake/luau")
    calls = iter([(0, b"42\n", b""), (0, b"41\n", b"")])
    monkeypatch.setattr(benchmark_engines, "run_runtime", lambda runtime, path: next(calls))
    result = benchmark_engines.verify_semantics(
        {"dialect": "luau", "source": "source/luau-basic-arithmetic.luau"},
        "print(41)\n",
    )
    assert result["status"] == "semantic_mismatch"



def test_required_v14_jte_fixture_fails_when_jte_is_not_semantically_correct():
    from tools.benchmark_engines import validate_required_engine_results

    fixtures = [{
        "id": "luau-v14-fastpcall",
        "required_engines": ["jte"],
        "require_semantic_pass": True,
    }]
    rows = [{
        "results": {
            "jte": {
                "status": "ok",
                "semantic": {"status": "semantic_mismatch"},
            }
        }
    }]
    failures = validate_required_engine_results(fixtures, rows)
    assert failures == ["luau-v14-fastpcall: required engine jte failed semantic round-trip"]


def test_required_v14_jte_fixture_passes_only_with_semantic_round_trip():
    from tools.benchmark_engines import validate_required_engine_results

    fixtures = [{
        "id": "luau-v14-fastpcall",
        "required_engines": ["jte"],
        "require_semantic_pass": True,
    }]
    rows = [{
        "results": {
            "jte": {
                "status": "ok",
                "semantic": {"status": "semantic_pass"},
            }
        }
    }]
    assert validate_required_engine_results(fixtures, rows) == []
