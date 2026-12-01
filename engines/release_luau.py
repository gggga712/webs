"""ReleaseLuau C++ VM adapter.

The native engine is bundled by the Python package build when a C++17 compiler
is available. RELEASE_LUAU_COMMAND remains available for explicit overrides.
"""
from __future__ import annotations
import hashlib, os, secrets, shlex, shutil, subprocess, sys, tempfile
from pathlib import Path

MAX_SOURCE_BYTES = 1_000_000
MAX_OUTPUT_BYTES = 4 * 1024 * 1024
TIMEOUT_SECONDS = 60

class ReleaseLuauUnavailable(RuntimeError): pass
class ReleaseLuauError(RuntimeError): pass

def _binary_path() -> Path | None:
    candidates = [Path(__file__).resolve().parent / "bin" / "releaseluau"]
    candidates += [Path(p) / "engines" / "bin" / "releaseluau" for p in sys.path if p]
    found = shutil.which("releaseluau")
    if found:
        candidates.insert(0, Path(found))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None

def _command_template() -> list[str]:
    raw = os.getenv("RELEASE_LUAU_COMMAND", "").strip()
    if raw:
        try: parts = shlex.split(raw)
        except ValueError as exc: raise ReleaseLuauError("RELEASE_LUAU_COMMAND is not a valid command template") from exc
        joined = " ".join(parts)
        if not parts or not all(x in joined for x in ("{input}", "{output}", "{seed}")):
            raise ReleaseLuauError("RELEASE_LUAU_COMMAND must include {input}, {output}, and {seed}")
        return parts
    binary = _binary_path()
    return [str(binary), "--input", "{input}", "--output", "{output}", "--seed", "{seed}", "--level", "{level}", "--anti-tamper", "{anti_tamper}"] if binary else []

def release_luau_status() -> dict[str, object]:
    try:
        command = _command_template()
        available = bool(command)
        error = None if available else "C++17 ReleaseLuau binary was not bundled; rebuild the Python package with a C++ compiler."
    except ReleaseLuauError as exc:
        available, error = False, str(exc)
    return {"available": available, "engine": "ReleaseLuau C++ VM v1", "perBuildRandomization": available, "obfuscationLevels": [1, 2, 3, 4], "antiTamper": available,
            "configuration": "RELEASE_LUAU_COMMAND" if os.getenv("RELEASE_LUAU_COMMAND") else "bundled-native-binary",
            "error": error, "supportedSubset": ["local assignments", "arithmetic", "comparisons", "concatenation",
            "function calls", "return", "numbers", "strings", "booleans", "nil"]}

def obfuscate_luau_source(source: str, *, filename: str = "script.luau", level: int = 1, anti_tamper: bool = False, return_wrapper: bool = False) -> tuple[str, str]:
    if not isinstance(level, int) or isinstance(level, bool) or level not in (1, 2, 3, 4): raise ReleaseLuauError("Obfuscation level must be between 1 and 4")
    if not isinstance(anti_tamper, bool): raise ReleaseLuauError("anti_tamper must be a boolean")
    if not isinstance(return_wrapper, bool): raise ReleaseLuauError("return_wrapper must be a boolean")
    if not isinstance(source, str) or not source.strip(): raise ReleaseLuauError("Enter Luau source code first")
    encoded = source.encode("utf-8")
    if len(encoded) > MAX_SOURCE_BYTES: raise ReleaseLuauError("Source exceeds the 1 MB obfuscation limit")
    template = _command_template()
    if not template: raise ReleaseLuauUnavailable(release_luau_status()["error"] or "ReleaseLuau native engine unavailable")
    seed = secrets.token_hex(32)
    build_id = hashlib.sha256(seed.encode("ascii")).hexdigest()[:16]
    with tempfile.TemporaryDirectory(prefix="xynx-release-luau-") as temp:
        input_path, output_path = Path(temp)/"input.luau", Path(temp)/"output.luau"
        input_path.write_bytes(encoded)
        replacements = {"{input}":str(input_path),"{output}":str(output_path),"{seed}":seed,"{filename}":Path(filename).name,"{level}":str(level),"{anti_tamper}":"1" if anti_tamper else "0"}
        argv = []
        for part in template:
            for token,value in replacements.items(): part = part.replace(token,value)
            argv.append(part)
        try:
            result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    timeout=TIMEOUT_SECONDS, check=False, shell=False)
        except FileNotFoundError as exc: raise ReleaseLuauUnavailable("Configured ReleaseLuau executable was not found") from exc
        except subprocess.TimeoutExpired as exc: raise ReleaseLuauError("ReleaseLuau timed out after 60 seconds") from exc
        except OSError as exc: raise ReleaseLuauError("ReleaseLuau could not be started") from exc
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", errors="replace").strip()[:1000]
            raise ReleaseLuauError(message or "ReleaseLuau rejected unsupported or invalid source syntax")
        if not output_path.is_file(): raise ReleaseLuauError("ReleaseLuau did not create an output .luau file")
        output = output_path.read_bytes()
        if not output or len(output) > MAX_OUTPUT_BYTES: raise ReleaseLuauError("ReleaseLuau returned empty or oversized output")
        try: text = output.decode("utf-8-sig")
        except UnicodeDecodeError as exc: raise ReleaseLuauError("ReleaseLuau output is not valid UTF-8 Luau source") from exc
        if not text.strip(): raise ReleaseLuauError("ReleaseLuau returned empty output")
        if return_wrapper:
            text = "return(function(...)\\n" + text.rstrip() + "\\nend)(...)"
        return text, build_id
