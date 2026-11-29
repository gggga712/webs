# Xynx Decompiler — SaveInstance Integration

This directory contains an experimental provider adapter for connecting the Xynx Decompiler API to a compatible SaveInstance build.

## API

The adapter sends client-accessible Roblox script bytecode to:

`https://xynxdecompile.vercel.app/api/decompile`

It expects the API to return JSON containing a `data` field with the decompiled Luau source.

## Requirements

- A SaveInstance build that calls a registered decompiler function for Script, LocalScript, and ModuleScript instances.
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

The adapter registers the Xynx function in the executor environment. Your SaveInstance build must actually use that registration hook. The exact hook name and registration mechanism are SaveInstance-version-specific; this adapter has not been verified against every SaveInstance fork.

## Configuration

The adapter currently requests these Xynx options:

- Inferred variable renaming
- Upvalue comments
- Source line-defined comments
- Unicode resolution
- Parameter type annotation handling

The API parser is best-effort. These options do not guarantee perfect source reconstruction.

## Limitations

- Only scripts whose bytecode is accessible to the client can be processed.
- This does not retrieve private server-only scripts or bypass Roblox permissions.
- Large requests may be rejected by the hosting platform or API size limits.
- The adapter is experimental and requires testing with the exact SaveInstance version in use.

## Troubleshooting

- **`getscriptbytecode` receives nil:** SaveInstance is passing an invalid or missing Instance to the provider. Check the object passed by the SaveInstance decompiler callback.
- **No supported Base64 encoder:** Your executor does not expose one of the encoder functions listed above.
- **HTTP/API error:** Check the response status and error body; verify that the API is reachable.
- **Provider registered, but SaveInstance does not call it:** The SaveInstance build likely uses a different decompiler interface. Its source or exact version is needed to implement the correct hook.

## Legal and safety note

Use this adapter only with scripts and bytecode you are authorized to access. It does not provide access to Roblox server-side source code.
