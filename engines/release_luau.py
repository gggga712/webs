"""Safe adapter for the optional ReleaseLuau VM obfuscator.

Configure RELEASE_LUAU_COMMAND as an argv template with {input}, {output},
{seed}, and optionally {filename}. The subprocess never uses a shell.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import shlex
import subprocess
import tempfile
from pathlib import Path

MAX_SOURCE_BYTES = 1_000_000
MAX_OUTPUT_BYTES = 4 * 1024 * 1024
TIMEOUT_SECONDS = 60


class ReleaseLuauUnavailable(RuntimeError):
    pass


class ReleaseLuauError(RuntimeError):
    pass


def _command_template() -> list[str]:
    raw = os.getenv("RELEASE_LUAU_COMMAND", "").strip()
    if not raw:
        return []
    try:
        parts = shlex.split(raw)
    except ValueError as exc:
        raise ReleaseLuauError("RELEASE_LUAU_COMMAND is not a valid command template") from exc
    joined = " ".join(parts)
    if not parts or not all(token in joined for token in ("{input}", "{output}", "{seed}")):
        raise ReleaseLuauError("RELEASE_LUAU_COMMAND must include {input}, {output}, and {seed}")
    return parts


def release_luau_status() -> dict[str, object]:
    try:
        configured = bool(_command_template())
        error = None
    except ReleaseLuauError as exc:
        configured = False
        error = str(exc)
    return {
        "available": configured,
        "engine": "ReleaseLuau",
        "perBuildRandomization": configured,
        "configuration": "RELEASE_LUAU_COMMAND" if configured else None,
        "error": error,
    }


def obfuscate_luau_source(source: str, *, filename: str = "script.luau") -> tuple[str, str]:
    if not isinstance(source, str) or not source.strip():
        raise ReleaseLuauError("Enter Luau source code first")
    encoded = source.encode("utf-8")
    if len(encoded) > MAX_SOURCE_BYTES:
        raise ReleaseLuauError("Source exceeds the 1 MB obfuscation limit")
    template = _command_template()
    if not template:
        raise ReleaseLuauUnavailable(
            "ReleaseLuau VM engine is not installed. Configure RELEASE_LUAU_COMMAND on the backend."
        )

    seed = secrets.token_hex(32)
    build_id = hashlib.sha256(seed.encode("ascii")).hexdigest()[:16]
    safe_name = Path(filename).name or "script.luau"
    with tempfile.TemporaryDirectory(prefix="xynx-release-luau-") as temp:
        input_path = Path(temp) / "input.luau"
        output_path = Path(temp) / "output.luau"
        input_path.write_bytes(encoded)
        replacements = {
            "{input}": str(input_path),
            "{output}": str(output_path),
            "{seed}": seed,
            "{filename}": safe_name,
        }
        argv = []
        for part in template:
            for token, value in replacements.items():
                part = part.replace(token, value)
            argv.append(part)
        try:
            result = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=TIMEOUT_SECONDS,
                check=False,
                shell=False,
            )
        except FileNotFoundError as exc:
            raise ReleaseLuauUnavailable("Configured ReleaseLuau executable was not found") from exc
        except subprocess.TimeoutExpired as exc:
            raise ReleaseLuauError("ReleaseLuau timed out after 60 seconds") from exc
        except OSError as exc:
            raise ReleaseLuauError("ReleaseLuau could not be started") from exc
        if result.returncode != 0:
            raise ReleaseLuauError("ReleaseLuau failed to obfuscate this Luau source")
        if not output_path.is_file():
            raise ReleaseLuauError("ReleaseLuau did not create an output .luau file")
        output = output_path.read_bytes()
        if not output or len(output) > MAX_OUTPUT_BYTES:
            raise ReleaseLuauError("ReleaseLuau returned empty or oversized output")
        try:
            text = output.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ReleaseLuauError("ReleaseLuau output is not valid UTF-8 Luau source") from exc
        if not text.strip():
            raise ReleaseLuauError("ReleaseLuau returned empty output")
        return text, build_id
