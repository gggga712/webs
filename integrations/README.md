# Xynx Decompiler — SaveInstance Integration

This directory contains an experimental provider adapter for connecting the Xynx Decompiler API to a compatible SaveInstance build.

## API

The adapter sends client-accessible Roblox script bytecode to:

`https://xynxdecompile.vercel.app/api/decompile`

It expects JSON containing a `data` field with the decompiled Luau source.

## Requirements

- A SaveInstance build that invokes a registered decompiler callback for Script, LocalScript, and ModuleScript instances.
- An executor that provides `getscriptbytecode`.
- An executor HTTP request function (`request` or `http_request`).
- A Base64 encoder exposed as `base64encode`, `crypt.base64.encode`, or `syn.crypt.base64.encode`.

## Installation

1. Load your SaveInstance script first.
2. Load [saveinstance_xynx.luau](./saveinstance_xynx.luau).
3. Run the normal SaveInstance entry point:

```lua
saveinstance()
```

The adapter exposes provider hooks in the executor environment. Your SaveInstance build must actually call one of those hooks. The exact integration interface is version-specific; this adapter has not been verified against every SaveInstance fork.

## Rate-limit handling

The adapter serializes API requests through a shared request gate, waits at least 1.5 seconds between requests, and retries HTTP 429 and 5xx responses with exponential backoff (up to five attempts). If the server supplies a `Retry-After` header, the adapter uses it.

**Recommended SaveInstance decompile concurrency: 1.** Higher worker counts do not increase API throughput because requests are serialized, and may increase queueing inside SaveInstance. Retries cannot bypass a server-side quota; if the API continues returning 429 after the backoff attempts, wait before running another export or contact the API operator.

## Configuration

The adapter requests inferred variable renaming, upvalue comments, source line-defined comments, Unicode resolution, and parameter type annotation handling. The API parser is best-effort; these options do not guarantee perfect source reconstruction.

## Limitations

- Only scripts whose bytecode is accessible to the client can be processed.
- This does not retrieve private server-only scripts or bypass Roblox permissions.
- Large requests may be rejected by hosting platform or API size limits.
- The adapter is experimental and must be tested with the exact SaveInstance version in use.

## Troubleshooting

- **`getscriptbytecode` receives nil:** SaveInstance is passing an invalid or missing Instance to the callback. Check the object passed by the SaveInstance decompiler callback.
- **No supported Base64 encoder:** Your executor does not expose one of the encoder functions listed above.
- **HTTP 429 persists:** The adapter now serializes requests and retries with backoff. Set SaveInstance decompile concurrency to 1, wait for the rate limit window to reset, and try a smaller export. Repeated 429 responses may indicate a server-side quota that the client cannot change.
- **HTTP/API error:** Inspect the HTTP status and response body.
- **Provider registers but is never called:** Your SaveInstance build likely uses a different decompiler interface. Its source or exact version is required to implement the correct hook.

## Legal and safety note

Use this adapter only with scripts and bytecode you are authorized to access. It does not provide access to Roblox server-side source code.
