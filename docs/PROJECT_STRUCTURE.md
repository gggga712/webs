# Project structure

The repository is being organized incrementally around a single production application. Root-level deployment manifests and the compatibility entrypoint are intentionally preserved while code is separated.

```text
.
├── backend/                 # FastAPI application package
│   ├── app.py               # Application implementation
│   └── __init__.py
├── frontend/                # Browser UI served by the frontend deployment
├── engines/
│   ├── luau/                # Roblox Luau engine boundary
│   ├── lua/                 # Lua 5.1–5.5 and LuaJIT engine boundary
│   └── luau_backends.py     # Current shared compatibility adapter
├── parser.py                # Bytecode parsing and analysis
├── cleaner.py               # Output cleanup
├── tests/                   # API and engine tests
├── docs/                    # Project and API documentation
├── deploy/                  # Deployment documentation
├── main.py                  # Compatibility ASGI entrypoint (main:app)
├── vercel.json              # Vercel routing; expects root entrypoint
├── Dockerfile.http          # Railway/container build
└── railway*.json            # Railway deployment manifests
```

## Compatibility policy

- Keep `main:app` working for existing Vercel and Railway deployments.
- Keep the frontend at `frontend/index.html`; the application resolves it relative to the repository root.
- Keep parser, cleaner, and current engine adapter at their existing paths until imports, container packaging, and tests are migrated together.
- `source-projects/` and `Xynx-Decompiler-7v-Vercel/` contain historical project snapshots. They are not the production entrypoint and are intentionally left untouched in this safe refactor.
- Roblox Luau remains supported alongside standard Lua and LuaJIT. This refactor changes code organization, not language support.
