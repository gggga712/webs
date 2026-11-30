# Xynx Decompiler

**Xynx** is a multi-format bytecode decompiler for **Roblox Luau**, **standard Lua 5.1–5.5**, and **LuaJIT 2.0/2.1**. It emits `.luau` for Roblox Luau and `.lua` for standard Lua / LuaJIT.

## Features

- Multi-engine architecture: JTE, PumbaaDev, and the Xynx Python fallback.
- Luau bytecode parsing and disassembly, including opcode and AUX-word handling.
- Analysis endpoints for control-flow graphs (CFG) and SSA output.
- Web UI and REST API.
- Vercel deployment for the Python backend; Docker / Railway deployment for native decompiler engines.
- Separate **ReleaseLuau C++17 VM obfuscator** for a deliberately limited source-language subset.

## Architecture overview

The decompiler pipeline is organized around these stages:

```text
Bytecode
   |
   v
Parse header, strings, prototypes, constants and instructions
   |
   v
Decode instructions and AUX words
   |
   v
Build basic blocks and control-flow graph (CFG)
   |
   v
Run bytecode analysis / SSA representation
   |
   v
Recover expressions and control-flow regions where supported
   |
   v
Emit readable Luau or Lua source
```

This is an architectural overview, not a claim that every stage is a complete production-grade SSA reconstruction for every bytecode version. Exact recovery depends on the selected engine, bytecode version, and available debug metadata.

## Decompiler engines

| Engine | Languages / formats | Role |
|---|---|---|
| **JTE (Rust)** | Lua 5.1–5.5, LuaJIT 2.0/2.1, Luau versions supported by the pinned upstream build | Primary native engine where installed |
| **PumbaaDev** | Roblox Luau versions supported by the pinned upstream build (documented v3–v9 range) | Native Luau fallback |
| **Xynx Python** | Roblox Luau analysis and fallback | Python backend, including Vercel |

Luau engine order can be configured with:

```bash
XYNX_LUAU_ENGINE_ORDER=jte,pumbaa,python
```

The standard Lua / LuaJIT paths require the JTE native executable. See [THIRD_PARTY_ENGINES.md](./THIRD_PARTY_ENGINES.md) for upstream revisions and licenses, and [docs/engine-research/LUAU_ENGINE_RESEARCH.md](./docs/engine-research/LUAU_ENGINE_RESEARCH.md) for the comparison and roadmap.

## CFG and SSA analysis

The analysis pipeline exposes CFG and SSA-related representations through the API. The intended compiler-analysis concepts are:

1. **CFG construction:** identify leaders, jump targets, fall-through edges, and terminators. AUX words belonging to instructions such as `GETIMPORT`, `GETTABLEKS`, and `NAMECALL` must not be decoded as standalone instructions.
2. **Dominators:** compute immediate dominators for reachable basic blocks.
3. **Dominance frontiers:** identify where definitions from different paths can meet.
4. **Phi placement and renaming:** represent merged register values and versioned definitions.
5. **Expression recovery:** fold safe, single-use expressions while preserving side effects.
6. **Control-flow recovery:** reconstruct structured branches and loops where the bytecode graph permits it; irreducible flow may require lower-level output.

These are analysis concepts and goals; do not assume every optimization or structuring pass is fully implemented for all opcodes and bytecode versions.

## Luau opcode families

The parser/disassembler recognizes opcode families including:

| Category | Examples |
|---|---|
| Constants and moves | `LOADNIL`, `LOADB`, `LOADN`, `LOADK`, `MOVE` |
| Globals and upvalues | `GETGLOBAL`, `SETGLOBAL`, `GETUPVAL`, `SETUPVAL` |
| Imports and tables | `GETIMPORT`, `GETTABLE`, `GETTABLEKS`, `SETTABLE`, `NEWTABLE`, `SETLIST` |
| Arithmetic | `ADD`–`POW`, `ADDK`–`POWK`, `IDIV`, `IDIVK` |
| Calls and closures | `CALL`, `NAMECALL`, `FASTCALL*`, `NEWCLOSURE`, `DUPCLOSURE`, `CAPTURE` |
| Branches | `JUMP*`, `JUMPIF*`, `JUMPXEQK*` |
| Loops | `FORNPREP`, `FORNLOOP`, `FORGPREP*`, `FORGLOOP` |
| Returns and varargs | `RETURN`, `GETVARARGS`, `PREPVARARGS` |

Opcode availability and encoding vary by Luau bytecode version. Recognition in the parser does not imply complete decompilation support for every opcode.

## API

