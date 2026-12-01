# ReleaseLuau validation and quality gates

## Pre-obfuscation gate
`POST /api/obfuscate` validates the source with `analyze_luau_source` before generating output. Unsupported syntax returns HTTP 422 with structured diagnostics; generation does not proceed. If the ReleaseLuau engine is unavailable, the route returns HTTP 503.

## Compatibility analysis
`POST /api/obfuscate/analyze` accepts `{ "source": "...", "filename": "script.luau" }` and returns `compatible`, `astValidation`, `diagnostics` and `supportedSubset`. If `LUAU_COMPILE_BIN` or `luau-compile` is available, its compiler front-end validates Luau syntax/AST first. The native ReleaseLuau parser remains the authoritative subset gate.

## Diagnostic locations
Official compiler diagnostics preserve line/column when emitted in `file:line:column: message` form. Native subset-parser errors currently have no source spans and are reported at line 1, column 1; this is a fallback, not a precise source location.

## Runtime validation
ReleaseLuau output is source code containing a custom VM, not standard Luau bytecode. Validate generated scripts in the target Luau runtime before shipping. Static acceptance tests do not prove runtime semantic equivalence or decompiler resistance.

## Benchmark limits
Track accepted/rejected corpus counts, output size, build latency and output diversity separately. Runtime equivalence requires executing original and generated scripts in a controlled Luau runtime. Never execute untrusted benchmark input on the API server.
