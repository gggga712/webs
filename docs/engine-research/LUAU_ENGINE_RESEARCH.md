# Luau decompiler engine research and Xynx roadmap

Last reviewed: 2026-11-30

## Executive recommendation

Keep Xynx's current multi-engine architecture, but make **JTE the first Luau engine candidate only after a pinned-revision compatibility run**, and evaluate the current PumbaaDev engine as the specialist Luau candidate. Do not replace the engines based on README claims alone.

The practical short list is:

1. **PumbaaDev/luau-decompiler** — strongest specialist Luau candidate in this review. Its current README describes a Rust library/CLI, bytecode v3-v9, CFG/structured source recovery, an offline workflow, validation/compare commands, and an execution-based semantic test approach. The README claims 1,315/1,323 real-game scripts pass a semantic checker and 47/47 synthetic round trips; these are upstream claims, not independently reproduced by Xynx. Its current CLI examples include `luau-decompiler input.luac`, `disassemble`, `info`, `batch`, `watch`, `validate`, and `compare`.
   - Source: https://github.com/PumbaaDev/luau-decompiler
   - License advertised by upstream: MIT.
   - Xynx currently pins an older commit in `Dockerfile.http`; do not silently move the pin until compatibility and reproducibility tests pass.

2. **jte/lua-decompiler** — strongest multi-format candidate. Its current README documents Lua 5.1-5.5, LuaJIT 2.0/2.1, and Luau v3-v14; CFG/AST structuring, deobfuscation, disassembly and CFG export. This is the broadest single-engine fit for Xynx's multi-dialect goal.
   - Source: https://github.com/jte/lua-decompiler
   - License: MIT OR Apache-2.0.
   - Xynx currently pins a specific revision in `Dockerfile.http`; keep the pin deterministic.

3. **shrimp-nz/medal** — useful historical architecture/reference material, not a production dependency recommendation. The repository README is sparse and does not provide enough current maintenance, usage, test or license evidence to recommend vendoring it.
   - Source: https://github.com/shrimp-nz/medal

4. **xgladius/luauDec** — useful to study its use of Luau's built-in loader, Proto traversal, AST generation and transpiler. Its README describes a C++ implementation, but Xynx's prior inspection recorded unresolved license and CLI/input-contract concerns. Keep it research-only until those are independently resolved.
   - Source: https://github.com/xgladius/luauDec

5. **atrexus/unluau** — not selected in this pass: the GitHub connector could not resolve its README in the queried repository path, so no implementation or maintenance claims are made here.

## What Xynx already has

- `Dockerfile.http` builds JTE and PumbaaDev from pinned Git revisions.
- `engines/luau_backends.py` runs native binaries, applies timeouts, rejects empty/failure-banner output, and tries configured engines in order.
- `backend/parser.py` contains a Python Luau parser/disassembler and approximate CFG/SSA analysis. The Python parser is not a source-recovery engine and must not be described as a full decompiler.
- `THIRD_PARTY_ENGINES.md` documents the current engine pins and deployment limitations.

Important current configuration detail: `engines/luau_backends.py` defaults to `XYNX_LUAU_ENGINE_ORDER=jte,pumbaa`. The `Dockerfile.http` sets the same order. The docs previously contained a contradictory order; this branch corrects that statement.

## Required implementation plan

### Phase 1 — establish a reproducible engine benchmark

Create a versioned fixture corpus containing:
- Roblox Luau bytecode for every supported bytecode/type-version pair actually claimed by Xynx.
- Nested closures, upvalues, varargs, tables, method calls, imports, generalized iteration, numeric/generic loops, break/continue, multi-return and conditional expressions.
- Debug-info-present and debug-info-stripped samples.
- Compiler optimization levels, including optimized/inlined call cases.
- Obfuscated/control-flow-flattened cases, clearly separated from ordinary compiler output.
- Standard Lua 5.1-5.5 and LuaJIT 2.0/2.1 fixtures, each with authentic headers and compiler provenance.

For each sample, record source, compiler/version/flags, bytecode hash, expected runtime output, expected errors/side effects, and engine output. Run recovered source in a sandboxed Luau/Lua runtime and compare observable results; syntax-only success is not semantic correctness.

### Phase 2 — compare engines before changing pins

For each pinned and candidate revision:
- Build in a clean Docker image.
- Run the same fixture corpus against JTE and PumbaaDev independently.
- Record parse success, decompile success, compile-back success, semantic pass rate, timeout rate, output size, and runtime.
- Keep the existing known-good pin unless a candidate improves the measured corpus without regressions.
- Store engine version/commit and selected engine in API metadata/logs.

### Phase 3 — Xynx CFG and SSA correctness

The current Python CFG builder should be treated as preliminary. Before using it for source restructuring:
- Decode instructions with explicit opcode metadata, including AUX words and multiword instructions.
- Derive jump targets using the exact Luau instruction-specific displacement rules; do not assume all branches use the same 16-bit field.
- Model conditional branch and fallthrough edges separately.
- Do not add fallthrough edges after unconditional jumps, returns, or other terminators.
- Represent invalid/out-of-range targets explicitly and fail closed.
- Add dominators, immediate dominators and dominance frontiers.
- Place phi nodes only where definitions from distinct predecessor paths require them.
- Rename register versions with a dominance-tree traversal and model kills, captures and closure/upvalue semantics.
- Add loop-header/back-edge invariants and irreducible-CFG tests.
- Compare CFG/SSA output against native engine/disassembler output where possible.

### Phase 4 — AST and source recovery

- Use a typed expression/statement IR between SSA and source emission.
- Track register value lifetimes and side effects before folding or inlining.
- Recover if/elseif/else, while, repeat, numeric for and generalized iteration only when CFG evidence supports the structure.
- Fall back to an explicit state-machine representation for irreducible control flow rather than inventing a plausible but incorrect loop.
- Preserve varargs, multi-return, method receiver semantics, table evaluation order, closure captures and type annotations.
- Add stable variable naming only after def-use and scope analysis.
- Keep optimization and readability passes separately configurable.

### Phase 5 — production API and observability

- Test each endpoint contract: plain text vs JSON, Base64 vs raw binary, size limits, malformed payloads, unsupported dialects, timeouts, unavailable engine and engine crashes.
- Expose selected engine, engine version, bytecode version, duration and source hash in safe metadata.
- Never return placeholder stubs or claim successful decompilation when an engine emits a failure banner.
- Test Vercel separately from Docker/Railway: native executables are only available when they are actually bundled in that deployment.
- Run a representative production POST after every successful deployment.

## Acceptance criteria

A feature is not marked fixed because output looks plausible. Require:
1. Parser/disassembler fixture passes.
2. CFG invariants pass.
3. SSA invariants pass.
4. Recovered source parses with the official compiler.
5. Runtime semantic comparison passes for deterministic fixtures.
6. Regression suite passes on all pinned engines.
7. API contract and deployment smoke tests pass.

## Non-goals

- Do not promise perfect recovery of original identifiers or comments when debug metadata is absent.
- Do not claim support for bytecode versions that are not covered by fixtures.
- Do not copy code from projects without checking their license and preserving notices.
- Do not label a Python disassembly/approximation path as full source decompilation.
