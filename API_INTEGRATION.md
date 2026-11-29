# Xynx Decompiler API

## Canonical HTTP endpoint

`POST https://xynxdecompile.vercel.app/api/decompile`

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

The HTTP queue is **in-process memory**, not a distributed queue. It provides
the intended admission limit when the API is hosted as one ASGI process (the
included Railway HTTP deployment). Do not scale that service to multiple
replicas unless you replace the queue counters and worker coordination with
Redis or another shared queue. Vercel serverless instances do not share this
memory; therefore the queue limit and queue positions on the existing Vercel
URL are best-effort per warm instance, not a globally enforced per-IP queue.

For the full HTTP service, deploy `Dockerfile.http` using
`railway-http.json` as the Railway configuration file. Set the service to a
single replica. The container defaults are:

- maximum JSON request body: 8 MiB;
- maximum decoded bytecode: 6 MiB;
- per-IP in-flight HTTP jobs: 5;
- concurrent decompilations per process: 1.

Environment overrides: `MAX_REQUEST_BYTES`, `MAX_BYTECODE_BYTES`,
`API_QUEUE_PER_IP`, and `API_DECOMPILE_CONCURRENCY`.

**Important Vercel limit:** Vercel Functions have a platform request-body
ceiling of about 4.5 MB. This code keeps the Vercel-specific default at 4.3 MB
and 3 MiB decoded bytecode to stay below it. The existing
`xynxdecompile.vercel.app` URL cannot accept 8 MiB bodies merely by changing
Python settings. To serve 8 MiB requests publicly, deploy the HTTP container
and point a custom API domain/client at its Railway URL; a Railway deployment
and domain switch are not performed by a GitHub commit.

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
lists constants, and disassembles instructions. Its source reconstruction is
heuristic and does not recover full control flow, expressions, register/SSA
data flow, scopes, original local names, or complete function bodies.
Some documented formatting options are accepted and passed through but do
not yet change output. Type metadata and detailed debug-local/upvalue records
are currently skipped by the parser, so original parameter types and captured
upvalue names cannot reliably be emitted.

Python's `asyncio.to_thread` cannot forcibly stop a running synchronous
decompilation. WebSocket cancellation removes queued work and suppresses the
result of an already-running job; it does not terminate its worker thread.
The WebSocket queue is also process-local and requires one replica unless
replaced with shared coordination.

The WebSocket worker currently uses the bundled Luau parser. The HTTP API's
optional Lua-family WASM engine is not wired into this WebSocket worker.

## Existing HTTP API

See `/docs` on the deployed HTTP service for the full FastAPI endpoint list.
