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
