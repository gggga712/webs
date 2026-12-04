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

# Strings and comments are blanked before structural checks so text inside them
# can never look like code. One alternation keeps "--" inside a string literal
# from being mistaken for a comment (the string starts earlier and wins).
_NON_CODE = re.compile(
    r"--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]"
    r"|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'",
    re.DOTALL,
)
# Names the native decompilers invent for registers they could not resolve.
_LOST_REGISTER_NAME = re.compile(r"(?<![\w.:])(?:v\d+|tbl\d*|arg\d+)\b")
_LOCAL_DECL = re.compile(r"\blocal\s+(?!function\b)([^=\n]+)")
_LOCAL_FUNCTION_DECL = re.compile(r"\blocal\s+function\s+([A-Za-z_]\w*)")
_PARAM_DECL = re.compile(r"\bfunction\b[^()\n]*\(([^)]*)\)")
_FOR_IN_DECL = re.compile(r"\bfor\s+([^=\n]+?)\s+in\b")
_FOR_NUM_DECL = re.compile(r"\bfor\s+([A-Za-z_]\w*)\s*=")
_BROKEN_COMMA = re.compile(r",\s*(?:,|\bend\b|\Z)")
_PROVISIONAL_OPCODE_MAP = re.compile(r"provisional|opcode remapping applied", re.IGNORECASE)


def _scrub(source: str) -> str:
    return _NON_CODE.sub('""', source)


def _declared_names(code: str) -> set[str]:
    declared: set[str] = set(_LOCAL_FUNCTION_DECL.findall(code))
    lists = (
        _LOCAL_DECL.findall(code)
        + _PARAM_DECL.findall(code)
        + _FOR_IN_DECL.findall(code)
        + _FOR_NUM_DECL.findall(code)
    )
    for text in lists:
        for part in text.split(","):
            match = re.match(r"\s*([A-Za-z_]\w*)", part)
            if match:
                declared.add(match.group(1))
    return declared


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
    undeclared_names: int = 0
    syntax_errors: int = 0
    provisional_opcode_map: bool = False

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

    code = _scrub(source)
    # A name like v3 or tbl that is used but never declared means the engine lost
    # the register it came from; the result cannot run as written.
    undeclared = len(set(_LOST_REGISTER_NAME.findall(code)) - _declared_names(code))
    syntax_errors = len(_BROKEN_COMMA.findall(code))
    provisional_map = bool(_PROVISIONAL_OPCODE_MAP.search(source))

    warnings: list[str] = []
    if undeclared:
        warnings.append("variables are used but never defined")
    if syntax_errors:
        warnings.append("invalid syntax detected (dangling comma)")
    if provisional_map:
        warnings.append("engine reports a guessed opcode mapping; treat the output as unreliable")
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
    score += undeclared * 3 + syntax_errors * 8 + (3 if provisional_map else 0)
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
        undeclared_names=undeclared,
        syntax_errors=syntax_errors,
        provisional_opcode_map=provisional_map,
    )


def is_suspicious_source(source: str) -> bool:
    """Reject only strong signs of lost source, not generated names alone.

    A provisional opcode mapping is not rejected on its own: Roblox client
    bytecode legitimately carries one. It only raises the score, so a cleaner
    candidate from the other engine is preferred.
    """
    quality = assess_source_quality(source)
    return bool(
        quality.empty_if_blocks
        or quality.empty_function_bodies
        or quality.empty_loop_bodies
        or quality.stub_functions
        or quality.undeclared_names
        or quality.syntax_errors
    )
