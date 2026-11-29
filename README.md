# Xynx Decompiler 7v — Vercel Edition

A Vercel-ready FastAPI application for **best-effort analysis of user-supplied Roblox Luau bytecode**. The free Hobby plan is intended for personal, non-commercial use and has monthly usage limits. It includes the existing Xynx Python Luau parser, disassembler, CFG builder, offline cleaner, upload UI, and API routes.

## Deploy

See [`VERCEL_DEPLOY.md`](./VERCEL_DEPLOY.md). The root `main.py` exports `app`, `requirements.txt` installs the Python runtime dependencies, and `vercel.json` sets a 60-second function duration.

## What works in this Vercel build

- `GET /` — Xynx web interface
- `GET /health` — reports the bundled Luau parser as available
- `GET /languages` — reports the engines available in this deployment
- `POST /decompile` — Base64 or JSON request; supports Luau
- `POST /api/decompile` — JSON `{ "script": "<base64>", "dialect"?, "options"? }`, returns `{data, queuePosition}` or `{error}`; parser-specific formatting options are accepted for compatibility but not all are implemented
- `POST /v1/decompile`, `/v4/decompile`, `/bytefall/decompile` — plain-text aliases
- `POST /luau/decompile` — Luau-only decompilation
- `POST /lua/decompile` and `/konstant/decompile` — route aliases; classic Lua/LuaJIT require an external compatible WASM engine configured through `WASM_URL`
- `POST /api/disassemble` and `/api/cfg` — Luau bytecode analysis
- `POST /api/clean` — offline cleanup
- `POST /upload` — multipart file upload

## Known limitations

1. The bundled Python Luau parser performs **best-effort reconstruction**. Bytecode does not contain all original source details, so exact source recovery is not guaranteed.
2. Classic Lua 5.x and LuaJIT are not enabled in this free Vercel package. To enable them, deploy the included optional WASM engine as a separate compatible service and set `WASM_URL` in Vercel.
3. `/api/compile` returns `503` until a compatible Luau compiler binary is provided. This package does not execute uploaded source code.
4. Remote BetterDecompiler modes require a separately hosted compatible service and `BETTERDECOMPILER_URL`. Offline cleaning works without it.
5. The request limit is set to 3 MiB because Base64 JSON expands the payload and Vercel Functions have an inbound request-body limit. Uploads are handled in memory and are not saved as permanent files.
6. This app does not connect to Roblox clients or retrieve private/server-only game scripts. Use only bytecode files you own or are authorized to inspect.
7. The in-process rate limiter is per function instance; it is not a shared global rate limiter.

## Local development

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Open `http://127.0.0.1:8000`.

## Preserved source projects

`source-projects/` and `optional-wasm-engine/` preserve the other submitted project snapshots. They are not all active in the Vercel runtime: this deployable edition uses the Python Luau parser to avoid requiring a permanently running second service.


See [API_INTEGRATION.md](./API_INTEGRATION.md) for the selected HTTP contract and WebSocket deployment limitation.
