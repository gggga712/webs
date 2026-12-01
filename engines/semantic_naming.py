"""Conservative semantic names for common Luau module/class patterns.

This is deliberately a source-level heuristic, not a claim to recover stripped
debug symbols. It only renames a table when the emitted source proves the
__index + .new + setmetatable class pattern, and only renames a constructor
temporary to self inside that constructor.
"""
from __future__ import annotations

import keyword
import re
from pathlib import Path


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LUA_KEYWORDS = {
    "and", "break", "do", "else", "elseif", "end", "false", "for", "function",
    "if", "in", "local", "nil", "not", "or", "repeat", "return", "then",
    "true", "until", "while",
}


def _module_identifier(filename: str | None) -> str | None:
    if not filename:
        return None
    stem = Path(filename).stem
    # Normalize common filenames while retaining a valid, readable identifier.
    stem = re.sub(r"[^A-Za-z0-9_]", "_", stem)
    if not stem or stem[0].isdigit():
        stem = "Module_" + stem
    if stem in _LUA_KEYWORDS:
        stem += "Module"
    return stem


def infer_semantic_names(source: str, filename: str | None = None, mode: str = "heuristic") -> str:
    """Rename only strongly-recognized module-class and constructor patterns."""
    if not isinstance(source, str) or not source or mode in {"raw", "debug-like", "off"}:
        return source
    if mode not in {"heuristic", "infer"}:
        return source

    module_name = _module_identifier(filename)
    if not module_name:
        return source
    declaration = re.compile(r"(?m)^(?P<indent>[ \t]*)local (?P<name>_t[0-9]+) = \{\}[ \t]*$")
    for match in list(declaration.finditer(source)):
        temporary = match.group("name")
        escaped = re.escape(temporary)
        # Require all three independent signals before assigning a class name.
        if not re.search(rf"(?m)^\s*{escaped}\.__index\s*=\s*{escaped}\s*$", source):
            continue
        if not re.search(rf"(?m)^\s*function\s+{escaped}\.new\s*\(", source):
            continue
        if not re.search(rf"setmetatable\s*\(\s*\{{\s*\}}\s*,\s*{escaped}\s*\)", source):
            continue
        if module_name != temporary and re.search(rf"\b{re.escape(module_name)}\b", source):
            continue

        source = re.sub(rf"\b{escaped}\b", module_name, source)

        # A constructor register is a self value only when it is initialized
        # from setmetatable({}, Class) inside this exact .new function.
        ctor = re.search(
            rf"(?m)^\s*function\s+{re.escape(module_name)}\.new\s*\([^\n]*\)\s*$",
            source,
        )
        if not ctor:
            continue
        next_method = re.search(r"(?m)^\s*function\s+[A-Za-z_][A-Za-z0-9_.:]*\s*\(", source[ctor.end():])
        body_end = ctor.end() + next_method.start() if next_method else len(source)
        body = source[ctor.end():body_end]
        receiver = re.search(
            rf"(?m)^\s*local\s+(_v[0-9]+)\s*=\s*setmetatable\s*\(\s*\{{\s*\}}\s*,\s*{re.escape(module_name)}\s*\)",
            body,
        )
        if receiver:
            receiver_name = receiver.group(1)
            body = re.sub(rf"\b{re.escape(receiver_name)}\b", "self", body)
            source = source[:ctor.end()] + body + source[body_end:]
        break

    return source
