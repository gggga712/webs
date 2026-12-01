"""Conservative source-quality signals for comparing native decompiler outputs.

These heuristics never claim semantic correctness. They are used only to rank
successful outputs from multiple installed engines; ties preserve configured
engine order.
"""
from __future__ import annotations

import re

_TEMP = re.compile(r"\b(?:_[tvf]\d+|tmp\d+|r\d+)\b")
_LOCAL_TEMP_ONLY = re.compile(
    r"^\s*local\s+_[tvf]\d+\s*=\s*(?:_[A-Za-z0-9]+\.[A-Za-z_]\w*|_[tvf]\d+)\s*$"
)
_FUNCTION = re.compile(r"^\s*function\b")
_CONTROL = re.compile(r"\b(?:if|elseif|for|while|repeat|until|break|continue)\b")
_CALL = re.compile(r"\b[A-Za-z_]\w*(?:\.[A-Za-z_]\w*|:[A-Za-z_]\w*)*\s*\(")
_RETURN = re.compile(r"\breturn\b")


def score_luau_source(source: str) -> dict[str, int]:
    """Return transparent heuristic metrics and a 0..100 comparative score."""
    lines = [line for line in source.splitlines() if line.strip()]
    code_lines = [
        line for line in lines
        if not line.lstrip().startswith(("--",))
        and line.strip() not in {"end", "else", "then", "do"}
    ]
    functions = sum(bool(_FUNCTION.match(line)) for line in lines)
    temp_tokens = len(_TEMP.findall(source))
    identifiers = len(re.findall(r"\b[A-Za-z_]\w*\b", source))
    temp_ratio = temp_tokens / max(1, identifiers)
    calls = len(_CALL.findall(source))
    controls = len(_CONTROL.findall(source))
    returns = len(_RETURN.findall(source))

    # Flag only obviously skeletal functions: one or two executable lines,
    # each merely copying a generated temporary/property into another temp.
    skeletal = 0
    active_function_indent: list[tuple[int, int]] = []
    for line in lines:
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if _FUNCTION.match(line):
            active_function_indent.append((indent, 0))
            continue
        if not active_function_indent:
            continue
        while active_function_indent and indent <= active_function_indent[-1][0] and stripped == "end":
            fn_indent, statement_count = active_function_indent.pop()
            if statement_count <= 2:
                skeletal += 1
        if active_function_indent and stripped not in {"end", "else", "elseif", "then", "do"}:
            fn_indent, count = active_function_indent[-1]
            active_function_indent[-1] = (fn_indent, count + 1)

    score = 50
    score += min(15, len(code_lines))
    score += min(12, calls * 2)
    score += min(12, controls * 3)
    score += min(8, returns * 2)
    score -= min(20, round(temp_ratio * 35))
    score -= min(25, skeletal * 8)
    score = max(0, min(100, score))
    return {
        "score": score,
        "functions": functions,
        "skeletalFunctions": skeletal,
        "temporaryIdentifierRatioPercent": round(temp_ratio * 100),
        "calls": calls,
        "controlFlowStatements": controls,
        "returnStatements": returns,
    }
