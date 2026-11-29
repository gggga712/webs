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
The current Vercel HTTP function is synchronous; `queuePosition: 0` means it
started immediately. The documented per-IP waiting queue is implemented by
the standalone WebSocket service below, not by Vercel HTTP.

## WebSocket service

Deploy `ws_server.py` on a WebSocket-capable ASGI host using the included
`Dockerfile` (Railway configuration is in `railway.json`). The WebSocket URL
will be `wss://YOUR-HOST/connect`; it is not automatically
`wss://xynxdecompile.vercel.app/connect`. Vercel remains the canonical HTTP
host and does not proxy persistent WebSocket connections in this setup.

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

### Important implementation notes

- Queue state is in process memory. Run a single service instance unless you
  replace it with shared coordination (for example Redis); multiple replicas
  otherwise have separate queues and per-IP limits.
- Python's `asyncio.to_thread` cannot forcibly stop a running synchronous
  decompilation. Cancellation removes queued work and suppresses the result of
  an already-running job; it does not terminate its worker thread.
- The current bundled `parser.py` is a best-effort educational Luau parser.
  The documented formatting/annotation options are accepted as metadata but
  are not all implemented by this parser. It does not provide full SSA-level
  source reconstruction.
- This service currently handles Luau using the bundled parser. The HTTP API's
  optional Lua-family WASM engine is not wired into this WebSocket worker.

## Existing HTTP API

See `/docs` on the Vercel deployment for the full FastAPI endpoint list.
