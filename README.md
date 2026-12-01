# Xynx Decompiler

**Xynx** — multi-format bytecode decompiler for **Roblox Luau**, **standard Lua 5.1–5.5**, and **LuaJIT 2.0/2.1**. Output is emitted as `.luau` for Roblox Luau and `.lua` for standard Lua / LuaJIT.

[![Python tests](https://github.com/gggga712/xynx.decompile/actions/workflows/tests.yml/badge.svg)](https://github.com/gggga712/xynx.decompile/actions/workflows/tests.yml)
[![Native engine regression](https://github.com/gggga712/xynx.decompile/actions/workflows/native-engine-regression.yml/badge.svg)](https://github.com/gggga712/xynx.decompile/actions/workflows/native-engine-regression.yml)
[![Vercel native container](https://github.com/gggga712/xynx.decompile/actions/workflows/vercel-native-container.yml/badge.svg)](https://github.com/gggga712/xynx.decompile/actions/workflows/vercel-native-container.yml)

**Production:** [xynxdecompile.vercel.app](https://xynxdecompile.vercel.app) · [xynx.site](https://xynx.site) · [www.xynx.site](https://www.xynx.site)

---

## Overview

Xynx accepts compiled bytecode and delegates source recovery to native decompiler engines. Its Python parser provides Luau bytecode parsing, disassembly, CFG inspection, and conservative SSA-related analysis; it is **not** a substitute source decompiler.

The project separates three concerns:

- **Native source recovery:** JTE and PumbaaDev.
- **Python analysis:** bytecode parsing, disassembly, CFG and SSA-related reports.
- **Source obfuscation:** ReleaseLuau, a separate C++17 VM obfuscator with a deliberately limited input-language subset.

Decompiler output is best-effort. It is not guaranteed to reproduce the original source text, comments, formatting, local variable names, or every control-flow construct.

## Features

- Roblox Luau bytecode decompilation through native engines.
- Standard Lua 5.1–5.5 and LuaJIT 2.0/2.1 through JTE when that binary is installed.
- Luau bytecode parsing and disassembly, including instruction AUX-word handling.
- CFG and conservative register SSA analysis endpoints.
- Heuristic semantic naming for selected, recognizable module/class patterns.
- FastAPI backend and browser frontend.
- Vercel native-container and Docker/Railway deployment configurations.
- Optional Redis-backed coordination for deployments configured with `REDIS_URL`.
- Separate ReleaseLuau source-obfuscation endpoint.


### ReleaseLuau input compatibility

The native ReleaseLuau obfuscator currently supports a deliberately small source subset: single-variable `local` assignments, arithmetic/comparisons, concatenation, global calls, property reads, colon-method calls, literals, and `return`. It does **not** yet implement general Luau control flow (`if`, loops), functions/closures, table constructors/indexing, type annotations, or compound assignments. The UI's **Check Luau Compatibility** action calls `POST /api/obfuscate/analyze`. The endpoint optionally validates syntax with the official `luau-compile` compiler, then uses the native ReleaseLuau parser as the authoritative supported-subset gate. It rejects unsupported source before obfuscation; a passing check is still not a runtime-equivalence guarantee. Run generated code in Roblox Studio before use.

## Architecture

```text
.luau / .lua bytecode
        |
        v
 Input validation and dialect detection
        |
        +------------------------------+
        |                              |
        v                              v
 Native source recovery          Python analysis
        |                              |
   +----+----+                    +----+----+
   |         |                    |         |
  JTE     PumbaaDev              Parser    CFG / SSA
   |         |                    |         |
   +----+----+                    +----+----+
        |
        v
  .luau / .lua source
```

The Python analysis path does not claim to recover source. The native engines are pinned to upstream revisions in the container build; see [THIRD_PARTY_ENGINES.md](./THIRD_PARTY_ENGINES.md).

## Native engines

| Engine | Formats | Role |
|---|---|---|
| **JTE (Rust)** | Lua 5.1–5.5, LuaJIT 2.0/2.1, Luau v3–v14 (upstream documented range) | Primary native engine |
| **PumbaaDev (Rust)** | Luau v3–v9 (upstream documented range) | Secondary Luau engine |
| **Xynx Python** | Luau structural parsing and analysis | Parser/disassembler; no source recovery |

Luau engine order is controlled by `XYNX_LUAU_ENGINE_ORDER`. The default is:

```bash
XYNX_LUAU_ENGINE_ORDER=jte,pumbaa
```

Only installed native engines can be selected. Standard Lua and LuaJIT source recovery requires the JTE executable. Upstream version ranges describe documented engine support, not a guarantee that every Roblox client build or opcode variant decompiles perfectly.

### Engine status

Check the actual deployment rather than assuming that a binary is installed:

```bash
curl -fsS https://xynxdecompile.vercel.app/api/engines
```

The response reports JTE, PumbaaDev, Python analysis capability, and Lua-family engine availability.

## Semantic naming

Luau bytecode normally does not preserve original local variable names unless debug information is present. Xynx therefore cannot promise recovery of stripped names.

The native adapter supports naming options:

| Mode | Behavior |
|---|---|
| `raw` | Preserve engine-generated names |
| `heuristic` | Apply conservative semantic naming where a recognized pattern provides enough evidence |
| `off` | Disable the semantic naming pass |

Example:

```json
{
  "script": "<base64-bytecode>",
  "dialect": "luau",
  "options": {
    "naming": { "mode": "heuristic" }
  }
}
```

Heuristics are intentionally conservative. They do not rename every register, infer arbitrary domain-specific names, or reconstruct stripped debug symbols. See [engines/semantic_naming.py](./engines/semantic_naming.py).

## API

Base URL: `https://xynxdecompile.vercel.app`

| Endpoint | Method | Purpose |
|---|---:|---|
| `/` | GET | Frontend / web interface |
| `/health` | GET | Backend health and status |
| `/languages` | GET | Supported dialects and endpoint catalog |
| `/api/engines` | GET | Native engine availability |
| `/decompile` | POST | Main decompile endpoint |
| `/v1/decompile` | POST | Plain-text decompile response; Base64 JSON supported |
| `/v4/decompile` | POST | Decompile alias |
| `/bytefall/decompile` | POST | Decompile alias |
| `/api/decompile` | POST | JSON decompile API |
| `/xapi/decompile` | POST | JSON decompile alias |
| `/luau/decompile` | POST | Luau-only decompilation |
| `/lua/decompile` | POST | Standard Lua / LuaJIT decompilation |
| `/konstant/decompile` | POST | Bytecode decompile alias |
| `/api/disassemble` | POST | Luau disassembly |
| `/api/cfg` | POST | CFG analysis |
| `/api/ssa` | POST | Conservative SSA and type-metadata report |
| `/api/clean` | POST | Offline Luau source cleanup |
| `/api/compile` | POST | Luau compilation, if `luau-compile` is installed |
| `/api/obfuscate` | POST | ReleaseLuau source obfuscation |
| `/api/obfuscate/prometheus` | POST | Prometheus AST-based LuaU obfuscation (Weak / Medium / Strong) |
| `/upload` | POST | Multipart bytecode upload and decompilation |

Supported dialect identifiers: `auto`, `luau`, `lua51`, `lua52`, `lua53`, `lua54`, `lua55`, `luajit`.

### Decompile a Base64 bytecode payload

```bash
BYTECODE_BASE64="$(base64 -w0 script.luac)"

curl -X POST "https://xynxdecompile.vercel.app/v1/decompile" \
  -H "Content-Type: application/json" \
  -H "Accept: text/plain" \
  -d "{\"script\":\"${BYTECODE_BASE64}\",\"dialect\":\"luau\",\"options\":{\"naming\":{\"mode\":\"heuristic\"}}}"
```

The V1 endpoint returns source as **plain text**, not a JSON `{ "data": ... }` envelope.

### JSON API

```bash
curl -X POST "https://xynxdecompile.vercel.app/api/decompile" \
  -H "Content-Type: application/json" \
  -d '{"script":"<base64-bytecode>","dialect":"luau"}'
```

The JSON API returns a JSON result containing the decompiled data and queue metadata. Check the HTTP status and error body; a successful request transport does not guarantee semantic equivalence to the original source.

### Endpoint and engine behavior

| Endpoint | Processing path | Notes |
|---|---|---|
| `/decompile`, `/v1/decompile` | Native engine selected for dialect | Luau uses JTE then Pumbaa according to configured order; Lua-family requires JTE |
| `/luau/decompile` | Native Luau engine chain | Returns Luau source |
| `/lua/decompile` | JTE | Returns Lua source; unavailable if JTE is not installed |
| `/api/disassemble` | Python parser | Analysis/disassembly only |
| `/api/cfg` | Python parser | Luau CFG analysis |
| `/api/ssa` | Python parser | Conservative register SSA and type metadata report |

If a required native engine is missing, the API returns an explicit unavailable/error response. The Python parser does not fabricate source output.


## Advanced analysis tools

### Bytecode source diff

`POST /api/diff` accepts two Base64 bytecode payloads, decompiles both with the selected native engine, and returns a unified source diff. Both inputs must resolve to the same dialect.

```bash
curl -X POST "https://xynxdecompile.vercel.app/api/diff" \
  -H "Content-Type: application/json" \
  -d '{
    "script1": "<base64-bytecode-a>",
    "script2": "<base64-bytecode-b>",
    "dialect": "luau",
    "options": {"renamingType": "INFER"}
  }'
```

The response contains `diff`, `identical`, `source1`, and `source2`. The endpoint uses the native decompiler; it does not compare raw bytecode bytes or claim AST equivalence.

### AUX-aware Luau analysis

The Python analysis parser attaches AUX words to their owning instructions and keeps raw bytecode word offsets for disassembly and CFG output. AUX payloads are not emitted as independent opcodes. The SSA report records logical instruction PCs, instruction sizes, AUX values, and known register uses/definitions.

SSA remains a conservative linear register report: control-flow joins are not phi-resolved and dynamic call effects are incomplete. Source recovery still uses the native engines.

## CFG, SSA, and type metadata

The Python analysis API exposes structural information useful for debugging bytecode:

- Instruction decoding and basic-block / control-flow inspection.
- CFG output through `POST /api/cfg`.
- Conservative register SSA output through `POST /api/ssa`.
- A type-metadata report for metadata present in the bytecode.

These endpoints are analysis tools, not a guarantee of complete compiler-grade reconstruction. The separate C++ SSA library under `engines/xynx_ssa/` is an experimental component and must be connected to a complete bytecode decoder and validated before it is described as the production decompiler pipeline.

## SaveInstance integration

See [docs/SAVEINSTANCE_V1.md](./docs/SAVEINSTANCE_V1.md) and [integrations/saveinstance_xynx_v1.luau](./integrations/saveinstance_xynx_v1.luau).

The helper reads bytecode through the executor-provided `getscriptbytecode`, Base64-encodes it, and sends the `script` field to the V1 endpoint. The V1 endpoint returns plain-text source.

SaveInstance saving and Xynx decompilation are separate operations. The helper exposes `decompile(scriptInstance)`; it does not silently hook or replace Universal Syn SaveInstance internals. Use only for scripts you own or are authorized to inspect.


## Troubleshooting: running a decompiled PlayerModule

A decompiled expression such as:

```lua
self.cameras = require(script:WaitForChild("CameraModule"))
self.controls = require(script:WaitForChild("ControlModule"))
```

depends on the original ModuleScript hierarchy. In Roblox, `script` refers to the exact Script or ModuleScript that is currently executing. It does not automatically refer to the original Roblox `PlayerModule`.

If this code is moved into a different ModuleScript or copied into a test place, `script:WaitForChild("CameraModule")` searches under the new script. It may wait indefinitely because the camera and control modules are children of the real `PlayerScripts.PlayerModule`, not the copied script.

### Use the original PlayerModule from a client LocalScript

For a quick Studio test, run this in a **LocalScript** on the client:

```lua
local Players = game:GetService("Players")
local player = Players.LocalPlayer

assert(player, "This test must run on the client")

local playerScripts = player:WaitForChild("PlayerScripts")
local originalPlayerModule = playerScripts:WaitForChild("PlayerModule")

local cameraModuleScript =
    originalPlayerModule:WaitForChild("CameraModule") :: ModuleScript

local controlModuleScript =
    originalPlayerModule:WaitForChild("ControlModule") :: ModuleScript

local cameras = require(cameraModuleScript)
local controls = require(controlModuleScript)

print("CameraModule loaded:", cameras ~= nil)
print("ControlModule loaded:", controls ~= nil)
```

### Full wrapper as a separate ModuleScript

If you want to keep the decompiled class wrapper, save it as a **ModuleScript** and resolve the original modules through `LocalPlayer.PlayerScripts.PlayerModule`:

```lua
--!strict

type CameraModule = any
type ControlModule = any

local PlayerModule = {}
PlayerModule.__index = PlayerModule

function PlayerModule.new()
    local self = setmetatable({}, PlayerModule) :: any

    local player = game:GetService("Players").LocalPlayer
    assert(player, "PlayerModule wrapper must be required on the client")

    local playerScripts = player:WaitForChild("PlayerScripts")
    local originalPlayerModule = playerScripts:WaitForChild("PlayerModule")

    local cameraModuleScript =
        originalPlayerModule:WaitForChild("CameraModule") :: ModuleScript
    local controlModuleScript =
        originalPlayerModule:WaitForChild("ControlModule") :: ModuleScript

    self.cameras = require(cameraModuleScript) :: CameraModule
    self.controls = require(controlModuleScript) :: ControlModule

    return self
end

function PlayerModule:GetCameras(): CameraModule
    return self.cameras
end

function PlayerModule:GetControls(): ControlModule
    return self.controls
end

function PlayerModule:GetClickToMoveController()
    assert(self.controls, "ControlModule not loaded")
    return self.controls:GetClickToMoveController()
end

-- Requiring this ModuleScript returns one cached module result per Luau
-- require environment.
return PlayerModule.new()
```

If the code is placed back inside the original `PlayerScripts.PlayerModule` ModuleScript, keep the original relative `script:WaitForChild(...)` paths. The explicit `LocalPlayer` path is for code moved elsewhere.

Roblox caches a successfully required ModuleScript in its require environment, so requiring the same module again is normally safe. The key issue in this example is resolving the correct ModuleScript instance, not avoiding a second `require()`.

This is a runtime-context issue, not proof of a bytecode decompilation failure: the decompiler can preserve the original relative path correctly while copied code still needs its references adjusted for the new location.

## Deployment

### Vercel

The Vercel project is configured in [vercel.json](./vercel.json):

- Frontend service root: `frontend/`.
- Backend service root: repository root.
- Backend runtime: native container using [Dockerfile.vercel](./Dockerfile.vercel).
- API paths are rewritten to the backend service; the remaining site paths are routed to the frontend.

The Vercel container build compiles and bundles JTE, PumbaaDev, and ReleaseLuau. Verify the live engine availability with `GET /api/engines`.

Deploy using the Vercel CLI:

```bash
vercel deploy
```

### Docker / Railway

The hybrid container build installs the native decompiler engines:

```bash
docker build -f Dockerfile.http -t xynx .
docker run --rm -p 8000:8000 xynx
```

Railway's deployment manifests use `Dockerfile.http` and `/health` as the health-check path.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `XYNX_LUAU_ENGINE_ORDER` | `jte,pumbaa` | Native Luau engine preference |
| `XYNX_JTE_DECOMPILER_BIN` | executable lookup | Optional JTE binary path |
| `XYNX_PUMBAA_DECOMPILER_BIN` | executable lookup | Optional PumbaaDev binary path |
| `XYNX_ENGINE_TIMEOUT` | `120` | Native engine timeout in seconds (clamped to 10–300) |
| `MAX_BYTECODE_BYTES` | application default | Maximum accepted bytecode size |
| `REDIS_URL` | unset | Optional shared Redis coordination |
| `PROMETHEUS_LUA_DIR` | `/opt/prometheus` | Optional Prometheus source directory override |
| `PROMETHEUS_LUAJIT_BIN` | `luajit` lookup | Optional LuaJIT executable override |

Do not assume that an environment variable is configured in every deployment. Inspect deployment settings and `/api/engines` when diagnosing availability.

## Prometheus — AST obfuscation backend

Xynx optionally bundles [Prometheus](https://github.com/prometheus-lua/Prometheus) at pinned revision `a98c50165f2a53f6d765a82eee60dfea53803445`, executed through LuaJIT. It is a separate AST-based obfuscation engine and does not replace ReleaseLuau.

The `POST /api/obfuscate/prometheus` endpoint accepts `source`, `filename`, and one of the `Weak`, `Medium`, or `Strong` presets. The web UI maps Normal (Fast) to Weak, Medium to Medium, and Maximum to Strong. Medium and Strong use Prometheus's VM, string/constant protection, control-flow flattening, and Anti-Tamper pipeline steps.

**Compatibility warning:** Prometheus's own README describes LuaU support as basic and not fully finished. Its presets and AST transforms may not support every Roblox API/type-annotation/runtime construct. A successful transform is not proof of Roblox compatibility. Test each result in Roblox Studio and keep the original source.

**Required attribution:** Based on Prometheus by Elias Oelschner, https://github.com/prometheus-lua/Prometheus

Prometheus is distributed under its own Prometheus License (not the standard MIT license). The upstream license requires the above visible attribution in the UI/public website and a derivative-work statement in this README. The upstream LICENSE is bundled with the Prometheus source under `/opt/prometheus/LICENSE` in container images. See [THIRD_PARTY_ENGINES.md](./THIRD_PARTY_ENGINES.md).

## ReleaseLuau — separate C++17 obfuscator

ReleaseLuau is a source obfuscator, **not a bytecode decompiler**. Its C++ implementation is in `engines/releaseluau/main.cpp`; the Python adapter is `engines/release_luau.py`.

Build it locally:

```bash
bash scripts/build_releaseluau.sh
```

The API endpoint is `POST /api/obfuscate`.

The current v1 implementation supports a limited source subset: local assignments, number/string/boolean/nil literals, arithmetic, comparisons, concatenation, global function calls, and terminal return. Unsupported Luau syntax is rejected; this is not a full Luau compiler. Obfuscation is not unbreakable. Do not embed secrets in protected source, and test generated output in the target Luau runtime.

## Local development

### Backend

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm ci
npm run dev
```

### Tests

```bash
python -m pytest -q
```

Native engine regression is run by the GitHub Actions workflow and builds the pinned native engines and compiler fixtures. The Vercel native-container workflow builds the same Dockerfile used by the Vercel backend and performs container smoke tests.

## CI workflows

| Workflow | File | Purpose |
|---|---|---|
| Python tests | [tests.yml](./.github/workflows/tests.yml) | Python test suite and ReleaseLuau packaging checks |
| Native engine regression | [native-engine-regression.yml](./.github/workflows/native-engine-regression.yml) | Build pinned engines and run real bytecode benchmark fixtures |
| Vercel native container | [vercel-native-container.yml](./.github/workflows/vercel-native-container.yml) | Build the Vercel container and verify health, engine availability, and bytecode transport |

Workflow badges above link to the actual workflow files. Check the Actions page for the latest run result; badges are not a substitute for checking the commit being deployed.

## Known limitations

- Bytecode generally does not preserve comments, original formatting, or stripped local variable names.
- Heuristic names are best-effort and cannot recreate missing debug symbols.
- Opcode recognition does not imply complete source reconstruction for every opcode or bytecode version.
- Complex or irreducible control flow may not be restored to the original structured `if` / loop form.
- Lua 5.x and LuaJIT decompilation requires the native JTE executable.
- Python CFG/SSA endpoints provide analysis output, not a full production-grade source reconstruction pipeline.
- The ReleaseLuau obfuscator accepts only its documented v1 subset.

For implementation status and research notes, see [docs/IMPLEMENTATION_STATUS.md](./docs/IMPLEMENTATION_STATUS.md) and [docs/engine-research/LUAU_ENGINE_RESEARCH.md](./docs/engine-research/LUAU_ENGINE_RESEARCH.md).

## Contributing

1. Create a feature branch.
2. Add or update focused tests for changed behavior.
3. Run `python -m pytest -q`.
4. For engine, parser, or decompiler changes, run the native regression workflow and include representative bytecode fixtures or benchmark output.
5. Open a pull request and wait for the relevant CI workflows to pass.

Do not describe a decompiler behavior as supported solely because an opcode parses. Include a real bytecode fixture and verify the recovered output.

## License

This project is licensed under the MIT License; see [LICENSE](./LICENSE). Third-party engine licenses and pinned revisions are documented in [THIRD_PARTY_ENGINES.md](./THIRD_PARTY_ENGINES.md).

## Disclaimer

Xynx processes bytecode supplied by the user. It does not connect to Roblox clients or retrieve private/server-only scripts. Use only files you own or are authorized to inspect.

## Links

- Repository: https://github.com/gggga712/xynx.decompile
- Issues: https://github.com/gggga712/xynx.decompile/issues
- Production: https://xynxdecompile.vercel.app
