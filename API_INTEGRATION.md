# Xynx Decompiler API — Luau only

## Canonical HTTP endpoint

`POST https://xynxdecompile.vercel.app/api/decompile`

The API accepts Roblox Luau bytecode only and returns Luau source. Saved source files should use the `.luau` extension. The legacy `dialect` field may be omitted or set to `luau`/`auto`; other dialects are rejected.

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

Success response: `{"data":"...","queuePosition":0}`.
Failure response: `{"error":"..."}`. The fields are mutually exclusive.
The HTTP handler records the queue depth at admission (zero-based), rejects
requests after the per-IP limit of five in-flight jobs, and serializes
decompilation through a bounded worker semaphore.

### Hosting and queue scope

The HTTP queue uses Redis when `REDIS_URL` is configured. Redis atomically enforces
the per-IP in-flight cap across replicas and returns an admission-time queue
depth. Without `REDIS_URL`, the service falls back to process-local memory,
which is suitable only for one ASGI process. Vercel instances do not share
process memory, so global queue guarantees on the Vercel URL require a shared
Redis service and a configured `REDIS_URL`.

For the full HTTP service, deploy `Dockerfile.http` using
`railway-http.json` as the Railway configuration file. Set the service to a
single replica. The container defaults are:

- maximum JSON request body: 8 MiB;
- maximum decoded bytecode: 6 MiB;
- per-IP in-flight HTTP jobs: 5;
- concurrent decompilations per process: 1.

Environment overrides: `MAX_REQUEST_BYTES`, `MAX_BYTECODE_BYTES`,
`API_QUEUE_PER_IP`, and `API_DECOMPILE_CONCURRENCY`. Set `REDIS_URL` to a
Redis connection URL to enable shared per-IP admission across instances.

**Important Vercel limit:** Vercel Functions have a platform request-body
ceiling of about 4.5 MB. This code keeps the Vercel-specific default at 4.3 MB
and 3 MiB decoded bytecode to stay below it. The existing
`xynxdecompile.vercel.app` URL cannot accept 8 MiB bodies merely by changing
Python settings. To serve 8 MiB requests publicly, deploy the HTTP container
and point a custom API domain/client at its Railway URL; a Railway deployment
and domain switch are not performed by a GitHub commit.

## Static analysis endpoint

`POST /api/ssa` accepts the same Base64 request envelope as `/api/decompile`.
It returns conservative register-version analysis plus a type-metadata report.
Set `options.renamingType` to `RAW` or `INFER`; inference uses debug local
names only where the bytecode provides them. This endpoint does not claim
complete SSA or decoded Luau type annotations.

## WebSocket service

Deploy `ws_server.py` on a WebSocket-capable ASGI host using `Dockerfile`
(the WebSocket Railway configuration is in `railway.json`). The WebSocket URL
will be `wss://YOUR-HOST/connect`; it is not automatically
`wss://xynxdecompile.vercel.app/connect`.

Client messages:
- `ping` → server replies `pong`
- `{"id":42,"script":"<base64>","options":{...}}`
- `{"id":42,"cancel":true}`

The server accepts `script`, `data`, or `bytecode` as Base64 aliases.
Responses preserve an optional integer `id` and use `data` + `queuePosition`
or `error`. Binary frames close with 1003; oversized text frames close with
1009; idle sockets close after 35 seconds. The default per-IP pending queue
limit is 5. Environment overrides: `WS_MAX_MESSAGE_BYTES`,
`WS_MAX_BYTECODE_BYTES`, `WS_QUEUE_PER_IP`, `WS_IDLE_TIMEOUT_SECONDS`.

### Parser status and known limitations

The bundled `parser.py` is a best-effort educational Luau bytecode parser,
not a complete Luau decompiler. It parses a subset of bytecode structures,
lists constants, disassembles instructions, and builds a conservative basic-block CFG.
The `/api/ssa` endpoint adds limited register-version analysis for a small set
of opcodes; unknown opcode effects are marked rather than guessed. This is not
full Luau SSA: dominance frontiers, phi nodes, complete use-def chains, full
control structures, and reliable source-name reconstruction are not yet implemented.
Debug local names are used only where valid local debug records exist.

Per-prototype type metadata blobs are preserved and exposed as opaque hex via
`/api/ssa`; their version-specific internal format is not decoded yet.
Therefore `parameterTypeAnnotations` cannot reliably emit original parameter types.
CFG and SSA are analysis scaffolding, not a complete source decompiler.

Python's `asyncio.to_thread` cannot forcibly stop a running synchronous
decompilation. WebSocket cancellation removes queued work and suppresses the
result of an already-running job; it does not terminate its worker thread.
The WebSocket queue is also process-local and requires one replica unless
replaced with shared coordination.

The WebSocket worker uses the bundled Luau parser. This deployment does not expose Lua 5.x or LuaJIT output modes.

## Existing HTTP API

See `/docs` on the deployed HTTP service for the full FastAPI endpoint list.
