import subprocess
from pathlib import Path
import pytest
from engines import release_luau

def test_release_luau_missing_native_binary_is_explicit(monkeypatch):
    monkeypatch.delenv("RELEASE_LUAU_COMMAND", raising=False)
    monkeypatch.setattr(release_luau, "_binary_path", lambda: None)
    assert release_luau.release_luau_status()["available"] is False
    with pytest.raises(release_luau.ReleaseLuauUnavailable, match="C\+\+17"):
        release_luau.obfuscate_luau_source("print('hello')")

def test_release_luau_uses_fresh_entropy_and_returns_output(monkeypatch):
    monkeypatch.setenv("RELEASE_LUAU_COMMAND", "fake-vm --input {input} --output {output} --seed {seed}")
    seeds = []
    def fake_run(argv, **kwargs):
        seeds.append(argv[argv.index("--seed") + 1])
        Path(argv[argv.index("--output") + 1]).write_text("-- randomized VM output\nreturn 123", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, b"", b"")
    monkeypatch.setattr(release_luau.subprocess, "run", fake_run)
    first, first_id = release_luau.obfuscate_luau_source("print('hello')")
    second, second_id = release_luau.obfuscate_luau_source("print('hello')")
    assert first == second and first.startswith("-- randomized VM")
    assert first_id != second_id and seeds[0] != seeds[1]

def test_release_luau_native_vm_compiles_supported_luau():
    if not release_luau.release_luau_status()["available"]:
        pytest.skip("native C++ binary is not built in this test environment")
    output, build_id = release_luau.obfuscate_luau_source("local n = 6 * 7\nprint(n)\nreturn n")
    assert "ReleaseLuau VM v1" in output
    assert "local C=" in output and "local B=" in output and "local O=" in output
    assert len(build_id) == 16
    second, second_id = release_luau.obfuscate_luau_source("local n = 6 * 7\nprint(n)\nreturn n")
    assert second != output and second_id != build_id

def test_release_luau_rejects_unsupported_luau_syntax():
    if not release_luau.release_luau_status()["available"]:
        pytest.skip("native C++ binary is not built in this test environment")
    with pytest.raises(release_luau.ReleaseLuauError, match="unsupported|expected|return"):
        release_luau.obfuscate_luau_source("if true then print('x') end")

def test_release_luau_rejects_implicit_global_assignment():
    if not release_luau.release_luau_status()["available"]:
        pytest.skip("native C++ binary is not built in this test environment")
    with pytest.raises(release_luau.ReleaseLuauError, match="declared local"):
        release_luau.obfuscate_luau_source("globalName = 42")

def test_release_luau_rejects_oversized_source():
    with pytest.raises(release_luau.ReleaseLuauError, match="1 MB"):
        release_luau.obfuscate_luau_source("x" * (release_luau.MAX_SOURCE_BYTES + 1))

def test_release_luau_rejects_invalid_protection_options():
    with pytest.raises(release_luau.ReleaseLuauError, match="level"):
        release_luau.obfuscate_luau_source("return 1", level=5)
    with pytest.raises(release_luau.ReleaseLuauError, match="anti_tamper"):
        release_luau.obfuscate_luau_source("return 1", anti_tamper="yes")

def test_release_luau_passes_protection_options_to_native_command(monkeypatch):
    monkeypatch.delenv("RELEASE_LUAU_COMMAND", raising=False)
    binary = Path("/tmp/fake-releaseluau")
    monkeypatch.setattr(release_luau, "_binary_path", lambda: binary)
    captured = {}
    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        Path(argv[argv.index("--output") + 1]).write_text("-- output\\nreturn 1", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, b"", b"")
    monkeypatch.setattr(release_luau.subprocess, "run", fake_run)
    release_luau.obfuscate_luau_source("return 1", level=4, anti_tamper=True)
    assert captured["argv"][captured["argv"].index("--level") + 1] == "4"
    assert captured["argv"][captured["argv"].index("--anti-tamper") + 1] == "1"


def test_native_vm_uses_distinct_constant_encodings_for_each_level():
    if not release_luau.release_luau_status()["available"]:
        pytest.skip("native C++ binary is not built in this test environment")
    import re
    outputs = {}
    for level in range(1, 5):
        output, _ = release_luau.obfuscate_luau_source(
            'local message = "benchmark-secret"\nprint(message)\nreturn message',
            level=level,
            anti_tamper=False,
        )
        outputs[level] = output
    for level, expected_mode in ((1, "0"), (2, "1"), (3, "2"), (4, "2")):
        assert re.search(r"local C=\{\{" + expected_mode + r",", outputs[level])
    assert "seen[v]" not in outputs[1]
    assert "seen[v]" in outputs[2]
    assert "Xynx integrity check failed" in outputs[3]
    assert "type(getfenv)" in outputs[4]


def test_native_vm_anti_tamper_enables_integrity_guards():
    if not release_luau.release_luau_status()["available"]:
        pytest.skip("native C++ binary is not built in this test environment")
    output, _ = release_luau.obfuscate_luau_source(
        "return 42", level=1, anti_tamper=True
    )
    assert "seen[v]" in output
    assert "Xynx integrity check failed" in output



def test_return_wrapper_wraps_vm_output(monkeypatch):
    monkeypatch.setenv("RELEASE_LUAU_COMMAND", "fake-vm --input {input} --output {output} --seed {seed}")
    def fake_run(argv, **kwargs):
        Path(argv[argv.index("--output") + 1]).write_text("-- VM body\nlocal C={}\nreturn 1", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, b"", b"")
    monkeypatch.setattr(release_luau.subprocess, "run", fake_run)
    output, _ = release_luau.obfuscate_luau_source("return 1", return_wrapper=True)
    assert output.startswith("return(function(...)\n")
    assert output.endswith("\nend)(...)")
    assert "local C={}" in output


def test_return_wrapper_is_opt_in(monkeypatch):
    monkeypatch.setenv("RELEASE_LUAU_COMMAND", "fake-vm --input {input} --output {output} --seed {seed}")
    def fake_run(argv, **kwargs):
        Path(argv[argv.index("--output") + 1]).write_text("return 1", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, b"", b"")
    monkeypatch.setattr(release_luau.subprocess, "run", fake_run)
    output, _ = release_luau.obfuscate_luau_source("return 1")
    assert output == "return 1"
