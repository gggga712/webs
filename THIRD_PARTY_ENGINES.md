# Third-party bytecode decompiler engines

Xynx accepts Roblox Luau, standard Lua 5.1–5.5, and LuaJIT 2.0/2.1 bytecode. Luau returns `.luau`; standard Lua and LuaJIT return `.lua`.

## Integrated engines

| Engine | Upstream revision | License | Bytecode versions documented upstream |
|---|---|---|---|
| JTE Lua Decompiler | `feef0240126d8b0e34db0dff4c63608ccb2aa265` | MIT OR Apache-2.0 | Lua 5.1–5.5, LuaJIT 2.0/2.1, Luau v3–v14 |
| PumbaaDev Luau Decompiler | `ee07098c31e11601a9ca434bc12932a4ded65f7b` | MIT | Luau v3–v9 |
| Xynx Python parser | This repository | Project license | Best-effort subset |

JTE and PumbaaDev source is fetched at pinned revisions during the `Dockerfile.http` build. Their license texts are available in the respective upstream repositories and must be retained with any redistributed binary/source bundle.

## Engine selection

`XYNX_LUAU_ENGINE_ORDER=jte,pumbaa,python` controls Roblox Luau preference. Python is always appended as the final Luau fallback even if omitted from the setting. Standard Lua and LuaJIT use JTE directly.

- `XYNX_JTE_DECOMPILER_BIN` — optional path to the JTE CLI (default executable name `xynx-jte-decompiler`).
- `XYNX_PUMBAA_DECOMPILER_BIN` — optional path to Pumbaa CLI (default executable name `luau-decompiler`).
- `XYNX_ENGINE_TIMEOUT` — per-native-engine timeout in seconds (default 55).

Each native invocation receives a temporary bytecode file, runs without a shell, has a timeout, and must return non-empty UTF-8 source. A failing Luau engine is skipped and the next configured backend is tried.

## Not bundled

[xgladius/luauDec](https://github.com/xgladius/luauDec) remains a research reference, not an active backend. The inspected upstream revision had no declared license and its current `main.cpp` compiled a hard-coded demonstration snippet instead of accepting a bytecode file. Do not vendor or build it unless its license and usable CLI interface are clarified.

## Deployment

- Vercel runs the Python Luau fallback; Lua 5.x/LuaJIT are available only where the native JTE binary is installed.
- Railway/container deployments use `Dockerfile.http` and `railway-hybrid.json` to build both Rust backends.
- `GET /api/engines` and `GET /health` expose backend availability.
- Run representative Roblox client bytecode through the deployed container before treating the native chain as production-verified.