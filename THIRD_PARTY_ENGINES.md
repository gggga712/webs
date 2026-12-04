# Third-party bytecode decompiler engines

Xynx accepts Roblox Luau, standard Lua 5.1–5.5, and LuaJIT 2.0/2.1 bytecode. Luau returns `.luau`; standard Lua and LuaJIT return `.lua`.

## Integrated engines

| Engine | Upstream revision | License | Bytecode versions documented upstream |
|---|---|---|---|
| JTE Lua Decompiler | `feef0240126d8b0e34db0dff4c63608ccb2aa265` | MIT OR Apache-2.0 | Lua 5.1–5.5, LuaJIT 2.0/2.1, Luau v3–v14 |
| PumbaaDev Luau Decompiler | `ee07098c31e11601a9ca434bc12932a4ded65f7b` | MIT | Luau v3–v9 |
| Xynx Python parser | This repository | Project license | Structural parsing / disassembly only; no source recovery |
| Prometheus | `a98c50165f2a53f6d765a82eee60dfea53803445` | Prometheus License (modified MIT-style; mandatory SaaS attribution) | Lua 5.1; LuaU support basic/incomplete upstream |

JTE and PumbaaDev source is fetched at pinned revisions during the `Dockerfile.http` build. Their license texts are available in the respective upstream repositories and must be retained with any redistributed binary/source bundle.

A reference copy of the PumbaaDev Luau Decompiler source is kept in [`source-projects/luau-decompiler`](./source-projects/luau-decompiler) (MIT, Copyright (c) 2026 PumbaaDev; its `LICENSE` is retained there). It is byte-identical to the pinned revision `ee07098c31e11601a9ca434bc12932a4ded65f7b` above. The container builds still fetch the pinned upstream revision; this copy is not used by the build, so changing it does not change the deployed engine.

Prometheus is pinned and bundled with LuaJIT in the container images. It is a separate source obfuscator, not a bytecode decompiler. Its public-facing attribution requirement is implemented in the Xynx UI and README. The upstream `LICENSE` file is retained in `/opt/prometheus/LICENSE` in built images. Review the upstream [README](https://github.com/prometheus-lua/Prometheus) and [LICENSE](https://github.com/prometheus-lua/Prometheus/blob/master/LICENSE) before redistributing modified bundles.

## Engine selection

`XYNX_LUAU_ENGINE_ORDER=jte,pumbaa` controls Roblox Luau preference. The default order is JTE first, then PumbaaDev; Python is not a source-recovery fallback. Python is always appended last for structural parsing and disassembly only; it is not a source decompiler. Standard Lua and LuaJIT use JTE directly.

- `XYNX_JTE_DECOMPILER_BIN` — optional path to the JTE CLI (default executable name `xynx-jte-decompiler`).
- `XYNX_PUMBAA_DECOMPILER_BIN` — optional path to Pumbaa CLI (default executable name `luau-decompiler`).
- `XYNX_ENGINE_TIMEOUT` — per-native-engine timeout in seconds (default 120, clamped to 10–300).

Each native invocation receives a temporary bytecode file, runs without a shell, has a timeout, and must return non-empty UTF-8 source. A failing native Luau engine is skipped and the next configured native backend is tried. If no native engine succeeds, Xynx returns an explicit engine error rather than emitting fake empty function stubs.

## Not bundled

[xgladius/luauDec](https://github.com/xgladius/luauDec) remains a research reference, not an active backend. The inspected upstream revision had no declared license and its current `main.cpp` compiled a hard-coded demonstration snippet instead of accepting a bytecode file. Do not vendor or build it unless its license and usable CLI interface are clarified.

## Deployment

- Vercel's Python parser can inspect/disassemble supported Luau bytecode but cannot recover source. Real source decompilation requires a native Luau backend.
- Lua 5.x/LuaJIT are available only where the native JTE binary is installed.
- Railway/container deployments use `Dockerfile.http` and `railway-hybrid.json` to build both Rust backends.
- `GET /api/engines` and `GET /health` expose backend availability.
- Run representative Roblox client bytecode through the deployed container before treating the native chain as production-verified.