# Xynx Decompiler 7v — changes in this build

- Added the Endpoints page with a complete method/route/request/response table and copyable request examples.
- Implemented `GET /`, live `GET /health`, and `GET /languages` responses in the Pages Worker.
- Added and documented `/decompile`, `/api/decompile`, versioned aliases, `/luau/decompile`, `/lua/decompile`, and raw-byte `/konstant/decompile` behavior.
- Passed the selected dialect and engine options through to the WASM decompiler. The UI exposes Auto, Lua 5.1–5.5, LuaJIT, Luau/Roblox, INFER/RAW naming, File, Hex/Base64, and Raw input modes.
- Added `POST /api/cfg` using the WASM rich decompilation result.
- Kept `POST /api/disassemble`, `/api/clean`, and `/api/compile` explicit HTTP 501 responses because those components are not part of this archive.
- Added 4 MB input limits, CORS preflight handling, and live engine readiness checks.

Validation performed on this source build:
- JavaScript syntax checks for the site router, engine Worker, and inline frontend script.
- 23 Pages Worker smoke assertions for route status and payload behavior.
- End-to-end WASM tests using a small generated Lua 5.1 bytecode chunk for health, decompile JSON contracts, CFG, and dialect rejection.

This ZIP is source code. Deploy the engine Worker and Cloudflare Pages project separately using `README.md`.
