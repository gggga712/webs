# Xynx Decompiler 7v — Full Render Edition

Unified Lua/Luau decompiler UI and API with a private WASM engine, language catalog, endpoint reference, Luau disassembly/CFG support, and offline code cleaning.

## Deploy to Render

See [RENDER_DEPLOY.md](RENDER_DEPLOY.md). The root `render.yaml` Blueprint creates the public FastAPI service and private Node/WASM engine.

## Local development

- API: `cd render-app/backend && pip install -r requirements.txt && uvicorn main:app --reload --port 8000`
- WASM engine: `cd render-wasm && npm install && npm start` (listens on port 10000 by default)
- For the API to use the local WASM engine, set `WASM_HOST=127.0.0.1` and `WASM_PORT=10000` in the API environment.

## Included source projects

- `render-app/`: unified public FastAPI service and frontend.
- `render-wasm/`: Node.js wrapper and bundled WASM engine.
- `xynx-decompiler/`: original Xynx source snapshot.
- `kynx-full/`: Kynx site/Worker source snapshot.
- `luau-decompiler-web/`: Luau web project source snapshot.
- `BetterDecompiler-main/`: BetterDecompiler client/docs/build scripts supplied by the user.

See `RENDER_DEPLOY.md` for integration limitations and environment settings.
