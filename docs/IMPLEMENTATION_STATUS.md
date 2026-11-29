# Implementation status

This document distinguishes working plumbing from complete decompiler reconstruction. A detected dialect or a successful API response does not mean every bytecode instruction has been reconstructed into equivalent source.

## API and deployment plumbing

- The API accepts automatic dialect selection and explicit Roblox Luau, Lua 5.1–5.5, and LuaJIT dialect identifiers.
- Roblox Luau and standard Lua/LuaJIT use separate adapter paths.
- The frontend and deployment manifests remain at their existing paths for Vercel compatibility.
- Redis-backed per-IP in-flight admission is available when REDIS_URL is configured; otherwise counters are process-local.
- The hybrid Docker image builds native JTE and Pumbaa binaries. Vercel does not build those native engines.

## Decompiler limitations that remain

- The Python Luau source reconstruction is still approximate and is not a full control-flow/decompiler implementation. Its output can include disassembly-oriented/debug information.
- CFG generation exists, but structured reconstruction of all Luau branches, loops, closures, and expressions is not complete.
- SSA is currently conservative register-version tracking for a small opcode subset. It is not full control-flow SSA: it does not yet build dominance frontiers, phi nodes, or complete opcode use/definition semantics.
- Debug local names can be used when available, but reliable recovery of original source variable names is not guaranteed.
- Luau type metadata blobs are preserved and reported as opaque bytes. Decoding parameterTypeAnnotations and other version-specific type metadata is not implemented.
- Standard Lua/LuaJIT native execution depends on the JTE binary being present and on that upstream CLI supporting the input bytecode version. A status flag or Docker build alone does not prove compatibility with every compiler variant.

## Validation required before production claims

Run the CI suite, then test known-good bytecode fixtures for each dialect on the actual deployment. Verify the health endpoint and engine-status endpoint, then test one Roblox Luau sample, one standard Lua sample, and one LuaJIT sample. Confirm Redis-backed behavior with multiple concurrent requests. Treat unsupported bytecode versions and malformed inputs as explicit errors, not successful decompilations.