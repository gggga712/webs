"""Heuristic regression benchmark for ReleaseLuau obfuscation.

This measures static source leakage and configured integrity features. It does
not claim that client-side code is impossible to reverse engineer.
"""
from __future__ import annotations

import re
from typing import Any

from engines.release_luau import obfuscate_luau_source, ReleaseLuauError, ReleaseLuauUnavailable

_STRING_RE = re.compile(r"""(['"])((?:\\.|(?!\\1).)*?)\\1""", re.DOTALL)
_IDENTIFIER_RE = re.compile(r"\\b[A-Za-z_][A-Za-z0-9_]*\\b")
_KEYWORDS = {
    "and", "break", "continue", "do", "else", "elseif", "end", "export",
    "false", "for", "function", "if", "in", "local", "nil", "not", "or",
    "repeat", "return", "then", "true", "type", "typeof", "until", "while",
}


def _source_signals(source: str, output: str) -> dict[str, Any]:
    literals = []
    for match in _STRING_RE.finditer(source):
        value = match.group(2)
        if value and value not in literals:
            literals.append(value)
    identifiers = sorted({
        name for name in _IDENTIFIER_RE.findall(source)
        if name not in _KEYWORDS and len(name) > 1
    })
    leaked_literals = [value for value in literals if value in output]
    leaked_identifiers = [name for name in identifiers if re.search(r"\\b" + re.escape(name) + r"\\b", output)]
    return {
        "stringLiteralCount": len(literals),
        "visibleStringLiterals": leaked_literals,
        "sourceIdentifierCount": len(identifiers),
        "visibleSourceIdentifiers": leaked_identifiers,
        "sourceTextVisible": source.strip() in output,
    }


def run_obfuscation_benchmark(source: str, filename: str = "benchmark.luau") -> dict[str, Any]:
    """Build all 8 level/anti-tamper combinations and report transparent heuristics."""
    results = []
    for level in range(1, 5):
        for anti_tamper in (False, True):
            output, build_id = obfuscate_luau_source(
                source, filename=filename, level=level, anti_tamper=anti_tamper
            )
            signals = _source_signals(source, output)
            integrity_markers = {
                "opcodeMapGuard": "seen[v]" in output and "#O~=22" in output,
                "bytecodeChecksum": "Xynx integrity check failed" in output and "#B~=" in output,
                "runtimeEnvironmentGuard": "type(getfenv)" in output,
            }
            results.append({
                "level": level,
                "antiTamper": anti_tamper,
                "buildId": build_id,
                "outputBytes": len(output.encode("utf-8")),
                "vmPresent": "ReleaseLuau VM v1" in output and "local B=" in output and "local O=" in output,
                "sourceSignals": signals,
                "integrity": integrity_markers,
            })
    return {
        "ok": True,
        "benchmark": "Xynx Anti-Skid / Deobfuscation Benchmark",
        "method": "static heuristic checks; no decompiler or Roblox runtime is executed",
        "results": results,
        "dynamicAnalysis": {
            "status": "not_run",
            "reason": "Dynamic tracing requires execution in a compatible Roblox/Luau runtime.",
        },
        "securityNotes": [
            "A client-side VM can be inspected and instrumented by its owner.",
            "Runtime checks increase tamper visibility but do not prevent tracing or patching.",
            "Do not embed master secrets or server credentials in generated client scripts.",
            "Visible-literal checks are heuristics, not proof that source logic cannot be reconstructed.",
        ],
    }
