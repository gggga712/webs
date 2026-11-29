# Third-party Luau decompiler backends

Xynx keeps a single Luau-only API and uses native engines as optional local
backends. The Python parser remains the fallback for Vercel and deployments
where the native binaries are not installed.

## Integrated backends

| Backend | Upstream | Pinned revision | License | Role |
|---|---|---|---|---|
| JTE Lua Decompiler | https://github.com/jte/lua-decompiler | `feef0240126d8b0e34db0dff4c63608ccb2aa265` | MIT OR Apache-2.0 | First-choice native Luau backend; upstream documents Luau bytecode v3-v14 |
| PumbaaDev Luau Decompiler | https://github.com/PumbaaDev/luau-decompiler | `ee07098c31e11601a9ca434bc12932a4ded65f7b` | MIT | Secondary native backend; upstream documents Luau bytecode v3-v9 |

The backend runner invokes binaries without a shell, uses per-request temporary
files, applies a timeout, caps returned source size, and falls through to the
next engine when one fails. The Python parser is always retained as the final
fallback.

## Not bundled

https://github.com/xgladius/luauDec is tracked as a research reference only.
The inspected upstream repository has no declared license, and its current
`main.cpp` compiles a hard-coded demonstration snippet instead of accepting a
bytecode file. Xynx does not copy or build that source until its licensing and
input interface are clarified.

## Runtime configuration

- `XYNX_LUAU_ENGINE_ORDER=jte,pumbaa,python` — engine order (Python is always
  appended as the final fallback).
- `XYNX_JTE_DECOMPILER_BIN=/path/to/xynx-jte-decompiler` — optional JTE CLI.
- `XYNX_PUMBAA_DECOMPILER_BIN=/path/to/luau-decompiler` — optional Pumbaa CLI.
- `XYNX_ENGINE_TIMEOUT=55` — per-native-engine timeout in seconds.

The `Dockerfile.http` image builds the two pinned Rust projects and installs
their binaries. Vercel continues to run the Python fallback because its
serverless build does not compile or ship these native executables.
