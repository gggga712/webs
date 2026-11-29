# Deployment

## Railway (recommended for native engines)

Use the repository root as the service source directory.

- Standard Python/API deployment: `railway.json` uses `Dockerfile`.
- Hybrid native-engine deployment: select `railway-hybrid.json` (or `railway-http.json`) so Railway builds `Dockerfile.http`.
- `Dockerfile.http` builds the pinned JTE and Pumbaa Rust CLIs and copies them into the Python runtime. The JTE binary is required for standard Lua/LuaJIT; Pumbaa/JTE are optional native Luau engines with the Python parser as fallback.
- Keep the service health check at `/health`.

Recommended Railway variables:

- `PORT`: supplied by Railway; the container command reads it automatically.
- `REDIS_URL`: Redis connection URL. When configured, the API uses Redis-backed per-IP in-flight admission counters. Without it, the service falls back to process-local counters; those are not shared between replicas.
- `XYNX_LUAU_ENGINE_ORDER`: defaults to `jte,pumbaa,python`.
- `XYNX_JTE_DECOMPILER_BIN`: defaults to `/usr/local/bin/xynx-jte-decompiler` in the hybrid image.
- `XYNX_PUMBAA_DECOMPILER_BIN`: defaults to `/usr/local/bin/luau-decompiler` in the hybrid image.
- `ALLOWED_ORIGINS`: comma-separated allowed browser origins; set this to the deployed frontend origin instead of `*` for a restricted production setup.
- `RATE_LIMIT_PER_MIN`, `API_QUEUE_PER_IP`, `API_DECOMPILE_CONCURRENCY`: tune request admission for the available instance resources.

Do not mark a Railway deployment production-ready solely because the image builds. Verify `/health`, `/api/engines`, one real Roblox Luau sample, one compiled standard Lua sample, and one LuaJIT sample against the deployed service. Confirm Redis is connected through application behavior and Railway service logs. Keep only one API replica until Redis-backed queue behavior and load limits have been validated.

## Vercel

Vercel continues to use the root `vercel.json`, root `main.py` compatibility entrypoint, and `frontend/`. The serverless runtime does not build the native Rust CLIs; standard Lua/LuaJIT decompilation therefore requires the native-engine Railway service. Do not assume the Python fallback is a complete substitute for native Lua decompilation.
