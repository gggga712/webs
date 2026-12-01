#!/usr/bin/env python3
"""Generate real benchmark bytecode with official compiler executables."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = ROOT / "tests" / "fixtures" / "engine_benchmark"
MANIFEST = FIXTURE_ROOT / "manifest.json"


def executable(env_name: str, default: str) -> str:
    candidate = os.environ.get(env_name, "").strip() or default
    resolved = shutil.which(candidate) if os.path.sep not in candidate else candidate
    if not resolved or not Path(resolved).is_file():
        raise RuntimeError(f"required compiler not found: {env_name}={candidate}")
    return str(Path(resolved).resolve())


def version(binary: str, args: list[str]) -> str:
    result = subprocess.run([binary, *args], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, timeout=15, check=False)
    return result.stdout.strip()[:1000] or f"exit={result.returncode}"


def compile_fixture(fixture: dict, compilers: dict[str, str]) -> dict:
    source = (FIXTURE_ROOT / fixture["source"]).resolve()
    output = (FIXTURE_ROOT / fixture["bytecode"]).resolve()
    if FIXTURE_ROOT not in source.parents or FIXTURE_ROOT not in output.parents:
        raise ValueError(f"fixture path escapes fixture root: {fixture['id']}")
    if not source.is_file():
        raise FileNotFoundError(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    dialect = fixture["dialect"]
    if dialect == "luau":
        command = [compilers["luau"], "--binary", str(source)]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=60, check=False)
        raw = result.stdout
    elif dialect == "lua54":
        command = [compilers["lua54"], "-o", str(output), str(source)]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=60, check=False)
        raw = output.read_bytes() if output.is_file() else b""
    elif dialect == "luajit21":
        command = [compilers["luajit"], "-b", str(source), str(output)]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=60, check=False)
        raw = output.read_bytes() if output.is_file() else b""
    else:
        raise ValueError(f"unsupported fixture dialect: {dialect}")
    if result.returncode != 0:
        raise RuntimeError(f"{fixture['id']} compiler failed ({result.returncode}): "
                           f"{result.stderr.decode('utf-8', 'replace')[-2000:]}")
    if not raw:
        raise RuntimeError(f"{fixture['id']} compiler produced empty bytecode")
    if dialect == "lua54" and not raw.startswith(b"\x1bLua"):
        raise RuntimeError(f"{fixture['id']} does not have a Lua binary chunk header")
    if dialect == "luajit21" and not raw.startswith(b"\x1bLJ"):
        raise RuntimeError(f"{fixture['id']} does not have a LuaJIT bytecode header")
    bytecode_version = None
    verified_opcodes: list[str] = []
    if dialect == "luau":
        if len(raw) < 4:
            raise RuntimeError(f"{fixture['id']} Luau bytecode is unexpectedly short")
        bytecode_version = raw[0]
        if bytecode_version != 14:
            raise RuntimeError(
                f"{fixture['id']} must be a Luau v14 fixture; compiler emitted version {bytecode_version}"
            )
        fixture["bytecode_version"] = bytecode_version
        required_opcodes = fixture.get("required_bytecode_opcodes", [])
        if required_opcodes:
            text_command = [compilers["luau"], "--text", str(source)]
            text_result = subprocess.run(
                text_command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=60, check=False,
            )
            if text_result.returncode != 0:
                raise RuntimeError(
                    f"{fixture['id']} text disassembly failed: "
                    f"{text_result.stderr.decode('utf-8', 'replace')[-2000:]}"
                )
            disassembly = text_result.stdout.decode("utf-8", "replace")
            missing_opcodes = [op for op in required_opcodes if op not in disassembly]
            if missing_opcodes:
                raise RuntimeError(
                    f"{fixture['id']} did not emit required bytecode opcode(s): {missing_opcodes}"
                )
            verified_opcodes = list(required_opcodes)
    else:
        fixture["bytecode_version"] = None
    output.write_bytes(raw)
    return {
        "id": fixture["id"],
        "source": fixture["source"],
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "bytecode": fixture["bytecode"],
        "bytecode_sha256": hashlib.sha256(raw).hexdigest(),
        "bytecode_bytes": len(raw),
        "bytecode_version": bytecode_version,
        "verified_bytecode_opcodes": verified_opcodes,
        "compiler_command": command,
        "compiler_exit_code": result.returncode,
    }


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    compilers = {
        "luau": executable("LUAU_COMPILE_BIN", "luau-compile"),
        "lua54": executable("LUA54_COMPILER_BIN", "luac5.4"),
        "luajit": executable("LUAJIT_COMPILER_BIN", "luajit"),
    }
    metadata = {
        "schema_version": 1,
        "compiler_versions": {
            "luau": version(compilers["luau"], ["--help"]),
            "lua54": version(compilers["lua54"], ["-v"]),
            "luajit": version(compilers["luajit"], ["-v"]),
        },
        "fixtures": [],
    }
    failures = []
    for fixture in manifest["fixtures"]:
        try:
            metadata["fixtures"].append(compile_fixture(fixture, compilers))
        except Exception as exc:
            failures.append(f"{fixture['id']}: {type(exc).__name__}: {exc}")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    provenance = FIXTURE_ROOT / "provenance.json"
    provenance.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"generated": len(metadata["fixtures"]), "failed": failures,
                      "provenance": str(provenance)}, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
