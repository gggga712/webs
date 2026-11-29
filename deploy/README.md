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

## Connecting the Vercel website to the native Railway API

The Vercel Python function does not contain the JTE native executable. It can serve the Roblox Luau Python fallback, but standard Lua/LuaJIT bytecode requires the hybrid Railway image.

1. Create a Railway service from this same GitHub repository.
2. Set the service root directory to the repository root (leave it blank if Railway defaults to the root).
3. Set the Railway configuration file to `railway-hybrid.json` (or configure the build to use `Dockerfile.http`).
4. Deploy and wait for the `/health` check to pass. Add a Railway public domain.
5. Open `frontend/index.html` and set the `xynx-api-base` meta tag content to that Railway HTTPS origin, with no trailing slash. Example: `<meta name="xynx-api-base" content="https://your-service.up.railway.app">`.
6. Commit the change and redeploy the Vercel frontend.

After this, the website sends its API requests to Railway, where the native engines are installed. If the Railway API is private or protected, configure the matching authentication on both sides before using it. Do not paste private tokens into this public HTML file.

Check the Railway endpoints directly:
- `https://YOUR-RAILWAY-DOMAIN/health` — service and engine health
- `https://YOUR-RAILWAY-DOMAIN/api/engines` — native engine availability

A healthy Python API alone is not enough: verify that `api/engines` reports JTE as available, then test a real Lua 5.x and LuaJIT bytecode sample. The frontend API base is intentionally blank by default so existing same-origin Vercel Luau behavior is unchanged until the Railway domain is configured.
## Luau timeout and fallback behavior

The Luau engine adapter now defaults to `pumbaa,jte,python`: it tries the native Pumbaa Luau engine first, then JTE, then the built-in Python reconstruction. Text banners such as `Failed to decompile. Reason: Decompiler timed out` are rejected as engine failures and are never treated as source code. The next configured engine is attempted.

`XYNX_ENGINE_TIMEOUT` controls each native engine subprocess timeout in seconds (default 120, bounded to 10–300). Increase it only after checking Railway CPU and memory; longer timeouts do not make unsupported bytecode decompilable. The Python fallback is best-effort and may not reconstruct all control flow.
