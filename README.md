# Xynx Decompiler — Roblox Luau

Xynx accepts **Roblox Luau bytecode only** and returns `.luau` source. There are no classic Lua 5.x or LuaJIT modes.

## Decompiler engines

1. **JTE** — native Rust CLI, documented upstream support for Luau bytecode v3–v14.
2. **PumbaaDev** — native Rust CLI fallback, documented upstream support for Luau bytecode v3–v9.
3. **Xynx Python parser** — always-available final fallback and the backend used on Vercel.

Each engine runs in an isolated temporary directory with a timeout. If a native engine is missing or fails, Xynx tries the next configured engine. xgladius/luauDec is not bundled: its inspected revision has no declared license and its current demo CLI does not accept a bytecode input file.

See [THIRD_PARTY_ENGINES.md](./THIRD_PARTY_ENGINES.md) for pinned upstream revisions and runtime configuration.

## API

- `GET /` — web interface / service information
- `GET /health` — health and backend availability
- `GET /languages` — Roblox Luau only
- `GET /api/engines` — native and fallback engine status
- `POST /decompile` — Base64 or JSON Luau bytecode
- `POST /api/decompile` — queued JSON decompilation
- `POST /luau/decompile` — Luau-only alias
- `POST /konstant/decompile` — raw bytes, Base64, or JSON
- `POST /upload` — upload a bytecode file
- `POST /api/disassemble`, `/api/cfg`, `/api/ssa` — Luau bytecode analysis
- `POST /api/clean` — offline Luau source cleanup
- `POST /api/compile` — compile Luau source when `luau-compile` is installed

## Deployment

- **Vercel:** Python fallback is used; native Rust executables are not built in the serverless deployment.
- **Railway/container:** use `Dockerfile.http` and `railway-hybrid.json` to build both native Rust engines and the Python API.
- Set `XYNX_LUAU_ENGINE_ORDER=jte,pumbaa,python` to configure priority.
- Optional binary overrides: `XYNX_JTE_DECOMPILER_BIN`, `XYNX_PUMBAA_DECOMPILER_BIN`.
- `XYNX_ENGINE_TIMEOUT` sets the per-native-engine timeout (default 55 seconds).
- Set `REDIS_URL` for shared API queue admission across replicas.

The root `railway.json` and WebSocket deployment are kept separate from the hybrid HTTP deployment.

## Limitations

Bytecode does not retain every detail of the original source. Reconstruction quality depends on bytecode version, debug metadata, opcode layout, and each engine's implementation. The Python fallback is best-effort and is not equivalent to the native engines. Real production behavior still requires building the Docker image and testing representative Roblox bytecode on the target host.

Xynx processes bytecode supplied by the user; it does not connect to Roblox clients or retrieve private/server-only scripts. Use only files you own or are authorized to inspect.

## Local development

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Open `http://127.0.0.1:8000`.