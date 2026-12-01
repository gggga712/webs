"""Conservative semantic naming for common decompiled Luau module patterns.

Names are inferred only from explicit source-path comments, supplied filenames,
and narrow structural patterns. This never claims to recover stripped debug info.
"""
from __future__ import annotations

import re
from pathlib import Path


_LUA_KEYWORDS = {
    "and", "break", "do", "else", "elseif", "end", "false", "for", "function",
    "if", "in", "local", "nil", "not", "or", "repeat", "return", "then",
    "true", "until", "while",
}


def _as_identifier(value: str) -> str | None:
    value = re.sub(r"[^A-Za-z0-9_]", "_", value.strip())
    if not value:
        return None
    if value[0].isdigit():
        value = "Module_" + value
    if value in _LUA_KEYWORDS:
        value += "Module"
    return value


def _module_identifier(filename: str | None) -> str | None:
    if not filename:
        return None
    return _as_identifier(Path(filename.replace("\\", "/")).stem)


def _script_path_identifier(source: str) -> str | None:
    """Extract the last ModuleScript name from a decompiler Script Path header."""
    match = re.search(r"(?m)^\s*--\s*Script Path:\s*(.*?)\s*$", source)
    if not match:
        return None
    path = match.group(1).rstrip(". ")
    # Roblox paths can contain method calls and quoted service names; only the
    # final dotted segment is used, never a string literal or an inferred API.
    final_segment = path.rsplit(".", 1)[-1].strip()
    identifier = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*$", final_segment)
    return _as_identifier(identifier.group(1)) if identifier else None


def _replace_identifier_tokens(source: str, old: str, new: str) -> str:
    """Replace a Luau identifier without changing comments or string contents."""
    if old == new:
        return source
    out: list[str] = []
    i = 0
    size = len(source)
    while i < size:
        # Line comments and long-bracket comments.
        if source.startswith("--", i):
            long_start = i + 2
            j = long_start
            while j < size and source[j] == "=":
                j += 1
            if j < size and source[j] == "[":
                close = "]" + ("=" * (j - long_start)) + "]"
                end = source.find(close, j + 1)
                end = size if end < 0 else end + len(close)
                out.append(source[i:end])
                i = end
            else:
                end = source.find("\n", i + 2)
                end = size if end < 0 else end
                out.append(source[i:end])
                i = end
            continue

        # Quoted and long-bracket strings.
        if source[i] in ("'", '"'):
            quote = source[i]
            start = i
            i += 1
            while i < size:
                if source[i] == "\\":
                    i = min(size, i + 2)
                elif source[i] == quote:
                    i += 1
                    break
                else:
                    i += 1
            out.append(source[start:i])
            continue
        if source[i] == "[":
            j = i + 1
            while j < size and source[j] == "=":
                j += 1
            if j < size and source[j] == "[":
                close = "]" + ("=" * (j - i - 1)) + "]"
                end = source.find(close, j + 1)
                end = size if end < 0 else end + len(close)
                out.append(source[i:end])
                i = end
                continue

        ch = source[i]
        if ch == "_" or ch.isalpha():
            start = i
            i += 1
            while i < size and (source[i] == "_" or source[i].isalnum()):
                i += 1
            token = source[start:i]
            out.append(new if token == old else token)
            continue

        out.append(ch)
        i += 1
    return "".join(out)


def _rename_returned_module_table(source: str, module_name: str) -> tuple[str, str | None]:
    """Rename a top-level returned table when its ModuleScript path is known."""
    declaration = re.compile(
        r"(?m)^(?P<indent>[ \t]*)local\s+(?P<name>_t[0-9]+)\s*=\s*\{(?:[ \t]*\})?[ \t]*$"
    )
    for match in declaration.finditer(source):
        temporary = match.group("name")
        escaped = re.escape(temporary)
        if len(re.findall(rf"(?m)^\s*local\s+{escaped}\b", source)) != 1:
            continue
        if not re.search(rf"(?m)^\s*return\s+{escaped}\s*;?\s*$", source):
            continue
        if not re.search(rf"(?m)^\s*function\s+{escaped}[.:][A-Za-z_]\w*\s*\(", source):
            continue
        # Avoid shadowing an existing local or an already-defined module table.
        if re.search(rf"\blocal\s+{re.escape(module_name)}\b", source):
            continue
        if re.search(rf"\bfunction\s+{re.escape(module_name)}[.:]", source):
            continue
        return _replace_identifier_tokens(source, temporary, module_name), temporary
    return source, None


