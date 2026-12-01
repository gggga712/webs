"""Conservative, token-aware Luau source transforms.

Identifier mangling is intentionally omitted until a scope-aware Luau AST is
available; global text replacement can break globals, properties and closures.
"""
from __future__ import annotations

import re

MAX_SOURCE_BYTES = 1_000_000
_NUMBER = re.compile(r"(?:0[xX][0-9A-Fa-f]+(?:\.[0-9A-Fa-f]*)?(?:[pP][+-]?\d+)?|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)")


class SourceTransformError(ValueError):
    pass


def _long_bracket_end(source: str, start: int) -> int | None:
    if start >= len(source) or source[start] != "[":
        return None
    i = start + 1
    while i < len(source) and source[i] == "=":
        i += 1
    if i < len(source) and source[i] == "[":
        close = "]" + ("=" * (i - start - 1)) + "]"
        end = source.find(close, i + 1)
        return len(source) if end < 0 else end + len(close)
    return None


def transform_luau_source(source: str, *, minify: bool = False, mask_numbers: bool = False, encode_strings: bool = False) -> tuple[str, dict[str, int]]:
    if not isinstance(source, str) or not source.strip():
        raise SourceTransformError("Enter Luau source code first")
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise SourceTransformError("Source exceeds the 1 MB transform limit")
    if not all(isinstance(value, bool) for value in (minify, mask_numbers, encode_strings)):
        raise SourceTransformError("Transform options must be booleans")

    out: list[str] = []
    removed_comments = 0
    masked_numbers = 0
    encoded_strings = 0
    i = 0
    pending_space = False

    def emit_space() -> None:
        nonlocal pending_space
        if pending_space and out and out[-1] not in (" ", "\n", "\r", "\t"):
            out.append(" ")
        pending_space = False

    while i < len(source):
        ch = source[i]

        if ch in ("'", '"'):
            emit_space()
            start = i
            quote = ch
            i += 1
            while i < len(source):
                if source[i] == "\\":
                    i += 2
                    continue
                if source[i] == quote:
                    i += 1
                    break
                i += 1
            literal = source[start:i]
            raw = literal[1:-1]
            # Only encode simple printable ASCII literals. Escaped, multiline,
            # and non-ASCII strings are preserved byte-for-byte.
            if encode_strings and i > start + 1 and all(32 <= ord(char) <= 126 and char != "\\" for char in raw):
                out.append("string.char(" + ",".join(str(ord(char)) for char in raw) + ")")
                encoded_strings += 1
            else:
                out.append(literal)
            continue

        if ch == "[":
            end = _long_bracket_end(source, i)
            if end is not None:
                emit_space()
                out.append(source[i:end])
                i = end
                continue

        if source.startswith("--", i):
            long_end = _long_bracket_end(source, i + 2)
            removed_comments += 1
            if long_end is not None:
                segment = source[i:long_end]
                newlines = segment.count("\n")
                if newlines:
                    out.append("\n" * newlines)
                else:
                    pending_space = True
                i = long_end
                continue
            end = source.find("\n", i + 2)
            if end < 0:
                i = len(source)
            else:
                out.append("\n")
                i = end + 1
            continue

        if ch.isspace():
            if ch in ("\n", "\r"):
                out.append(ch)
                pending_space = False
            else:
                pending_space = True
            i += 1
            continue

        previous = source[i - 1] if i else ""
        starts_number = ch.isdigit() or (ch == "." and i + 1 < len(source) and source[i + 1].isdigit())
        if mask_numbers and starts_number and not (previous.isalnum() or previous == "_"):
            match = _NUMBER.match(source, i)
            if match:
                emit_space()
                token = match.group(0)
                end = match.end()
                # Avoid consuming the first dot of Luau concatenation (`1..x`).
                if token.endswith(".") and end < len(source) and source[end] == ".":
                    token = token[:-1]
                    end -= 1
                if end < len(source) and (source[end].isalnum() or source[end] == "_"):
                    out.append(token)
                else:
                    out.append("(" + token + ")")
                    masked_numbers += 1
                i = end
                continue

        emit_space()
        out.append(ch)
        i += 1

    result = "".join(out)
    if minify:
        result = re.sub(r"[ \t]+", " ", result)
        result = re.sub(r" *\n *", "\n", result)
    return result, {"commentsRemoved": removed_comments, "numbersMasked": masked_numbers, "stringsEncoded": encoded_strings}
