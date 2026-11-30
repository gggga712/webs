import subprocess

import pytest

from engines import release_luau


def test_release_luau_requires_configured_vm(monkeypatch):
    monkeypatch.delenv("RELEASE_LUAU_COMMAND", raising=False)
    assert release_luau.release_luau_status()["available"] is False
    with pytest.raises(release_luau.ReleaseLuauUnavailable, match="not installed"):
        release_luau.obfuscate_luau_source("print('hello')")


def test_release_luau_uses_fresh_entropy_and_returns_output(monkeypatch):
    monkeypatch.setenv("RELEASE_LUAU_COMMAND", "fake-vm --input {input} --output {output} --seed {seed}")
    seeds = []

    def fake_run(argv, **kwargs):
        seed = argv[argv.index("--seed") + 1]
        seeds.append(seed)
        output_path = argv[argv.index("--output") + 1]
        with open(output_path, "w", encoding="utf-8") as stream:
            stream.write("-- randomized VM output\\nreturn 123")
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(release_luau.subprocess, "run", fake_run)
    first, first_id = release_luau.obfuscate_luau_source("print('hello')")
    second, second_id = release_luau.obfuscate_luau_source("print('hello')")
    assert first == second
    assert first.startswith("-- randomized VM")
    assert first_id != second_id
    assert seeds[0] != seeds[1]


def test_release_luau_rejects_oversized_source():
    with pytest.raises(release_luau.ReleaseLuauError, match="1 MB"):
        release_luau.obfuscate_luau_source("x" * (release_luau.MAX_SOURCE_BYTES + 1))
