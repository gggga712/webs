# ReleaseLuau validation, regression and quality gates

## Pre-obfuscation gate
`POST /api/obfuscate` runs `analyze_luau_source` before generating output. Unsupported syntax returns HTTP 422 with structured diagnostics; generation does not proceed.

## Compatibility analysis
`POST /api/obfuscate/analyze` accepts `{ "source": "...", "filename": "script.luau" } and returns `compatible`, `astValidation`, `diagnostics` and `supportedSubset`. If `LUAU_COMPILE_BIN` or `luau-compile` is available, its compiler front-end validates Luau syntax/AST first. The native ReleaseLuau parser then remains the authoritative subset gate. The compiler check does not imply that all Luau syntax can be obfuscated.

## AST and diagnostics
Official compiler diagnostics preserve line/column when emitted in `file:line:column: message` form. Native subset-parser errors currently have no source spans and are reported at line 1, column 1; this is explicitly a fallback, not a precise source location.

## Bytecode compatibility and regression
The ReleaseLuau output is source code containing a custom VM, not standard Luau bytecode. Validate it with the target Luau runtime before shipping. CI should build the native VM and run `pytest`; native integration tests are skipped when the binary is unavailable. Regression cases should be added for every accepted or rejected syntax change.

## Quality benchmark
The benchmark must separate deterministic correctness checks from obfuscation heuristics. Track accepted/rejected corpus counts, output bytes, build latency and output diversity across seeds. Do not interpret output size or randomization as proof of semantic equivalence or decompiler resistance. Runtime equivalence requires executing original and generated scripts in a controlled Luau runtime; never execute untrusted benchmark input on the API server.
