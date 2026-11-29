# Xynx Decompiler 7v — deployment guide

This archive contains the Xynx Decompiler 7v frontend, the Cloudflare Pages API router, and the WASM bytecode engine. The public site is the Pages project in `kynx-site-v4/`; the engine is the Worker in `upstream-worker/`.

## Project layout

```text
kynx-full/
├── kynx-site-v4/
│   ├── index.html       # Xynx UI + Endpoints reference
│   └── _worker.js       # public API routes and engine proxy
└── upstream-worker/
    ├── src/index.js    # WASM engine, health, and CFG API
    ├── src/unluac_wasm.js
    ├── src/unluac_wasm_bg.wasm
    └── wrangler.toml
```

## 1. Deploy the WASM engine

```bash
cd upstream-worker
npm install
wrangler deploy
```

The deployed Worker exposes `GET /health`, `GET /`, `POST /decompile`, and `POST /api/cfg`. The included WASM build advertises its supported dialects and option values from `/health`.

To protect the engine, generate a token and set it as a Worker secret:

```bash
openssl rand -hex 32
wrangler secret put UPSTREAM_TOKEN
```

Keep the token private. Do not put it in browser code or commit it to this repository.

## 2. Deploy the Pages frontend and API

From the project root:

```bash
cd ../kynx-site-v4
wrangler pages deploy . --project-name=xynx-decompiler-7v
```

In Cloudflare Pages → Settings → Variables and Secrets, configure:

| Name | Type | Purpose |
|---|---|---|
| `UPSTREAM` | Variable | Full URL of the engine Worker's `/decompile` endpoint. |
| `UPSTREAM_TOKEN` | Secret | Same secret configured on the engine Worker, if enabled. |
| `RATE_LIMIT_PER_MIN` | Variable | Requests per IP per minute; default `30`, set `0` to disable. |
| `ALLOWED_ORIGIN` | Variable | CORS allow-origin value; default `*`. |

The default `UPSTREAM` is `https://kynx-upstream.kynxyy.workers.dev/decompile`. Set it to your own deployed Worker URL before publishing if you use a different engine project.

## Public endpoints

All public endpoints are served from the Pages domain.

| Method | Route | Request body | Response |
|---|---|---|---|
| `GET` | `/` | none | Service info JSON for API clients; HTML app for browsers requesting `text/html`. |
| `GET` | `/health` | none | JSON live site + engine status; `502` if the engine health check fails. |
| `GET` | `/languages` | none | JSON language catalog and complete endpoint list. |
| `POST` | `/decompile` | JSON `{"script":"<base64>","dialect":"luau","options":{...}}` or Base64 body | Plain-text source; JSON `{"data":"..."}` when the JSON request includes `options`. |
| `POST` | `/api/decompile` | JSON `{"bytecodeBase64":"..."}` (also accepts `script`) | JSON `{"ok":true,"output":"..."}`. |
| `POST` | `/v1/decompile`, `/v4/decompile`, `/bytefall/decompile` | Same input as `/decompile` | Plain-text source. |
| `POST` | `/luau/decompile` | Base64 text or JSON | Plain-text source; Luau dialect is enforced. |
| `POST` | `/lua/decompile` | Base64 text or JSON with optional `dialect` | Plain-text source. |
| `POST` | `/konstant/decompile` | Raw bytecode bytes (`application/octet-stream` or `text/plain`) | Plain-text source. |
| `POST` | `/api/cfg` | JSON `{"bytecodeBase64":"..."}` or `{"bytecode":"..."}` | JSON `{"ok":true,"source":"...","protos":[...],"cfgs":[...]}` from the rich WASM result. |
| `POST` | `/api/disassemble` | JSON | `501` — not supported in the bundled engine. |
| `POST` | `/api/clean` | JSON `{"source":"..."}` | `501` — cleaner is not bundled. |
| `POST` | `/api/compile` | JSON `{"source":"..."}` | `501` — compiler is not bundled. |

`OPTIONS` preflight requests return `204`. Decompile routes require `POST`; other methods receive `405`.

## Request examples

### Decompile with options (JSON response)

```bash
curl -X POST https://YOUR-PAGES-DOMAIN/decompile \
  -H 'Content-Type: application/json' \
  -d '{"script":"BASE64_BYTECODE","dialect":"luau","options":{"naming":{"mode":"heuristic"}}}'
```

Success response:

```json
{"data":"-- decompiled by Xynx Decompiler\nprint(\"hello\")"}
```

### Decompile with the JSON API response contract

```bash
curl -X POST https://YOUR-PAGES-DOMAIN/api/decompile \
  -H 'Content-Type: application/json' \
  -d '{"bytecodeBase64":"BASE64_BYTECODE"}'
```

Response shape:

```json
{"ok":true,"output":"print(\"hello\")"}
```

### Raw bytecode

```bash
curl -X POST https://YOUR-PAGES-DOMAIN/konstant/decompile \
  -H 'Content-Type: application/octet-stream' \
  --data-binary @script.luac
```

### CFG metadata

```bash
curl -X POST https://YOUR-PAGES-DOMAIN/api/cfg \
  -H 'Content-Type: application/json' \
  -d '{"bytecodeBase64":"BASE64_BYTECODE","dialect":"luau"}'
```

## Dialects and options

The bundled engine currently advertises these dialect identifiers: `auto`, `lua5.1`, `lua5.2`, `lua5.3`, `lua5.4`, `lua5.5`, `luajit`, and `luau`. Use `/languages` or the upstream `/health` response for the exact values available in the deployed WASM build.

The UI's `INFER` naming mode maps to `options.naming.mode = "heuristic"`; `RAW` maps to `"debug-like"`. The equivalent query parameter is `renaming=INFER|RAW` and it is ignored when an explicit `options` object is supplied. The `mode=disasm` query returns `501`, matching `/api/disassemble`. Additional options such as parse/generate settings are passed through to the WASM engine. Unsupported option values are rejected by the engine with an explanatory `422` error.

## Limits and response codes

- Maximum decoded bytecode size: `4 MB`.
- Rate limit: `30` requests per IP per minute by default (best-effort per Worker isolate).
- `200`: success.
- `400`: empty input, invalid JSON/Base64, invalid options shape, or unsupported dialect.
- `401`/`403` from engine auth are translated by the Pages proxy to `502` with a credential hint.
- `405`: wrong HTTP method.
- `413`: body or decoded bytecode exceeds the size limit.
- `422`: malformed bytecode, unsupported bytecode version, or unsupported option value.
- `429`: rate limit exceeded.
- `501`: endpoint is intentionally not implemented in this bundled build.
- `502`: upstream engine is unreachable or fails its health check.

The decompiler is best-effort: malformed or newer unsupported bytecode may not decompile. The site and engine are separate Cloudflare deployments; deploying the source archive does not itself publish a live website.
