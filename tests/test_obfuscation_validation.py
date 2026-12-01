import subprocess

from engines import obfuscation_validation as validation


def test_analyze_rejects_empty_source():
    report = validation.analyze_luau_source("  ")
    assert report["compatible"] is False
    assert report["diagnostics"][0]["line"] == 1


def test_analyze_uses_native_parser_as_subset_gate(monkeypatch):
    monkeypatch.setattr(validation.shutil, "which", lambda _: None)
    monkeypatch.setattr(
        validation,
        "obfuscate_luau_source",
        lambda *a, **k: (_ for _ in ()).throw(validation.ReleaseLuauError("unsupported statement")),
    )
    report = validation.analyze_luau_source("while true do end")
    assert report["compatible"] is False
    assert report["astValidation"] == "unavailable"
    assert "unsupported statement" in report["diagnostics"][0]["message"]


def test_analyze_reports_official_compiler_location(monkeypatch, tmp_path):
    compiler = tmp_path / "luau-compile"
    compiler.write_text("fake", encoding="utf-8")
    monkeypatch.setenv("LUAU_COMPILE_BIN", str(compiler))
    monkeypatch.setattr(
        validation.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 1, b"", b"input.luau:4:7: Syntax error"),
    )
    report = validation.analyze_luau_source("bad")
    assert report["astValidation"] == "failed"
    assert report["diagnostics"][0]["line"] == 4
    assert report["diagnostics"][0]["column"] == 7


def test_analyze_passes_supported_source(monkeypatch):
    monkeypatch.setattr(validation.shutil, "which", lambda _: None)
    monkeypatch.setattr(validation, "obfuscate_luau_source", lambda *a, **k: ("output", "0123456789abcdef"))
    report = validation.analyze_luau_source("local n = 42; return n")
    assert report["compatible"] is True
    assert report["diagnostics"] == []
