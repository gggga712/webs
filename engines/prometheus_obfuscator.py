"""Prometheus Lua/LuaU obfuscation adapter.

Prometheus is invoked as a pinned external LuaJIT CLI. Its upstream LuaU
support is explicitly marked basic/incomplete, so callers must not treat a
successful transform as proof of Roblox Studio compatibility.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

MAX_SOURCE_BYTES = 1_000_000
MAX_OUTPUT_BYTES = 4 * 1024 * 1024
TIMEOUT_SECONDS = 90
PRESETS = {"Weak", "Medium", "Strong"}


class PrometheusUnavailable(RuntimeError):
    pass


class PrometheusError(RuntimeError):
    pass


def _prometheus_dir() -> Path | None:
    configured = os.getenv("PROMETHEUS_LUA_DIR", "").strip()
    candidates = [Path(configured)] if configured else []
    candidates.extend([Path("/opt/prometheus"), Path(__file__).resolve().parent / "vendor" / "prometheus"])
    for candidate in candidates:
        if (candidate / "src" / "cli.lua").is_file() and (candidate / "LICENSE").is_file():
            return candidate
    return None


def _luajit_binary() -> str | None:
    configured = os.getenv("PROMETHEUS_LUAJIT_BIN", "").strip()
    if configured:
        path = Path(configured)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
        return shutil.which(configured)
    return shutil.which("luajit") or shutil.which("luajit-2.1")


def prometheus_status() -> dict[str, object]:
    directory = _prometheus_dir()
    runtime = _luajit_binary()
    available = directory is not None and runtime is not None
    return {
        "available": available,
        "engine": "Prometheus Lua obfuscator",
        "version": "pinned source revision a98c50165f2a53f6d765a82eee60dfea53803445",
        "runtime": Path(runtime).name if runtime else None,
        "presets": sorted(PRESETS),
        "target": "LuaU",
        "luauSupport": "basic/incomplete upstream support; verify every result in Roblox Studio",
        "error": None if available else (
            "Prometheus or LuaJIT runtime is not installed. Use Dockerfile.http or Dockerfile.vercel."
        ),
        "attribution": "Based on Prometheus by Elias Oelschner, https://github.com/prometheus-lua/Prometheus",
    }


def obfuscate_with_prometheus(
    source: str,
    *,
    filename: str = "script.luau",
    preset: str = "Weak",
) -> tuple[str, str]:
    if not isinstance(source, str) or not source.strip():
        raise PrometheusError("Enter Luau source code first")
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise PrometheusError("Source exceeds the 1 MB obfuscation limit")
    if not isinstance(preset, str) or preset not in PRESETS:
        raise PrometheusError("Prometheus preset must be Weak, Medium, or Strong")

    directory = _prometheus_dir()
    runtime = _luajit_binary()
    if directory is None or runtime is None:
        raise PrometheusUnavailable(prometheus_status()["error"] or "Prometheus is unavailable")

    cli = directory / "src" / "cli.lua"
    build_id = hashlib.sha256((uuid.uuid4().hex + source).encode("utf-8")).hexdigest()[:16]
    safe_name = Path(filename).name or "script.luau"

    with tempfile.TemporaryDirectory(prefix="xynx-prometheus-") as temp:
        root = Path(temp)
        input_path = root / safe_name
        output_path = root / "obfuscated.luau"
        input_path.write_text(source, encoding="utf-8")
        command = [
            runtime,
            str(cli),
            "--preset", preset,
            "--LuaU",
            "--nocolors",
            "--out", str(output_path),
            str(input_path),
        ]
        try:
            result = subprocess.run(
                command,
                cwd=str(directory),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=TIMEOUT_SECONDS,
                check=False,
                shell=False,
            )
        except FileNotFoundError as exc:
            raise PrometheusUnavailable("LuaJIT executable was not found") from exc
        except subprocess.TimeoutExpired as exc:
            raise PrometheusError("Prometheus timed out after 90 seconds") from exc
        except OSError as exc:
            raise PrometheusUnavailable("Prometheus could not be started") from exc

        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            if not detail:
                detail = result.stdout.decode("utf-8", errors="replace").strip()
            raise PrometheusError(detail[-2000:] or "Prometheus rejected the source")

        if not output_path.is_file():
            raise PrometheusError("Prometheus did not create an output file")
        raw = output_path.read_bytes()
        if not raw or len(raw) > MAX_OUTPUT_BYTES:
            raise PrometheusError("Prometheus returned empty or oversized output")
        try:
            output = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise PrometheusError("Prometheus output is not valid UTF-8") from exc
        if not output.strip():
            raise PrometheusError("Prometheus returned empty output")
        return output, build_id
