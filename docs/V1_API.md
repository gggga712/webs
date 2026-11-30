# Xynx V1 Decompile API

The V1 endpoint accepts **Base64-encoded bytecode in JSON** and returns the recovered source as plain text.

## Endpoint

`POST https://xynxdecompile.vercel.app/v1/decompile`

Headers:

```http
Content-Type: application/json
Accept: text/plain
```

Request body (the only required field is `script`):

```json
{
  "script": "<base64-encoded-bytecode>"
}
```

Example:

```bash
BYTECODE="$(base64 -w 0 input.luac)"
curl --fail-with-body \
  -X POST "https://xynxdecompile.vercel.app/v1/decompile" \
  -H "Content-Type: application/json" \
  -H "Accept: text/plain" \
  --data "$(jq -n --arg script "$BYTECODE" '{script: $script}')" \
  -o output.lua
```

On success the response body is **plain text source**, not JSON. Error responses use HTTP error status codes; inspect the response body for the error detail.

## Python helper

```bash
python integrations/xynx_decompile.py input.luac -o output.lua
```

The helper Base64-encodes the file bytes and sends only the `script` field by default. It does not execute the input or send it to a third-party decompiler.

## Supported bytecode

The bundled native JTE engine supports:

- Roblox Luau (versions supported by the pinned JTE build)
- Standard Lua 5.1, 5.2, 5.3, 5.4 and 5.5
- LuaJIT 2.0 and 2.1

The endpoint auto-detects Lua and LuaJIT bytecode headers. Luau is selected when the input is not identified as a standard Lua/LuaJIT chunk.

**Lua 2.x, LuaJ and MoonSharp are not currently supported by the bundled JTE engine.** They are not advertised as supported dialects; adding their names to the API would not make their bytecode formats decompilable. They require compatible native parsers/decompilers and dedicated test fixtures.

## Limits

The decoded bytecode size is limited by the deployment's `MAX_BYTECODE_BYTES` setting. Vercel also imposes a request-body limit, so Base64 expands the request by roughly one third. Large bytecode files may need the container/Railway deployment or a lower upload size.
