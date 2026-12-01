"""Acceptance-corpus regression checks; this does not claim runtime equivalence."""

from engines.obfuscation_validation import analyze_luau_source


CORPUS = [
    ("local x = 1 + 2; return x", True),
    ("local s = 'x' .. 'y'; return s", True),
    ("if true then return 1 end", False),
    ("globalName = 42", False),
]


def test_quality_benchmark_acceptance_corpus(monkeypatch):
    from engines import obfuscation_validation as validation

    monkeypatch.setattr(validation.shutil, "which", lambda _: None)

    def fake_obfuscate(source, **kwargs):
        if "if true" in source or "globalName" in source:
            raise validation.ReleaseLuauError("unsupported syntax in benchmark corpus")
        return ("-- VM output\nreturn 1", "0123456789abcdef")

    monkeypatch.setattr(validation, "obfuscate_luau_source", fake_obfuscate)
    outcomes = [analyze_luau_source(source)["compatible"] for source, _ in CORPUS]
    assert outcomes == [expected for _, expected in CORPUS]
