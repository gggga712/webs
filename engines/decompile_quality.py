"""Heuristics for detecting obviously degraded native Luau decompiler output."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

_EMPTY_IF = re.compile(r"\bif\b[^\n]*?\bthen\s*end\b", re.IGNORECASE)
_EMPTY_FUNCTION = re.compile(r"\bfunction\s+[A-Za-z_][A-Za-z0-9_:.]*\s*\([^)]*\)\s*end\b")
_EMPTY_LOOP = re.compile(r"\b(?:while\b[^\n]*?\bdo|for\b[^\n]*?\bdo)\s*end\b")
_GENERATED_LOCAL = re.compile(r"\blocal\s+(_[tv]\d+)\b")
_GENERATED_REF = re.compile(r"\b_[tv]\d+\b")
_FUNCTION = re.compile(r"\bfunction\b")
_FUNCTION_START = re.compile(r"(?m)^\s*(?:local\s+)?function\s+[A-Za-z_][A-Za-z0-9_:.]*\s*\([^)]*\)")
_CALL = re.compile(r"(?<![\w.])[A-Za-z_][A-Za-z0-9_]*\s*\(")


@dataclass(frozen=True)
class SourceQuality:
    empty_if_blocks: int
    empty_function_bodies: int
    empty_loop_bodies: int
    generated_local_names: int
    generated_name_references: int
    function_count: int
    stub_functions: int
    score: int
    warnings: tuple[str, ...]

    def to_dict(self) -> dict:
        result = asdict(self)
        result["warnings"] = list(self.warnings)
        return result


def assess_source_quality(source: str) -> SourceQuality:
    """Report source degradation indicators; this is not a semantic proof."""
    if not isinstance(source, str):
        source = ""
    empty_if = len(_EMPTY_IF.findall(source))
    empty_functions = len(_EMPTY_FUNCTION.findall(source))
    empty_loops = len(_EMPTY_LOOP.findall(source))
    generated_locals = len(set(_GENERATED_LOCAL.findall(source)))
    generated_refs = len(set(_GENERATED_REF.findall(source)))
    function_count = len(_FUNCTION.findall(source))

    # Inspect functions independently (local helpers as well as global and
    # method definitions such as ``function Module:run()``). The previous "next
    # function" boundary accidentally included the enclosing function's later
    # control flow.
    stub_functions = 0
    local_function = re.compile(
        # The body sits in a lookahead so the match is zero-width past the
        # header: nested functions are then still visited on their own instead
        # of being swallowed by the enclosing function's match.
        r"(?ms)^\s*(?:local\s+)?function\s+[A-Za-z_][A-Za-z0-9_:.]*\s*\([^)]*\)(?=\s*(?P<body>.*?)^\s*end\b)"
    )
    for match in local_function.finditer(source):
        body = match.group("body")
        local_lines = len(re.findall(r"(?m)^\s*local\s+", body))
        calls = len(_CALL.findall(body))
        control = len(re.findall(r"\b(?:if|for|while|repeat|return)\b", body))
        generated_aliases = len(_GENERATED_LOCAL.findall(body))
        if local_lines >= 2 and generated_aliases >= 2 and calls == 0 and control == 0:
            stub_functions += 1

    warnings: list[str] = []
    if empty_if:
        warnings.append("empty conditional branches detected")
    if empty_functions:
        warnings.append("empty function bodies detected")
    if empty_loops:
        warnings.append("empty loop bodies detected")
    if generated_refs >= 5:
        warnings.append("many generated temporary identifiers remain")
    if stub_functions:
        warnings.append("function bodies contain only temporary aliases and no calls")

    score = empty_if * 4 + empty_functions * 6 + empty_loops * 4 + stub_functions * 5
    if generated_refs >= 5:
        score += min(5, generated_refs - 4)
    if function_count and generated_locals >= 5:
        score += 1

    return SourceQuality(
        empty_if_blocks=empty_if,
        empty_function_bodies=empty_functions,
        empty_loop_bodies=empty_loops,
        generated_local_names=generated_locals,
        generated_name_references=generated_refs,
        function_count=function_count,
        stub_functions=stub_functions,
        score=score,
        warnings=tuple(warnings),
    )


def is_suspicious_source(source: str) -> bool:
    """Reject only strong signs of lost source, not generated names alone."""
    quality = assess_source_quality(source)
    return bool(
        quality.empty_if_blocks
        or quality.empty_function_bodies
        or quality.empty_loop_bodies
        or quality.stub_functions
    )
