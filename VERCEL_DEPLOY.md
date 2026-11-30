# Deploy Xynx Decompiler 7v on Vercel

## Important: native decompiler requirement

The Vercel Python deployment does not build or bundle the native Rust Luau decompiler. The bundled Python parser is analysis-only: it can inspect/disassemble bytecode but cannot reconstruct Luau source. A Vercel deployment without a separately configured native engine will return HTTP 503 for source decompilation. It must not be treated as a working source decompiler merely because `/health` is healthy.

For real Luau source recovery, deploy the repository's native hybrid service on Railway (or another Docker host) using `railway.json`, which builds `Dockerfile.http`. That image installs JTE and Pumbaa; JTE is tried first and documents Luau bytecode v3-v14 support. The API's native engine status is available at `GET /api/engines`.

## Vercel deployment

Vercel can still host the frontend and Python analysis/API endpoints, but it is not the recommended host for native Luau decompilation in this repository.

1. Import the repository into Vercel.
2. Keep the project root as the Root Directory.
3. Deploy the frontend and Python API.
4. Check `/api/engines`. If JTE and Pumbaa are both unavailable, native source decompilation is unavailable on that deployment.

Do not describe the Python parser as a full source decompiler, and do not rely on a healthy status endpoint as proof that native source recovery is installed.

## Railway native deployment

1. Create a Railway service from this GitHub repository.
2. Use the repository's `railway.json` configuration (Dockerfile builder, `Dockerfile.http`).
3. Wait for the image build to finish. The build compiles the pinned JTE and Pumbaa Rust engines.
4. Check `/health` and `/api/engines`; confirm `jte.available` is `true`.
5. Send a known-good Luau bytecode v14 fixture to `POST /api/decompile` and verify the returned source.

The API accepts Base64 JSON bytecode for compatibility. Binary request-body support is also available on the documented raw-bytecode route; the response contract remains JSON/text according to the endpoint.

## Operational notes

- Native decompilation is CPU- and memory-intensive. Configure `XYNX_ENGINE_TIMEOUT` only when the host's request limits allow it (default 120 seconds, maximum 300 seconds).
- Redis-backed per-IP in-flight admission is available when `REDIS_URL` is configured; otherwise admission counters are process-local.
- Never commit private tokens to GitHub. Add them only in the hosting provider's environment settings.
- Decompiled output is lossy by nature: bytecode does not retain original comments, formatting, or necessarily original variable names. Verify important recovered scripts before relying on them.