def _rename_mock_module_parameter(source: str, module_name: str) -> str:
    """Rename a mock() parameter only when it is stored for require() lookup."""
    signature = re.compile(
        rf"(?m)^(?P<indent>[ \t]*)function\s+{re.escape(module_name)}:mock\s*"
        r"\(\s*(?P<parameter>_[p][0-9]+)\s*\)\s*$"
    )
    lines = source.splitlines(keepends=True)
    offsets: list[int] = []
    total = 0
    for line in lines:
        offsets.append(total)
        total += len(line)

    for line_index, line in enumerate(lines):
        match = signature.match(line.rstrip("\r\n"))
        if not match:
            continue
        indent = match.group("indent")
        parameter = match.group("parameter")
        end_index = None
        for candidate in range(line_index + 1, len(lines)):
            current = lines[candidate].rstrip("\r\n")
            if re.match(rf"^{re.escape(indent)}end\s*;?\s*(?:--.*)?$", current):
                end_index = candidate
                break
            if re.match(rf"^{re.escape(indent)}function\s+", current):
                break
        if end_index is None:
            continue
        start = offsets[line_index]
        end = offsets[end_index] + len(lines[end_index])
        block = source[start:end]
        stored_as_mock = re.search(
            rf"(?:{re.escape(module_name)}\.)?_mocks\s*\[\s*self\s*\]\s*=\s*{re.escape(parameter)}\b",
            block,
        )
        if not stored_as_mock:
            continue
        block = _replace_identifier_tokens(block, parameter, "mockModule")
        return source[:start] + block + source[end:]
    return source


def _code_tokens(source: str) -> list[tuple[str, int, int]]:
    """Tokenize identifiers/punctuation while skipping comments and literals."""
    tokens: list[tuple[str, int, int]] = []
    i = 0
    size = len(source)
    while i < size:
        if source[i].isspace():
            i += 1
            continue
        if source.startswith("--", i):
            long_start = i + 2
            j = long_start
            while j < size and source[j] == "=":
                j += 1
            if j < size and source[j] == "[":
                close = "]" + ("=" * (j - long_start)) + "]"
                end = source.find(close, j + 1)
                i = size if end < 0 else end + len(close)
            else:
                end = source.find("\n", i + 2)
                i = size if end < 0 else end
            continue
        if source[i] in ("'", '"'):
            quote = source[i]
            i += 1
            while i < size:
                if source[i] == "\\":
                    i = min(size, i + 2)
                elif source[i] == quote:
                    i += 1
                    break
                else:
                    i += 1
            continue
        if source[i] == "[":
            j = i + 1
            while j < size and source[j] == "=":
                j += 1
            if j < size and source[j] == "[":
                close = "]" + ("=" * (j - i - 1)) + "]"
                end = source.find(close, j + 1)
                i = size if end < 0 else end + len(close)
                continue
        start = i
        ch = source[i]
        if ch == "_" or ch.isalpha():
            i += 1
            while i < size and (source[i] == "_" or source[i].isalnum()):
                i += 1
            tokens.append((source[start:i], start, i))
        else:
            i += 1
            tokens.append((ch, start, i))
    return tokens


def _has_local_binding(source: str, name: str) -> bool:
    escaped = re.escape(name)
    return bool(
        re.search(rf"\blocal\s+(?:function\s+)?{escaped}\b", source)
        or re.search(rf"\bfunction\s*[^(]*\(\s*[^)]*\b{escaped}\b", source)
    )


