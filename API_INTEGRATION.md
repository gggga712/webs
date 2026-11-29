# Xynx Decompiler API

## Supported input

Roblox Luau v3–v14, Lua 5.1–5.5, and LuaJIT 2.0/2.1 bytecode. Output extension: `.luau` for Roblox Luau, `.lua` for standard Lua/LuaJIT.

## Decompile

`POST /api/decompile`

```json
{
  "script": "<base64-bytecode>",
  "dialect": "auto",
  "options": {}
}
```

Allowed dialects: `auto`, `luau`, `lua51`, `lua52`, `lua53`, `lua54`, `lua55`, `luajit`.

Success: `{"data":"...","queuePosition":0}`. Failure: `{"error":"..."}`.

`POST /lua/decompile` accepts standard Lua/LuaJIT bytecode and auto-detects its signature. `POST /luau/decompile` is reserved for Roblox Luau.

## Engine routing

- Lua 5.x and LuaJIT: JTE native Rust decompiler.
- Roblox Luau: JTE, then PumbaaDev, then Xynx Python fallback.
- Vercel uses the Python Luau fallback; Lua 5.x/LuaJIT require the native JTE binary and therefore need the hybrid container deployment.

Set `XYNX_JTE_DECOMPILER_BIN`, `XYNX_PUMBAA_DECOMPILER_BIN`, `XYNX_LUAU_ENGINE_ORDER`, and `XYNX_ENGINE_TIMEOUT` as needed. `GET /api/engines` and `GET /health` report engine availability.

## Hosting and queue

Deploy the hybrid HTTP service with `Dockerfile.http` and `railway-hybrid.json`. The API queue uses Redis when `REDIS_URL` is configured; without Redis it is process-local.

Defaults: 8 MiB JSON request body, 6 MiB decoded bytecode, 5 in-flight jobs per IP, and one decompilation per process. Vercel Functions have a request-body ceiling around 4.5 MB and run only the Python Luau backend.

## Analysis

`/api/disassemble`, `/api/cfg`, `/api/ssa` and `/api/compile` remain Roblox Luau tools. Standard Lua/LuaJIT bytecode is currently supported for decompilation, not these Luau-specific analysis endpoints.