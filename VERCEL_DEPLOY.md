# Deploy Xynx Decompiler 7v on Vercel (Hobby / $0)

## Before you deploy

Vercel's Hobby plan is free within its monthly quotas and is intended for personal, non-commercial use. The Vercel Terms set a minimum account age of 16. If you are under 18, ask a parent or guardian to help with the account and deployment setup.

This Vercel edition is optimized for Roblox Luau bytecode uploaded by the user. It is not a Roblox client, executor, or game-server extractor.

## Steps

1. Download and extract `Xynx-Decompiler-7v-Vercel.zip`.
2. Create a GitHub repository and upload the **contents** of the extracted folder to the repository root. `main.py`, `requirements.txt`, `vercel.json`, and `frontend/` must be at the top level.
3. Open <https://vercel.com/new> and import that GitHub repository.
4. Keep the project root as the Root Directory. Do not set a custom Build Command or Output Directory; Vercel detects the FastAPI app from root `main.py` and installs `requirements.txt`.
5. Choose the Hobby plan and deploy.
6. Open your deployment URL and check `/health`, `/languages`, and `/docs`.

## Vercel environment settings

No environment variables are required for the included Luau parser. Optional variables:

- `MAX_BYTECODE_BYTES=3145728` — 3 MiB maximum input.
- `RATE_LIMIT_PER_MIN=30` — in-process per-IP request limit.
- `ALLOWED_ORIGINS=*` — CORS origins; keep same-origin browser use where possible.
- `WASM_URL=https://your-compatible-engine.example` — optional external engine for Lua 5.x/LuaJIT; not required for Roblox Luau.
- `WASM_TOKEN=...` — optional bearer token for that external WASM engine.
- `BETTERDECOMPILER_URL=https://your-cleaner.example` and `BETTERDECOMPILER_TOKEN=...` — optional remote cleaner.

Never commit private tokens to GitHub. Add them only in Vercel Project → Settings → Environment Variables, then redeploy.

## Free-plan constraints to know

- Vercel Hobby is $0 for personal, non-commercial projects within its monthly quotas. The current plan includes 2 GB memory and 1 vCPU per Function; Fluid Compute allows up to 300 seconds on Hobby. Usage caps still apply.
- The default function request-body ceiling is 4.5 MB. This project caps bytecode at 3 MiB so Base64 JSON requests stay below that ceiling.
- Vercel’s terms require account holders to be at least 16 years old. If you are under 18, ask a parent or guardian to help with account and deployment decisions.
- The app is serverless: requests may run on different instances. Its in-memory rate limiter is therefore best-effort, not a global limit.
- Uploads are processed in memory and are not stored permanently.
- If a request is too large, Vercel may return `413 FUNCTION_PAYLOAD_TOO_LARGE` before the application runs.

## Verify deployment

- `GET /health` should return JSON with `ok: true` and `features.luau: true`.
- `GET /languages` should list `auto` and `luau` when no external WASM service is configured.
- Upload a Luau bytecode file you own or are authorized to inspect. Current best-effort decompilation is not guaranteed to recover exact original source.
- `GET /docs` opens the FastAPI API documentation.
## ReleaseLuau native VM build

The repository package is listed in `requirements.txt`. During package installation, `setup.py` attempts to compile `engines/releaseluau/main.cpp` with a C++17 compiler and package the executable into the Python function. No `RELEASE_LUAU_COMMAND` environment variable is needed when that bundled binary is present. The optional variable can still override the executable with an argv template containing `{input}`, `{output}`, and `{seed}`.

After deploying, open `/api/engines` and verify that `release_luau.available` is `true`. If it is false, the Vercel build did not provide a usable C++ toolchain or did not package the executable; the API intentionally returns HTTP 503 instead of falling back to a fake obfuscator. In that case, Vercel's Python function cannot run this native engine as deployed, and the build environment must be adjusted before enabling Release builds.

ReleaseLuau VM v1 supports only the documented source subset in the README. It is not a complete Luau compiler; unsupported syntax is rejected. Validate generated scripts in Roblox Luau before production use.
