# API integration — selected endpoint

The project uses this HTTP endpoint:

`POST https://xynxdecompile.vercel.app/api/decompile`

Request JSON:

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

The response contains `data` and `queuePosition`. Compatibility aliases
`ok` and `output` are also returned for older clients.

This deployment handles HTTP requests synchronously. `queuePosition: 0`
means immediate handling; it is not backed by the separate IP-wide queue
described in the supplied WebSocket specification.

## WebSocket

The `/connect` WebSocket service is not implemented by this Vercel FastAPI
package. A separate WebSocket-capable service must be deployed before
`wss://xynxdecompile.vercel.app/connect` can be used. The supplied
`wss://https://...` example is malformed because it repeats the scheme.

## Current engine limitations

This project still uses its bundled Python Luau parser. It accepts the
documented option fields in the request, but does not implement every
formatting and annotation behavior described for the separate WebSocket
backend. Lua 5.x/LuaJIT require the optional external WASM engine, and
`/api/compile` requires a Luau compiler binary.


This package does not include an executor-specific script loader. Use the web interface or submit bytecode files you own or are authorized to inspect.
