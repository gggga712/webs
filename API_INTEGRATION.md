# Xynx Decompiler API — Roblox Luau only

## Canonical HTTP endpoint

`POST https://xynxdecompile.vercel.app/api/decompile`

The API accepts Roblox Luau bytecode only and returns Roblox Luau source. Save output with the `.luau` extension. The optional legacy `dialect` field may be omitted or set to `luau` or `auto`; other dialects are rejected.

Request:

```json
{
  "script": "<base64-bytecode>",
  "options": {
    "renamingType": "INFER",
    "upvalueComment": true,
    "upvalueCommentInline": false,
    "lineDefinedComment": true,
    "resolveUnicode": true,
    "parameterTypeAnnotations": true
  }
}
```

Success: `{"data":"...","queuePosition":0}`.
Failure: `{"error":"..."}`.

## Hybrid engines

Container deployments try the configured native engines in order: JTE, PumbaaDev, then the Xynx Python parser. Missing or failing native engines are skipped and the Python parser remains the final fallback. Vercel uses the Python fallback.

Set `XYNX_LUAU_ENGINE_ORDER=jte,pumbaa,python`, `XYNX_JTE_DECOMPILER_BIN`, `XYNX_PUMBAA_DECOMPILER_BIN`, and optionally `XYNX_ENGINE_TIMEOUT`. The `GET /api/engines` and `GET /health` endpoints report availability.

## Hosting and queue scope

The HTTP queue uses Redis when `REDIS_URL` is configured. Redis enforces per-IP in-flight limits across replicas. Without Redis, queue admission is process-local and suitable only for one ASGI process.

For the hybrid HTTP service, deploy `Dockerfile.http` with `railway-hybrid.json`. Set a single replica unless shared Redis queueing is configured. Defaults:

- maximum JSON request body: 8 MiB;
- maximum decoded bytecode: 6 MiB;
- per-IP in-flight HTTP jobs: 5;
- concurrent decompilations per process: 1.

Vercel Functions have a request-body ceiling of about 4.5 MB. The Vercel configuration therefore uses smaller limits. A GitHub commit does not switch a deployed domain from Vercel to Railway.

## Analysis endpoints

- `POST /api/disassemble` — Luau opcode listing.
- `POST /api/cfg` — control-flow graph and prototype information.
- `POST /api/ssa` — conservative register-version analysis and type-metadata report.
- `POST /api/clean` — offline source cleanup only.
- `POST /api/compile` — Luau compilation if a compatible `luau-compile` binary is installed.

The bundled Python parser is a best-effort Luau bytecode parser. It does not yet implement complete SSA, full control-flow recovery, reliable original-name reconstruction, or complete decoding of type metadata. Native engine support varies by bytecode version.

## WebSocket service

Deploy `ws_server.py` separately on a WebSocket-capable ASGI host using `Dockerfile`. The URL is `wss://YOUR-HOST/connect`; it is not automatically served by the Vercel HTTP domain.

Client messages:
- `ping` → `pong`
- `{"id":42,"script":"<base64>","options":{...}}`
- `{"id":42,"cancel":true}

The WebSocket worker uses the Xynx Python parser. Its queue is process-local.