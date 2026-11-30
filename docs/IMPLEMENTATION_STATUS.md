# Implementation status

This document distinguishes working plumbing from complete decompiler reconstruction. A successful HTTP response does not by itself prove that the recovered source is semantically equivalent.

## API and deployment plumbing

- The API accepts automatic dialect selection and explicit Roblox Luau, Lua 5.1–5.5, and LuaJIT dialect identifiers.
- Roblox Luau and standard Lua/LuaJIT use separate adapter paths.
- The native hybrid Docker image builds JTE and Pumbaa. JTE is tried first because its pinned upstream release documents Luau bytecode v3-v14 support; Pumbaa remains a secondary engine for v3-v9.
- Railway's default deployment manifest uses `Dockerfile.http`, so it actually installs the native decompilers rather than only the Python API and ReleaseLuau obfuscator.
- Vercel's standard Python deployment does not build or bundle the native Luau decompiler binaries. It therefore cannot provide native Luau source recovery unless a native engine is separately made available to the function.
- Redis-backed per-IP in-flight admission is available when REDIS_URL is configured; otherwise counters are process-local.

## Decompiler behavior and limitations

- The bundled Python parser is analysis-only. It can parse/disassemble supported bytecode but cannot reconstruct source. The API must return an explicit service-unavailable or engine-failure response rather than fabricate empty functions or label diagnostic output as recovered source.
- Native source recovery is delegated to JTE first, then Pumbaa. JTE's upstream documentation claims Luau bytecode v3-v14 support; Pumbaa's documented range is v3-v9. Actual Roblox client bytecode and opcode-shuffled variants still require fixture-based verification.
- CFG generation exists in the Python analysis parser, but structured reconstruction of all Luau branches, loops, closures, and expressions is not implemented there.
- The repository's Python SSA endpoint is analysis-only; it is not full control-flow SSA with dominance frontiers, phi nodes, or complete opcode use/definition semantics.
- Debug local names can be used when available, but reliable recovery of original source variable names is not guaranteed.
- Luau type metadata blobs are preserved and reported as opaque bytes. Decoding parameterTypeAnnotations and other version-specific type metadata is not implemented.
- Standard Lua/LuaJIT native execution depends on the JTE binary being present and on that upstream CLI supporting the input bytecode version.

## Validation required before production claims

Run the CI suite, then test known-good bytecode fixtures for each dialect on the actual deployment. Verify the health endpoint and engine-status endpoint, then test standard Luau v14 bytecode, one standard Lua sample, and one LuaJIT sample. Confirm Redis-backed behavior with multiple concurrent requests. Treat unsupported bytecode versions, malformed inputs, and native engine failures as explicit errors, not successful decompilations.