def _rename_generated_local_aliases(source: str) -> str:
    """Rename generated locals only when their initializer proves the role."""
    service = re.compile(
        r"(?m)^\s*local\s+(?P<name>_v[0-9]+)\s*=\s*"
        r"game\s*:\s*GetService\s*\(\s*(['\"])(?P<service>[A-Za-z_][A-Za-z0-9_]*)\2\s*\)\s*;?\s*$"
    )
    candidates: list[tuple[str, str]] = [
        (match.group("name"), match.group("service"))
        for match in service.finditer(source)
    ]
    # Decompiled control-flow often splits a local's declaration from its
    # value assignment (for example: local _v3; if player then _v3 = player.Character
    # else _v3 = nil end). Infer only a single unambiguous known property source.
    for declaration in re.finditer(r"(?m)^\\s*local\\s+(_v[0-9]+)\\s*(?:--.*)?$", source):
        old = declaration.group(1)
        if len(re.findall(rf"(?m)^\\s*local\\s+{re.escape(old)}\\b", source)) != 1:
            continue
        for property_name, inferred in (
            ("LocalPlayer", "localPlayer"),
            ("Character", "character"),
            ("FindFirstChildOfClass", "findFirstChildOfClass"),
            ("engineInterface", "engineInterface"),
        ):
            assignments = re.findall(
                rf"(?m)^\\s*{re.escape(old)}\\s*=\\s*_[A-Za-z0-9_]+\\.{property_name}\\b",
                source,
            )
            if len(assignments) == 1:
                candidates.append((old, inferred))
                break

    alias_patterns = (
        (re.compile(r"(?m)^\s*local\s+(_v[0-9]+)\s*=\s*_[A-Za-z0-9_]+\.LocalPlayer\s*;?\s*$"), "localPlayer"),
        (re.compile(r"(?m)^\s*local\s+(_v[0-9]+)\s*=\s*_[A-Za-z0-9_]+\.Character\s*;?\s*$"), "character"),
        (re.compile(r"(?m)^\s*local\s+(_v[0-9]+)\s*=\s*_[A-Za-z0-9_]+\.engineInterface\s*;?\s*$"), "engineInterface"),
        (re.compile(r"(?m)^\s*local\s+(_v[0-9]+)\s*=\s*_[A-Za-z0-9_]+\.FindFirstChildOfClass\s*;?\s*$"), "findFirstChildOfClass"),
    )
    for pattern, inferred in alias_patterns:
        candidates.extend((match.group(1), inferred) for match in pattern.finditer(source))

    seen: set[str] = set()
    for old, new in candidates:
        if old in seen or old == new:
            continue
        seen.add(old)
        declarations = len(re.findall(rf"(?m)^\s*local\s+{re.escape(old)}\b", source))
        if declarations != 1 or _has_local_binding(source, new):
            continue
        source = _replace_identifier_tokens(source, old, new)
    return source


def _matching_function_end(tokens: list[tuple[str, int, int]], close_paren: int) -> int | None:
    """Find a function's matching end, accounting for nested Luau blocks."""
    stack = ["function"]
    i = close_paren + 1
    while i < len(tokens):
        value = tokens[i][0]
        if value == "function":
            stack.append("function")
        elif value == "if":
            stack.append("if")
        elif value in {"for", "while"}:
            stack.append("loop_pending")
        elif value == "repeat":
            stack.append("repeat")
        elif value == "do":
            if stack and stack[-1] == "loop_pending":
                stack[-1] = "loop"
            else:
                stack.append("do")
        elif value == "end":
            if stack and stack[-1] != "repeat":
                stack.pop()
                if not stack:
                    return i
        elif value == "until":
            if stack and stack[-1] == "repeat":
                stack.pop()
        i += 1
    return None


