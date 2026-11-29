# Xynx Decompiler — project structure

This repository contains one canonical application at the repository root. The historical projects under `source-projects/` are retained as reference material and are not the deployment entrypoint.

## Canonical application

```text
.
├── main.py                     # Main HTTP/API application and dialect routing
├── parser.py                   # Luau bytecode parsing and analysis
├── cleaner.py                  # Decompiled source cleanup and formatting
├── engines/
│   ├── __init__.py
│   └── luau_backends.py        # Luau and standard Lua/LuaJIT engine adapters
├── frontend/
│   └── index.html              # Main web interface
├── api/
│   └── index.py                # Serverless API entrypoint (where supported)
├── integrations/
│   ├── README.md
│   └── saveinstance_xynx.luau  # Roblox integration script
├── optional-wasm-engine/
│   └── render-wasm/            # Optional WebAssembly renderer
├── tests/                      # API, parser, backend and websocket tests
├── docs/                       # Project architecture and developer documentation
├── .github/
│   └── workflows/              # CI workflows
├── Dockerfile                  # Default container build
├── Dockerfile.http             # HTTP/hybrid container build
├── railway*.json               # Railway deployment configurations
├── vercel.json                 # Vercel configuration
└── requirements.txt            # Python dependencies
```

## Runtime responsibilities

- **Frontend:** `frontend/index.html`
- **HTTP API and routing:** `main.py`
- **Luau parsing and analysis:** `parser.py`
- **Backend adapters:** `engines/luau_backends.py`
- **Roblox integration:** `integrations/`
- **Optional browser/WASM support:** `optional-wasm-engine/`
- **Automated checks:** `tests/` and `.github/workflows/`

## Supported bytecode families

The intended interface is a single website with automatic detection and an explicit dialect selector for Roblox Luau, standard Lua 5.1–5.5, and LuaJIT 2.0/2.1. Engine availability depends on the native binaries included in the selected deployment image; a configured selector alone does not guarantee that a runtime engine is installed.

## Historical source projects

`source-projects/` contains earlier snapshots and related prototypes. Keep these separate from the canonical root application. Do not deploy a nested snapshot by accident, and do not delete historical files as part of routine maintenance.

## Change policy

1. Make production changes in the canonical root paths listed above.
2. Add automated tests under `tests/` for routing and engine behavior.
3. Update deployment files only when the corresponding runtime requirements are verified.
4. Keep historical snapshots untouched unless a deliberate migration is planned.
