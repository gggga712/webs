"""Hybrid Luau decompiler runner.

Native engines perform source recovery. The Python parser is analysis-only and
must never be presented as recovered source.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from engines.semantic_naming import infer_semantic_names
from engines.decompile_quality import assess_source_quality, is_suspicious_source


def _engine_timeout() -> int:
    try:
        return min(300, max(10, int(os.getenv("XYNX_ENGINE_TIMEOUT", "120"))))
    except (TypeError, ValueError):
        return 120


ENGINE_TIMEOUT_SECONDS = _engine_timeout()
MAX_SOURCE_BYTES = 16 * 1024 * 1024


class EngineUnavailableError(RuntimeError):
    """Raised when a required native decompiler is not installed."""


class EngineExecutionError(RuntimeError):
    """Raised when an installed native decompiler cannot process the input."""


def _resolve_binary(env_name: str, default_name: str) -> str | None:
    configured = os.getenv(env_name, "").strip()
    candidate = configured or default_name
    if os.path.isabs(candidate) or os.sep in candidate:
        path = Path(candidate)
        return str(path) if path.is_file() and os.access(path, os.X_OK) else None
    return shutil.which(candidate)


def _reject_failure_text(source: str, engine: str) -> str:
    """Reject human-readable failure banners mistakenly emitted as source."""
    lowered = source.lower()
    failure_markers = (
        "failed to decompile. reason:",
        "decompiler timed out",
        "decompilation timed out",
    )
    if any(marker in lowered for marker in failure_markers):
        raise EngineExecutionError(f"{engine} reported a decompilation failure instead of source")
    if not source.strip():
        raise EngineExecutionError(f"{engine} returned empty source")
    return source


def _read_source(path: Path) -> str:
    raw = path.read_bytes()
    if not raw or len(raw) > MAX_SOURCE_BYTES:
        raise EngineExecutionError("engine returned empty or oversized source")
    return _reject_failure_text(raw.decode("utf-8-sig"), "JTE")


def _run_jte(binary: str, bytecode: bytes, output_suffix: str = ".luau") -> str:
    with tempfile.TemporaryDirectory(prefix="xynx-jte-") as temp:
        input_path = Path(temp) / "input.luac"
        output_path = Path(temp) / ("output" + output_suffix)
        input_path.write_bytes(bytecode)
        result = subprocess.run(
            [binary, str(input_path), str(output_path), "--decompile"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=ENGINE_TIMEOUT_SECONDS,
            check=False,
        )
        if result.returncode != 0 or not output_path.is_file():
            detail = result.stderr.decode("utf-8", "replace")[-1200:]
            stdout = result.stdout.decode("utf-8", "replace")[-1200:]
            if not detail:
                detail = stdout
            if result.returncode == 0 and not output_path.is_file():
                detail = (detail + " JTE did not create its output file.").strip()
            raise EngineExecutionError(f"JTE backend exited {result.returncode}: {detail}")
        return _read_source(output_path)


def _run_pumbaa(binary: str, bytecode: bytes) -> str:
    with tempfile.TemporaryDirectory(prefix="xynx-pumbaa-") as temp:
        input_path = Path(temp) / "input.luac"
        input_path.write_bytes(bytecode)
        result = subprocess.run(
            [binary, str(input_path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=ENGINE_TIMEOUT_SECONDS,
            check=False,
        )
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace")[-1200:]
            raise EngineExecutionError(f"Pumbaa backend exited {result.returncode}: {detail}")
        if not result.stdout:
            raise EngineExecutionError("Pumbaa backend returned no source")
        if len(result.stdout) > MAX_SOURCE_BYTES:
            raise EngineExecutionError("Pumbaa backend returned oversized source")
        return _reject_failure_text(result.stdout.decode("utf-8-sig"), "Pumbaa")


def _engine_order() -> list[str]:
    # JTE supports Luau bytecode v3-v14; Pumbaa is retained as a secondary
    # engine for older bytecode. The Python parser is intentionally excluded:
    # it cannot reconstruct source code.
    raw = os.getenv("XYNX_LUAU_ENGINE_ORDER", "jte,pumbaa")
    requested = [name.strip().lower() for name in raw.split(",") if name.strip()]
    return [name for name in requested if name in {"jte", "pumbaa"}]


def engine_status() -> dict[str, Any]:
    jte = _resolve_binary("XYNX_JTE_DECOMPILER_BIN", "xynx-jte-decompiler")
    pumbaa = _resolve_binary("XYNX_PUMBAA_DECOMPILER_BIN", "luau-decompiler")
    available = {"jte": bool(jte), "pumbaa": bool(pumbaa)}
    primary = next((name for name in _engine_order() if available.get(name)), "none")
    return {
        "order": _engine_order(),
        "primary": primary,
        "jte": {
            "available": bool(jte),
            "binary": Path(jte).name if jte else None,
            "supports": "Luau bytecode v3-v14",
        },
        "pumbaa": {
            "available": bool(pumbaa),
            "binary": Path(pumbaa).name if pumbaa else None,
            "supports": "Luau bytecode v3-v9",
        },
        "python": {
            "available": True,
            "fallback": "analysis-only",
            "source_recovery": False,
        },
        "lua_family": {
            "available": bool(jte),
            "engine": "jte",
            "supports": [
                "Lua 5.1", "Lua 5.2", "Lua 5.3", "Lua 5.4", "Lua 5.5",
                "LuaJIT 2.0", "LuaJIT 2.1",
            ],
        },
        "xgladius_luauDec": {
            "available": False,
            "reason": "Upstream has no declared license and its current CLI demo does not accept bytecode input.",
        },
    }


def decompile_luau(
    bytecode: bytes,
    *,
    filename: str | None = None,
    options: dict[str, Any] | None = None,
) -> str:
    """Try every configured native backend and select the least-degraded output.

    A successful process exit is not enough: native decompilers can emit source
    with empty branches or empty function bodies after losing control flow.
    Such candidates are recorded and another backend is tried.
    """
    binaries: dict[str, tuple[str | None, Callable[[str, bytes], str]]] = {
        "jte": (_resolve_binary("XYNX_JTE_DECOMPILER_BIN", "xynx-jte-decompiler"), _run_jte),
        "pumbaa": (_resolve_binary("XYNX_PUMBAA_DECOMPILER_BIN", "luau-decompiler"), _run_pumbaa),
    }
    failures: list[str] = []
    candidates: list[tuple[int, int, str, str]] = []
    attempted = False

    for priority, engine in enumerate(_engine_order()):
        binary, runner = binaries[engine]
        if not binary:
            continue
        attempted = True
        try:
            source = _reject_failure_text(runner(binary, bytecode), engine)
            quality = assess_source_quality(source)
            if is_suspicious_source(source):
                failures.append(
                    f"{engine}: rejected degraded output (score={quality.score}; "
                    + ", ".join(quality.warnings) + ")"
                )
                continue
            candidates.append((quality.score, priority, engine, source))
        except (OSError, subprocess.TimeoutExpired, UnicodeError, RuntimeError, ValueError) as exc:
            failures.append(f"{engine}: {type(exc).__name__}: {exc}")

    if candidates:
        _, _, selected_engine, source = min(candidates, key=lambda item: (item[0], item[1]))
        naming = (options or {}).get("naming")
        if isinstance(naming, dict):
            mode = str(naming.get("mode", "heuristic"))
        else:
            mode = "heuristic" if (options or {}).get("renamingType") == "INFER" else "raw"
        return infer_semantic_names(source, filename=filename, mode=mode)

    if failures:
        raise EngineExecutionError(
            "No native Luau decompiler produced acceptable source: " + " | ".join(failures)
        )
    if not attempted:
        raise EngineUnavailableError(
            "No native Luau source decompiler is installed. Deploy with Dockerfile.http "
            "to install JTE (Luau bytecode v3-v14). The bundled Python parser only "
            "disassembles bytecode and cannot recover source."
        )
    raise EngineUnavailableError(
        "No configured native Luau source decompiler is available. Check "
        "XYNX_LUAU_ENGINE_ORDER and the native engine paths."
    )


def decompile_standard_lua(
    bytecode: bytes,
    *,
    filename: str | None = None,
    options: dict[str, Any] | None = None,
) -> str:
    """Decompile standard Lua and LuaJIT bytecode through the JTE Rust engine."""
    binary = _resolve_binary("XYNX_JTE_DECOMPILER_BIN", "xynx-jte-decompiler")
    if not binary:
        raise EngineUnavailableError(
            "Standard Lua/LuaJIT decompiler is not installed on this host; "
            "deploy the hybrid Docker image."
        )
    try:
        return _run_jte(binary, bytecode, output_suffix=".lua")
    except (OSError, subprocess.TimeoutExpired, UnicodeError, RuntimeError, ValueError) as exc:
        if isinstance(exc, subprocess.TimeoutExpired):
            raise
        raise EngineExecutionError(
            f"JTE could not decompile the supplied Lua/LuaJIT bytecode: {type(exc).__name__}"
        ) from exc
