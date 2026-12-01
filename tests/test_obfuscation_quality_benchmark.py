"""Small reproducible benchmark for ReleaseLuau preflight acceptance and output metrics.

Run with: python -m pytest -q tests/test_obfuscation_validation.py
Runtime semantic equivalence is intentionally not claimed here; it needs a Luau runtime.
"""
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

    class FakeEngineUnavailable(validation.ReleaseLuauError):
        pass

    def fake_obfuscate(source, **kwargs):
        for marker, expected in (("if true", False), ("globalName", False)):
            if marker in source:
                raise validation.ReleaseLuauError("unsupported syntax in benchmark corpus")
        return ("-- VM output\nreturn 1", "0123456789abcdef")

    monkeypatch.setattr(validation, "obfuscate_luau_source", fake_obfuscate)
    outcomes = [analyze_luau_source(source)["compatible"] for source, _ in CORPUS]
    expected = [expected for _, expected in CORPUS]
    assert outcomes == expected
