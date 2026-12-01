"""Preflight validation and diagnostics for the intentionally limited ReleaseLuau subset."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from engines.release_luau import (
    ReleaseLuauError,
    ReleaseLuauUnavailable,
    obfuscate_luau_source,
)

MAX_SOURCE_BYTES = 1_000_000
_DIAGNOSTIC = re.compile(r"(?:^|:)(\d+):(\d+):\s*(.*)")


def _diagnostic(message: str) -> dict[str, object]:
    match = _DIAGNOSTIC.search(message)
    if match:
        return {"line": int(match.group(1)), "column": int(match.group(2)), "message": match.group(3).strip() or message}
    return {"line": 1, "column": 1, "message": message}


def analyze_luau_source(source: str, *, filename: str = "script.luau") -> dict[str, object]:
    """Validate Luau syntax with luau-compile when installed, then validate the VM subset.

    The native ReleaseLuau parser is the authoritative subset gate. The optional
    official compiler provides AST/syntax validation but does not widen that subset.
    """
    if not isinstance(source, str) or not source.strip():
        return {"compatible": False, "astValidation": "not-run", "diagnostics": [_diagnostic("Enter Luau source code first")]}
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        return {"compatible": False, "astValidation": "not-run", "diagnostics": [_diagnostic("Source exceeds the 1 MB obfuscation limit")]}
    ast_validation = "unavailable"
    compiler = os.getenv("LUAU_COMPILE_BIN") or shutil.which("luau-compile")
    if compiler and Path(compiler).exists():
        with tempfile.TemporaryDirectory(prefix="xynx-luau-ast-") as temp:
            path = Path(temp) / Path(filename).name
            path.write_text(source, encoding="utf-8")
            try:
                result = subprocess.run(
                    [compiler, "--binary", str(path)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, timeout=20, check=False,
                )
            except subprocess.TimeoutExpired:
                return {"compatible": False, "astValidation": "failed", "diagnostics": [_diagnostic("Luau AST validation timed out")]}
            except OSError:
                return {"compatible": False, "astValidation": "unavailable", "diagnostics": [_diagnostic("Luau compiler could not be started")]}
            if result.returncode != 0:
                detail = result.stderr.decode("utf-8", errors="replace").strip() or "Luau compiler rejected the source"
                return {"compatible": False, "astValidation": "failed", "diagnostics": [_diagnostic(line) for line in detail.splitlines()[:20]]}
            ast_validation = "passed"
    try:
        # This is a validation-only preflight. Generated output is discarded.
        obfuscate_luau_source(source, filename=filename)
    except ReleaseLuauUnavailable as exc:
        return {
            "compatible": False,
            "engineAvailable": False,
            "astValidation": ast_validation,
            "diagnostics": [_diagnostic(str(exc))],
        }
    except ReleaseLuauError as exc:
        return {
            "compatible": False,
            "engineAvailable": True,
            "astValidation": ast_validation,
            "diagnostics": [_diagnostic(str(exc))],
            "supportedSubset": [
                "local assignments", "arithmetic", "comparisons", "concatenation",
                "function calls", "return", "numbers", "strings", "booleans", "nil",
            ],
        }
    return {
        "compatible": True,
        "engineAvailable": True,
        "engineAvailable": True,
        "astValidation": ast_validation,
        "diagnostics": [],
        "supportedSubset": [
            "local assignments", "arithmetic", "comparisons", "concatenation",
            "function calls", "return", "numbers", "strings", "booleans", "nil",
        ],
    }
