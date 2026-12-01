import subprocess
from pathlib import Path

import pytest

from engines import prometheus_obfuscator as prometheus


def test_prometheus_status_requires_source_and_luajit(monkeypatch, tmp_path):
    monkeypatch.setattr(prometheus, "_prometheus_dir", lambda: tmp_path)
    monkeypatch.setattr(prometheus, "_luajit_binary", lambda: None)
    status = prometheus.prometheus_status()
    assert status["available"] is False
    assert "LuaJIT" in status["error"]


def test_prometheus_rejects_empty_source_oversize_and_invalid_preset():
    with pytest.raises(prometheus.PrometheusError, match="Enter Luau"):
        prometheus.obfuscate_with_prometheus(" ")
    with pytest.raises(prometheus.PrometheusError, match="1 MB"):
        prometheus.obfuscate_with_prometheus("x" * (prometheus.MAX_SOURCE_BYTES + 1))
    with pytest.raises(prometheus.PrometheusError, match="Weak, Medium, or Strong"):
        prometheus.obfuscate_with_prometheus("return 1", preset="Cff")


def test_prometheus_runs_pinned_cli_in_luau_mode(monkeypatch, tmp_path):
    (tmp_path / "LICENSE").write_text("license", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "cli.lua").write_text("-- test cli", encoding="utf-8")
    monkeypatch.setattr(prometheus, "_prometheus_dir", lambda: tmp_path)
    monkeypatch.setattr(prometheus, "_luajit_binary", lambda: "/usr/bin/luajit")

    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        output_path = Path(command[command.index("--out") + 1])
        assert Path(command[-1]).is_file()
        output_path.write_text("return(function(...) return 42 end)(...)", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, b"done", b"")

    monkeypatch.setattr(prometheus.subprocess, "run", fake_run)
    output, build_id = prometheus.obfuscate_with_prometheus(
        "return 42", filename="Player Module.luau", preset="Medium"
    )

    command = captured["command"]
    assert command[0] == "/usr/bin/luajit"
    assert command[1].endswith("src/cli.lua")
    assert command[command.index("--preset") + 1] == "Medium"
    assert "--LuaU" in command
    assert command[-1].endswith("Player Module.luau")
    assert captured["kwargs"]["shell"] is False
    assert captured["kwargs"]["cwd"] == str(tmp_path)
    assert output.startswith("return(function")
    assert len(build_id) == 16


def test_prometheus_nonzero_exit_returns_actionable_error(monkeypatch, tmp_path):
    (tmp_path / "LICENSE").write_text("license", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "cli.lua").write_text("-- test cli", encoding="utf-8")
    monkeypatch.setattr(prometheus, "_prometheus_dir", lambda: tmp_path)
    monkeypatch.setattr(prometheus, "_luajit_binary", lambda: "/usr/bin/luajit")
    monkeypatch.setattr(
        prometheus.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 1, b"", b"parse failed"),
    )
    with pytest.raises(prometheus.PrometheusError, match="parse failed"):
        prometheus.obfuscate_with_prometheus("return 42")


def test_prometheus_missing_output_is_rejected(monkeypatch, tmp_path):
    (tmp_path / "LICENSE").write_text("license", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "cli.lua").write_text("-- test cli", encoding="utf-8")
    monkeypatch.setattr(prometheus, "_prometheus_dir", lambda: tmp_path)
    monkeypatch.setattr(prometheus, "_luajit_binary", lambda: "/usr/bin/luajit")
    monkeypatch.setattr(
        prometheus.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, b"", b""),
    )
    with pytest.raises(prometheus.PrometheusError, match="did not create"):
        prometheus.obfuscate_with_prometheus("return 42")