def _rename_returned_record_function_parameters(source: str) -> str:
    """Infer state parameters in returned update/cleanup record functions."""
    tokens = _code_tokens(source)
    replacements: list[tuple[int, int, str, str]] = []
    for i, (value, _, _) in enumerate(tokens):
        if value != "function" or i < 2:
            continue
        if tokens[i - 1][0] != "=" or not re.fullmatch(r"[A-Za-z_]\w*", tokens[i - 2][0]):
            continue
        field_name = tokens[i - 2][0]
        if field_name not in {"update", "cleanDirty"}:
            continue
        if i + 3 >= len(tokens) or tokens[i + 1][0] != "(" or tokens[i + 3][0] != ")":
            continue
        parameter = tokens[i + 2][0]
        if not re.fullmatch(r"_p[0-9]+", parameter):
            continue
        end_index = _matching_function_end(tokens, i + 3)
        if end_index is None:
            continue
        body_tokens = tokens[i + 4:end_index]
        has_engine_interface = any(
            body_tokens[j][0] == "." and j + 1 < len(body_tokens)
            and body_tokens[j + 1][0] == "engineInterface"
            for j in range(len(body_tokens))
        )
        if not has_engine_interface:
            continue

        body_start, body_end = tokens[i][1], tokens[end_index][2]
        body = source[body_start:body_end]
        if re.search(rf"\blocal\s+(?:function\s+)?{re.escape(parameter)}\b", body):
            continue
        nested_functions = [token for token in _code_tokens(body) if token[0] == "function"]
        if len(nested_functions) > 1:
            nested_has_shadow = False
            nested_tokens = _code_tokens(body)
            for k, token in enumerate(nested_tokens):
                if token[0] == "function" and k + 3 < len(nested_tokens):
                    if nested_tokens[k + 1][0] == "(" and nested_tokens[k + 2][0] == parameter:
                        nested_has_shadow = True
                        break
            if nested_has_shadow:
                continue
        replacements.append((body_start, body_end, parameter, "state"))

    for start, end, old, new in reversed(replacements):
        body = source[start:end]
        if _has_local_binding(body[len("function"):], new):
            continue
        body = _replace_identifier_tokens(body, old, new)
        source = source[:start] + body + source[end:]
    return source


def infer_semantic_names(source: str, filename: str | None = None, mode: str = "heuristic") -> str:
    """Apply narrowly scoped naming rules supported by the decompiled source."""
    if not isinstance(source, str) or not source or mode in {"raw", "debug-like", "off"}:
        return source
    if mode not in {"heuristic", "infer"}:
        return source

    source = _rename_generated_local_aliases(source)
    source = _rename_returned_record_function_parameters(source)

    # A Script Path comment is stronger than an upload filename such as
    # "script.luau"; explicit user filename is the fallback.
    module_name = _script_path_identifier(source) or _module_identifier(filename)
    if not module_name:
        return source

    source, renamed_table = _rename_returned_module_table(source, module_name)
    if renamed_table:
        source = _rename_mock_module_parameter(source, module_name)

    # Existing class/constructor recovery remains narrowly gated by all three
    # structural signals: __index, .new, and setmetatable({}, Class).
    declaration = re.compile(r"(?m)^(?P<indent>[ \t]*)local (?P<name>_t[0-9]+) = \{\}[ \t]*$")
    for match in list(declaration.finditer(source)):
        temporary = match.group("name")
        escaped = re.escape(temporary)
        if not re.search(rf"(?m)^\s*{escaped}\.__index\s*=\s*{escaped}\s*$", source):
            continue
        if not re.search(rf"(?m)^\s*function\s+{escaped}\.new\s*\(", source):
            continue
        if not re.search(rf"setmetatable\s*\(\s*\{{\s*\}}\s*,\s*{escaped}\s*\)", source):
            continue
        if re.search(rf"\blocal\s+{re.escape(module_name)}\b", source):
            continue

        source = _replace_identifier_tokens(source, temporary, module_name)

        ctor = re.search(
            rf"(?m)^\s*function\s+{re.escape(module_name)}\.new\s*\([^\n]*\)\s*$",
            source,
        )
        if not ctor:
            continue
        next_method = re.search(
            r"(?m)^\s*function\s+[A-Za-z_][A-Za-z0-9_.:]*\s*\(",
            source[ctor.end():],
        )
        body_end = ctor.end() + next_method.start() if next_method else len(source)
        body = source[ctor.end():body_end]
        receiver = re.search(
            rf"(?m)^\s*local\s+(_v[0-9]+)\s*=\s*setmetatable\s*\(\s*\{{\s*\}}\s*,\s*{re.escape(module_name)}\s*\)",
            body,
        )
        if receiver:
            receiver_name = receiver.group(1)
            body = _replace_identifier_tokens(body, receiver_name, "self")
            source = source[:ctor.end()] + body + source[body_end:]
        break

    return source
