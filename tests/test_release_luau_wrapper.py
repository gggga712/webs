import subprocess
from pathlib import Path

from engines import release_luau


def test_return_wrapper_wraps_vm_output(monkeypatch):
    monkeypatch.setenv(
        "RELEASE_LUAU_COMMAND",
        "fake-vm --input {input} --output {output} --seed {seed}",
    )

    def fake_run(argv, **kwargs):
        Path(argv[argv.index("--output") + 1]).write_text(
            "-- VM body\nlocal C={}\nreturn 1", encoding="utf-8"
        )
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(release_luau.subprocess, "run", fake_run)
    output, _ = release_luau.obfuscate_luau_source("return 1", return_wrapper=True)
    assert output.startswith("return(function(...)\n")
    assert output.endswith("\nend)(...)")
    assert "local C={}" in output


def test_return_wrapper_is_opt_in(monkeypatch):
    monkeypatch.setenv(
        "RELEASE_LUAU_COMMAND",
        "fake-vm --input {input} --output {output} --seed {seed}",
    )

    def fake_run(argv, **kwargs):
        Path(argv[argv.index("--output") + 1]).write_text(
            "return 1", encoding="utf-8"
        )
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(release_luau.subprocess, "run", fake_run)
    output, _ = release_luau.obfuscate_luau_source("return 1")
    assert output == "return 1"
