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
