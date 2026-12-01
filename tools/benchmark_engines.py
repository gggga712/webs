#!/usr/bin/env python3
"""Run identical bytecode fixtures against Xynx native decompiler engines."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "tests/fixtures/engine_benchmark/manifest.json"

def resolve_binary(env_name: str, default: str) -> str | None:
    value = os.environ.get(env_name, "").strip() or default
    if os.path.sep in value:
        path = Path(value)
        return str(path.resolve()) if path.is_file() and os.access(path, os.X_OK) else None
    return shutil.which(value)

def run_engine(engine: str, binary: str, bytecode: bytes, timeout: int) -> tuple[str, float, str]:
    with tempfile.TemporaryDirectory(prefix=f"xynx-bench-{engine}-") as temp:
        input_path = Path(temp) / "fixture.luac"
        input_path.write_bytes(bytecode)
        if engine == "jte":
            output_path = Path(temp) / "output.luau"
            command = [binary, str(input_path), str(output_path), "--decompile"]
        elif engine == "pumbaa":
            output_path = None
            command = [binary, str(input_path)]
        else:
            raise ValueError(f"unsupported engine: {engine}")
        started = time.perf_counter()
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=timeout, check=False)
        elapsed = time.perf_counter() - started
        stderr = result.stderr.decode("utf-8", "replace")[-4000:]
        if result.returncode:
            raise RuntimeError(f"exit={result.returncode}; stderr={stderr}")
        if output_path is not None:
            if not output_path.is_file():
                raise RuntimeError(f"JTE did not create its output file; stderr={stderr}")
            raw = output_path.read_bytes()
        else:
            raw = result.stdout
        if not raw:
            raise RuntimeError("engine returned empty source or did not create output")
        if len(raw) > 16 * 1024 * 1024:
            raise RuntimeError("engine output exceeds 16 MiB")
        source = raw.decode("utf-8-sig")
        if any(marker in source.lower() for marker in
               ("failed to decompile. reason:", "decompiler timed out", "decompilation timed out")):
            raise RuntimeError("engine emitted a failure banner instead of source")
        return source, elapsed, stderr

def run_runtime(runtime: str, script_path: Path) -> tuple[int, bytes, bytes]:
    result = subprocess.run(
        [runtime, str(script_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
    )
    return result.returncode, result.stdout, result.stderr


def verify_semantics(fixture: dict, recovered_source: str) -> dict:
    """Compare deterministic CLI behavior of original and recovered source."""
    runtime_names = {
        "luau": ("XYNX_LUAU_RUNTIME_BIN", "luau"),
        "lua54": ("XYNX_LUA54_RUNTIME_BIN", "lua5.4"),
        "luajit21": ("XYNX_LUAJIT_RUNTIME_BIN", "luajit"),
    }
    dialect = fixture["dialect"]
    env_name, default = runtime_names[dialect]
    runtime = resolve_binary(env_name, default)
    if not runtime:
        return {"status": "runtime_unavailable", "runtime": default}
    original = (ROOT / "tests" / "fixtures" / "engine_benchmark" / fixture["source"]).resolve()
    if not original.is_file():
        return {"status": "source_missing"}
    with tempfile.TemporaryDirectory(prefix="xynx-semantic-") as temp:
        recovered = Path(temp) / ("recovered.luau" if dialect == "luau" else "recovered.lua")
        recovered.write_text(recovered_source, encoding="utf-8")
        try:
            expected = run_runtime(runtime, original)
            actual = run_runtime(runtime, recovered)
        except subprocess.TimeoutExpired:
            return {"status": "runtime_timeout"}
    equal = expected == actual
    return {
        "status": "semantic_pass" if equal else "semantic_mismatch",
        "runtime": Path(runtime).name,
        "expected_exit": expected[0],
        "actual_exit": actual[0],
        "expected_stdout": expected[1].decode("utf-8", "replace")[-4000:],
        "actual_stdout": actual[1].decode("utf-8", "replace")[-4000:],
        "expected_stderr": expected[2].decode("utf-8", "replace")[-2000:],
        "actual_stderr": actual[2].decode("utf-8", "replace")[-2000:],
    }


def validate_required_engine_results(fixture_specs: list[dict], result_rows: list[dict]) -> list[str]:
    """Fail the regression run when a fixture's explicitly required engine fails."""
    failures: list[str] = []
    for spec, row in zip(fixture_specs, result_rows):
        for engine in spec.get("required_engines", []):
            result = row.get("results", {}).get(engine)
            if not result or result.get("status") != "ok":
                failures.append(f"{spec['id']}: required engine {engine} did not return valid source")
                continue
            if spec.get("require_semantic_pass") and result.get("semantic", {}).get("status") != "semantic_pass":
                failures.append(f"{spec['id']}: required engine {engine} failed semantic round-trip")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=Path("engine-benchmark-report.json"))
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--engines", default="jte,pumbaa")
    args = parser.parse_args()
    if not 1 <= args.timeout <= 600:
        parser.error("--timeout must be between 1 and 600 seconds")
    manifest_path = args.manifest.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or not isinstance(manifest.get("fixtures"), list):
        raise ValueError("unsupported or invalid benchmark manifest")
    fixture_root = manifest_path.parent
    engines = [name.strip().lower() for name in args.engines.split(",") if name.strip()]
    binaries = {"jte": resolve_binary("XYNX_JTE_DECOMPILER_BIN", "xynx-jte-decompiler"),
                "pumbaa": resolve_binary("XYNX_PUMBAA_DECOMPILER_BIN", "luau-decompiler")}
    report = {"schema_version": 1, "generated_at_unix": int(time.time()),
              "manifest": str(manifest_path), "summary": {}, "results": []}
    for fixture in manifest["fixtures"]:
        rel = Path(fixture["bytecode"])
        path = (fixture_root / rel).resolve()
        if fixture_root not in path.parents:
            raise ValueError(f"fixture path escapes manifest directory: {rel}")
        row = {"id": fixture["id"], "dialect": fixture["dialect"],
               "bytecode_version": fixture.get("bytecode_version"), "path": str(rel),
               "sha256": None, "results": {}}
        if not path.is_file():
            row["status"] = "missing_fixture"
            report["results"].append(row)
            continue
        bytecode = path.read_bytes()
        row["sha256"] = hashlib.sha256(bytecode).hexdigest()
        for engine in engines:
            binary = binaries.get(engine)
            if not binary:
                row["results"][engine] = {"status": "unavailable"}
                continue
            if fixture["dialect"] != "luau" and engine != "jte":
                row["results"][engine] = {"status": "unsupported_engine"}
                continue
            if fixture["dialect"] == "luau" and fixture.get("bytecode_version", 0) > 9 and engine == "pumbaa":
                row["results"][engine] = {"status": "unsupported_engine"}
                continue
            try:
                source, elapsed, stderr = run_engine(engine, binary, bytecode, args.timeout)
                missing = [m for m in fixture.get("required_source_markers", []) if m not in source]
                semantic = verify_semantics(fixture, source)
                row["results"][engine] = {
                    "status": "ok" if not missing else "marker_mismatch",
                    "duration_seconds": round(elapsed, 6),
                    "source_bytes": len(source.encode("utf-8")),
                    "required_markers_missing": missing,
                    "semantic": semantic,
                    "source": source,
                    "stderr": stderr,
                }
            except subprocess.TimeoutExpired:
                row["results"][engine] = {"status": "timeout", "timeout_seconds": args.timeout}
            except Exception as exc:
                row["results"][engine] = {"status": "error",
                    "error": f"{type(exc).__name__}: {exc}"}
        report["results"].append(row)
    for engine in engines:
        statuses = [r["results"].get(engine, {}).get("status", "not_run") for r in report["results"]]
        report["summary"][engine] = {key: statuses.count(key) for key in
            ("ok", "marker_mismatch", "timeout", "error", "unavailable", "unsupported_engine")}
        report["summary"][engine]["missing_fixture"] = sum(
            r.get("status") == "missing_fixture" for r in report["results"])
        report["summary"][engine]["semantic_pass"] = sum(
            r["results"].get(engine, {}).get("semantic", {}).get("status") == "semantic_pass"
            for r in report["results"])
        report["summary"][engine]["semantic_mismatch"] = sum(
            r["results"].get(engine, {}).get("semantic", {}).get("status") == "semantic_mismatch"
            for r in report["results"])
    required_failures = validate_required_engine_results(manifest["fixtures"], report["results"])
    if required_failures:
        print("Required native engine checks failed:")
        for failure in required_failures:
            print(f" - {failure}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    print(f"Report written to: {args.output.resolve()}")
    incomplete = not report["results"] or all(
        r.get("status") == "missing_fixture" for r in report["results"])
    semantic_failures = any(
        result.get("semantic", {}).get("status") == "semantic_mismatch"
        for row in report["results"] for result in row["results"].values()
    )
    return 2 if incomplete else (1 if semantic_failures or required_failures else 0)

if __name__ == "__main__":
    raise SystemExit(main())
