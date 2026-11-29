# Xynx Decompiler 7v — Vercel Edition

A FastAPI application for decompiling user-supplied Roblox Luau bytecode into Luau source (.luau). The API keeps one stable contract while optionally routing requests through native JTE and Pumbaa Rust engines, with the Xynx Python parser as an always-available fallback. Vercel continues to use the Python fallback; the native hybrid runtime is built by Docker for Railway or other container hosts.

## Deploy

See [`VERCEL_DEPLOY.md`](./VERCEL_DEPLOY.md). The root `main.py` exports `app`, `requirements.txt` installs the Python runtime dependencies, and `vercel.json` sets a 60-second function duration.

## Decompiler engines\n\n- **JTE** — preferred native engine when installed; upstream documents Luau bytecode v3–v14 support.\n- **PumbaaDev** — secondary native engine; upstream documents Luau bytecode v3–v9 support.\n- **Xynx Python parser** — final fallback and the engine used by Vercel.\n- **xgladius/luauDec** — tracked for research only; not bundled because the inspected upstream has no declared license and its current CLI is a hard-coded demo rather than a bytecode-file interface.\n\nSee [THIRD_PARTY_ENGINES.md](./THIRD_PARTY_ENGINES.md) for pinned revisions, licenses, environment variables, and deployment details.\n\n## What works in this Vercel build

- `GET /` — Xynx web interface
- `GET /health` — reports the bundled Luau parser as available
- `GET /languages` — reports the engines available in this deployment
- `POST /decompile` — Base64 or JSON request; supports Luau
- `POST /api/decompile` — JSON `{ "script": "<base64>", "dialect"?, "options"? }`, returns `{data, queuePosition}` or `{error}`; parser-specific formatting options are accepted for compatibility but not all are implemented
- `POST /v1/decompile`, `/v4/decompile`, `/bytefall/decompile` — plain-text aliases
- `POST /luau/decompile` — Luau-only decompilation
- `POST /konstant/decompile` — raw-bytecode alias; returns Luau source
- `POST /api/disassemble` and `/api/cfg` — Luau bytecode analysis
- `POST /api/clean` — offline cleanup
- `POST /upload` — multipart file upload

## Known limitations

1. The bundled Python Luau parser performs **best-effort reconstruction**. Bytecode does not contain all original source details, so exact source recovery is not guaranteed.
2. This deployment is Luau-only. Classic Lua and LuaJIT bytecode are not accepted.
3. `/api/compile` returns `503` until a compatible Luau compiler binary is provided. This package does not execute uploaded source code.
4. Remote BetterDecompiler modes require a separately hosted compatible service and `BETTERDECOMPILER_URL`. Offline cleaning works without it.
5. The request limit is set to 3 MiB because Base64 JSON expands the payload and Vercel Functions have an inbound request-body limit. Uploads are handled in memory and are not saved as permanent files.
6. This app does not connect to Roblox clients or retrieve private/server-only game scripts. Use only bytecode files you own or are authorized to inspect.
7. The in-process rate limiter is per function instance; it is not a shared global rate limiter.

## Hybrid container deployment\n\nThe multi-stage `Dockerfile.http` builds the pinned JTE and Pumbaa Rust binaries and installs the Python API. To use the hybrid Railway configuration, select `railway-hybrid.json` as the Railway config file. The existing `railway.json` and WebSocket-oriented `Dockerfile` are left unchanged.\n\n## Local development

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
