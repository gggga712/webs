""""Heuristics for detecting obviously degraded native Luau decompiler output."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

_EMPTY_IF = re.compile(r"\\bif\\b[^\\n]*?\\bthen\\s*end\\b", re.IGNORECASE)
_EMPTY_FUNCTION = re.compile(r"\\bfunction\\s+[A-Za-z_][A-Za-z0-9_:.]*\\s*\\([^)]*\\)\\s*end\\b")
_EMPTY_LOOP = re.compile(r"\\b(?:while\\b[^\\n]*?\\bdo|for\\b[^\\n]*?\\bdo)\\s*end\\b")
_GENERATED_LOCAL = re.compile(r"\\blocal\\s+(_[tv]\\d+)\\b")
_GENERATED_REF = re.compile(r"\\b_[tv]\\d+\\b")
_FUNCTION = re.compile(r"\\bfunction\\b")
_FUNCTION_START = re.compile(
    r"(?m)^(?P<indent>[ \\t]*)(?:local[ \\t]+)?function[ \\t]+"
    r"[A-Za-z_][A-Za-z0-9_:.]*[ \\t]*\\([^)]*\\)"
)
_CALL = re.compile(r"(?<![\\w.])[A-Za-z_][A-Za-z0-9_]*\\s*\\(")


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


def _function_body(source: str, match: re.Match[str], lines: list[str]) -> str:
    """Extract a conventionally indented function body for quality heuristics."""
    start_line = source.count("\\n", 0, match.start())
    line_start = source.rfind("\\n", 0, match.start()) + 1
    header_tail = lines[start_line][match.end() - line_start :]
    body_lines = [header_tail]
    base_indent = len(match.group("indent").expandtabs(4))

    for line in lines[start_line + 1 :]:
        stripped = line.lstrip(" \\t")
        indent = len(line) - len(stripped)
        if indent <= base_indent and re.match(r"end\\b", stripped):
            break
        body_lines.append(line)
    return "\\n".join(body_lines)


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

    # Inspect named and local functions independently. Restricting this to
    # "local function" missed ordinary methods such as function Module:run().
    stub_functions = 0
    lines = source.splitlines()
    for match in _FUNCTION_START.finditer(source):
        body = _function_body(source, match, lines)
        local_lines = len(re.findall(r"(?m)^[ \\t]*local[ \\t]+", body))
        calls = len(_CALL.findall(body))
        control = len(re.findall(r"\\b(?:if|for|while|repeat|return)\\b", body))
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
"