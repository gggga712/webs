"""Conservative source feature report for the limited ReleaseLuau parser."""
from __future__ import annotations

import re
from typing import Any

_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("control_flow_if", re.compile(r"\bif\b"), "if/elseif/else blocks"),
    ("loops", re.compile(r"\b(?:for|while|repeat)\b"), "for/while/repeat loops"),
    ("function_declarations", re.compile(r"\bfunction\b"), "function declarations and closures"),
    ("table_constructors", re.compile(r"\{"), "table constructors"),
    ("table_indexing", re.compile(r"\[[^\]]+\]"), "table indexing"),
    ("property_assignment", re.compile(r"\.\s*[A-Za-z_]\w*\s*="), "property assignment"),
    ("method_assignment", re.compile(r":\s*[A-Za-z_]\w*\s*="), "method assignment"),
    ("compound_assignment", re.compile(r"(?:\+=|-=|\*=|/=|%=|\.\.=)"), "compound assignments"),
    ("type_annotations", re.compile(r":\s*(?:number|string|boolean|any|unknown|nil|[A-Z][A-Za-z0-9_.]*)\b(?=\s*(?:[=,)?|&{]))"), "Luau type annotations"),
    ("varargs", re.compile(r"\.\.\."), "varargs"),
    ("multiple_assignment", re.compile(r"\blocal\s+[A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)+\s*="), "multiple assignment"),
)


def analyze_luau_compatibility(source: str) -> dict[str, Any]:
    """Report likely syntax outside the current native compiler subset."""
    scrubbed = re.sub(r"--\[\[.*?\]\]", " ", source, flags=re.DOTALL)
    scrubbed = re.sub(r"--[^\n]*", " ", scrubbed)
    scrubbed = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', scrubbed)
    # Interpolated strings are detected separately before ordinary scrubbing.
    interpolated = re.search(chr(96) + r"[^" + chr(96) + r"]*\{", scrubbed) is not None
    found = [
        {"id": feature_id, "feature": label}
        for feature_id, pattern, label in _RULES
        if pattern.search(scrubbed)
    ]
    if interpolated:
        found.append({"id": "interpolated_strings", "feature": "interpolated strings"})
    return {
        "compiler": "ReleaseLuau native subset",
        "status": "likely_unsupported" if found else "within_known_subset",
        "supportedFeatures": [
            "local single-variable assignments",
            "arithmetic and comparisons",
            "string concatenation",
            "global function calls",
            "property reads and colon-method calls",
            "return",
            "number, string, boolean and nil literals",
        ],
        "likelyUnsupportedFeatures": found,
        "limitations": [
            "This scanner is heuristic and may miss syntax; it is not a complete Luau parser.",
            "A successful preflight does not guarantee compilation or Roblox runtime compatibility.",
            "The current compiler does not implement general control-flow bytecode, closures, or table constructors.",
        ],
    }
