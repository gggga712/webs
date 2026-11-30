# SaveInstance integration

Load `saveinstance_xynx.luau` after SaveInstance and before calling `saveinstance()`.

The adapter sends the raw result of `getscriptbytecode(instance)` directly to `POST /api/decompile` using `Content-Type: application/octet-stream`. It does not Base64-encode the bytecode. The API returns JSON containing the recovered source in `data`.

## Configure the native API host

The default URL remains the legacy Vercel URL for backwards compatibility. For native source recovery, point the adapter at the Railway/Docker deployment built from `Dockerfile.http`:

```lua
getgenv().XYNX_API_URL = "https://YOUR-RAILWAY-DOMAIN/api/decompile"
loadstring(game:HttpGet("https://raw.githubusercontent.com/gggga712/xynx.decompile/main/integrations/saveinstance_xynx.luau"))()
saveinstance()
```

Replace the placeholder with the public domain shown by your Railway service. Do not use the Vercel URL unless `/api/engines` there confirms that a native JTE binary is available.

The adapter serializes requests and retries temporary HTTP 429/5xx responses. Keep SaveInstance decompile concurrency at 1. Repeated 429 responses indicate the configured host is rate-limiting requests; wait for the Retry-After interval rather than repeatedly restarting SaveInstance.

## Requirements

- A SaveInstance build that supports the registered decompiler callback.
- An executor exposing `getscriptbytecode` and `request` or `http_request`.
- A reachable Xynx API deployment with the native Luau decompiler installed.