| Endpoint | Method | Description |
|---|---|---|
| `/` | GET | Web interface |
| `/health` | GET | Health and backend status |
| `/languages` | GET | Supported dialects |
| `/api/engines` | GET | Engine availability |
| `/decompile` | POST | Main decompile endpoint |
| `/v1/decompile` | POST | Versioned Base64 JSON input, plain-text source output |
| `/api/decompile` | POST | Queued JSON decompile |
| `/luau/decompile` | POST | Luau decompile |
| `/lua/decompile` | POST | Standard Lua / LuaJIT decompile |
| `/api/disassemble` | POST | Disassembly |
| `/api/cfg` | POST | Control-flow graph |
| `/api/ssa` | POST | SSA analysis representation |
| `/api/clean` | POST | Offline source cleanup |
| `/api/compile` | POST | Luau compilation when `luau-compile` is installed |
| `/api/obfuscate` | POST | ReleaseLuau C++ VM obfuscation |

Supported dialect values: `auto`, `luau`, `lua51`, `lua52`, `lua53`, `lua54`, `lua55`, `luajit`.

### Example request

```bash
curl -X POST https://xynxdecompile.vercel.app/decompile \
  -H "Content-Type: application/json" \
  -d '{
    "script": "<base64-bytecode>",
    "dialect": "luau",
    "options": {
      "naming": { "mode": "heuristic" }
    }
  }'
```

## SaveInstance integration

See [SaveInstance + Xynx V1](./docs/SAVEINSTANCE_V1.md) and [`integrations/saveinstance_xynx_v1.luau`](./integrations/saveinstance_xynx_v1.luau) for the executor-side integration. It Base64-encodes script bytecode and sends the `script` JSON field to the V1 endpoint, which returns plain-text source. SaveInstance saving and decompilation are separate operations; the helper does not hook USSI internals.

## Deployment

### Vercel

Vercel serves the Python backend. Native decompiler availability depends on the configured deployment build and bundled executables; check `GET /api/engines` rather than assuming a native engine is present.

```bash
vercel deploy
```

### Docker / Railway

Use the container build for native engine deployments:

```bash
docker build -f Dockerfile.http -t xynx .
docker run --rm -p 8000:8000 xynx
```

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `XYNX_LUAU_ENGINE_ORDER` | `jte,pumbaa,python` | Luau engine priority |
| `XYNX_JTE_DECOMPILER_BIN` | unset | JTE executable path |
| `XYNX_PUMBAA_DECOMPILER_BIN` | unset | PumbaaDev executable path |
| `XYNX_ENGINE_TIMEOUT` | `55` | Native decompiler timeout in seconds |
| `MAX_BYTECODE_BYTES` | deployment-dependent | Maximum decoded bytecode size |
| `REDIS_URL` | unset | Shared queue coordination across replicas |

## ReleaseLuau — C++17 VM obfuscator

ReleaseLuau is a separate source obfuscation feature; it is not the bytecode decompiler engine. Its implementation is in `engines/releaseluau/main.cpp`, with the Python API adapter in `engines/release_luau.py`.

Build the native executable locally:

```bash
bash scripts/build_releaseluau.sh
```

The output executable is `engines/bin/releaseluau`. The API endpoint is `POST /api/obfuscate`. An optional `RELEASE_LUAU_COMMAND` environment variable can override the bundled executable and must include `{input}`, `{output}`, and `{seed}` placeholders.

**v1 supported subset:** local assignments, number/string/boolean/nil literals, arithmetic, comparisons, concatenation, global function calls, and a terminal return. Unsupported Luau syntax is rejected with a compile error; this is not a full Luau compiler. Each build randomizes VM opcode mapping and constant data. Obfuscation is not unbreakable, so do not embed secrets in protected source and test generated output in the target Luau runtime.

## Limitations

- Bytecode does not preserve comments, original formatting, or necessarily all original local names.
- Reconstruction quality depends on bytecode version, debug metadata, compiler settings, and engine support.
- Some control-flow graphs cannot be represented as structured `if` / loop statements without gotos or duplicated code.
- A listed or recognized opcode is not a guarantee of complete decompilation support.
- Vercel and container deployments may have different native-engine availability; inspect `/api/engines`.

## License and third-party engines

See [THIRD_PARTY_ENGINES.md](./THIRD_PARTY_ENGINES.md) for pinned upstream revisions and license information.

## Disclaimer

Xynx processes bytecode supplied by the user. It does not connect to Roblox clients or retrieve private/server-only scripts. Use only files you own or are authorized to inspect.
