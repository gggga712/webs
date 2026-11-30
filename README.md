# Xynx Decompiler

Xynx is a multi-format bytecode decompiler for **Roblox Luau**, **standard Lua 5.1–5.5**, and **LuaJIT 2.0/2.1**. It returns `.luau` for Roblox Luau and `.lua` for standard Lua/LuaJIT.

## Web interface

Open the Xynx site, choose a bytecode type (or Auto detect), upload a compiled bytecode file, then click Decompile. Source files (`.lua`/`.luau`) are not compiled bytecode and cannot be decompiled.

## Decompiler engines

- **JTE Rust decompiler** — Lua 5.1, 5.2, 5.3, 5.4, 5.5; LuaJIT 2.0/2.1; and Roblox Luau bytecode v3–v14.
- **PumbaaDev Luau decompiler** — native Luau fallback, documented upstream support for bytecode v3–v9.
- **Xynx Python parser** — final fallback for Roblox Luau and the Vercel Luau backend.

Standard Lua/LuaJIT bytecode uses JTE. Roblox Luau tries JTE, then PumbaaDev, then the Python parser. Native engines run in isolated temporary directories with timeouts.

See [THIRD_PARTY_ENGINES.md](./THIRD_PARTY_ENGINES.md) for pinned upstream revisions and license details.

## API

- `GET /` — web interface / service information
- `GET /health` — health and backend availability
- `GET /languages` — supported bytecode formats
- `GET /api/engines` — native and fallback engine status
- `POST /decompile` — Base64 or JSON bytecode; optional `dialect`
- `POST /api/decompile` — queued JSON decompilation
- `POST /lua/decompile` — auto-detected Lua 5.x / LuaJIT bytecode
- `POST /luau/decompile` — Roblox Luau bytecode
- `POST /api/disassemble`, `/api/cfg`, `/api/ssa` — Luau bytecode analysis
- `POST /api/clean` — offline Luau source cleanup
- `POST /api/compile` — compile Luau source when `luau-compile` is installed
- `POST /api/obfuscate` — Xynx Obfuscator Release: ReleaseLuau randomized VM obfuscation when configured

Supported dialect values: `auto`, `luau`, `lua51`, `lua52`, `lua53`, `lua54`, `lua55`, `luajit`.

## Deployment

- **Vercel:** uses the Python Luau backend. Standard Lua/LuaJIT require the native JTE binary and are not available on this Python-only deployment.
- **Railway/container:** use `Dockerfile.http` and `railway-hybrid.json`; the image builds and bundles JTE and PumbaaDev.
- `XYNX_LUAU_ENGINE_ORDER=jte,pumbaa,python` controls the Roblox Luau backend order.
- `XYNX_JTE_DECOMPILER_BIN` and `XYNX_PUMBAA_DECOMPILER_BIN` override executable paths.
- `XYNX_ENGINE_TIMEOUT` sets the per-native-engine timeout (default 55 seconds).
- Set `REDIS_URL` for shared API queue admission across replicas.

## Auto detection

Auto mode recognises standard Lua bytecode by the `\x1bLua` signature and version byte, and LuaJIT by the `\x1bLJ` signature. Other bytecode is routed to Roblox Luau. For best results, select the exact dialect when known.

## Limitations

Bytecode does not retain every detail of the original source. Names, comments, formatting and some type details may be missing. Reconstruction quality depends on bytecode version, debug metadata, compiler settings and engine implementation. Test the Docker image with representative samples before production use.

Xynx processes bytecode supplied by the user. It does not connect to Roblox clients or retrieve private/server-only scripts. Use only files you own or are authorised to inspect.

## Xynx Obfuscator — Release

The Release workbench accepts Luau source, provides a sample, and submits builds with `Ctrl+Enter` or the **Obfuscate** button. Each configured engine run receives fresh random entropy and returns a `.luau` output with Copy and Download actions. VM obfuscation is not unbreakable: do not embed secrets, and test output before shipping. The actual ReleaseLuau VM engine must be installed and configured with `RELEASE_LUAU_COMMAND`; the UI reports unavailable status until then.
