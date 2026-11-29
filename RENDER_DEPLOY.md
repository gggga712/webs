# Deploy Xynx Decompiler 7v to Render

This repository includes a Render Blueprint (`render.yaml`) that creates two services in the same region:

1. **xynx-decompiler-7v** — public Python/FastAPI website and API.
2. **xynx-wasm-engine** — private Node.js/WASM decompiler engine. The public API connects to it using Render's private network (`WASM_HOST` + `WASM_PORT`).

## Deploy

1. Create a GitHub repository and upload the contents of this ZIP to its root (keep `render.yaml` at the root).
2. Sign in to Render and choose **New → Blueprint**.
3. Connect the GitHub repository and select the branch.
4. Review the two services and confirm deployment. The Blueprint uses Starter instances; select a supported plan in Render if you need to change the cost/availability.
5. Wait for both services to become healthy. Open the public URL of `xynx-decompiler-7v`.
6. Verify `https://YOUR-SERVICE.onrender.com/health`, `/languages`, and `/docs`.

## Services and routes

The public service serves the Xynx UI at `/` and exposes `/decompile`, `/health`, `/languages`, `/api/decompile`, `/api/disassemble`, `/api/cfg`, `/api/clean`, `/api/compile`, `/upload`, plus the compatibility routes documented in the UI.

The WASM service is private and exposes `/health`, `/decompile`, and `/api/cfg` to the public API service. Do not expose it publicly unless you add authentication and request controls.

## Environment variables

The Blueprint wires `WASM_HOST` and `WASM_PORT` from the private WASM service automatically. Optional settings for the public service:

- `RATE_LIMIT_PER_MIN` (default `30`)
- `MAX_BYTECODE_BYTES` (default `4194304`)
- `MAX_REQUEST_BYTES` (default `6291456`)
- `ALLOWED_ORIGINS` (default `*`; set to your exact site origin if embedding the API elsewhere)
- `BETTERDECOMPILER_URL` and `BETTERDECOMPILER_TOKEN` if you operate a compatible BetterDecompiler HTTP service.
- `LUAU_COMPILE_BIN` if you add a trusted `luau-compile` executable to the service image.

## Important integration notes

- `BetterDecompiler-main` in this source bundle contains its Lua client, documentation and build scripts, but this supplied folder does **not** include the Go server source under `cmd/betterdecompiler`. Therefore the Blueprint does not pretend to deploy a BetterDecompiler HTTP service. `/api/clean` supports its built-in offline cleaner; remote AI/provider cleaning requires a separately built compatible service and `BETTERDECOMPILER_URL`.
- The supplied Luau web project is included as source. The Render deployment uses the unified Xynx FastAPI frontend and WASM service rather than starting a second duplicate web app.
- `/api/compile` works only when a compatible `luau-compile` binary is installed and `LUAU_COMPILE_BIN` points to it; otherwise it returns `503` with a clear message.
- Render deployment is not performed by creating this ZIP. You must push the files to GitHub and create a Blueprint in your Render account.
