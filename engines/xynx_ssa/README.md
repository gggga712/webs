# Xynx SSA (C++)

Native C++17 library for Luau-oriented SSA recovery:

- **CFG** construction (AUX-aware terminators)
- **Lengauer-Tarjan** immediate dominators + dominance frontiers
- **phi placement** + **SSA rename**
- **Expression folding** (pure single-use inlining, constant fold)
- **Region structurer** (`is_diamond_if`, while, for hooks)

Wire to a real bytecode decoder before production use.

## Layout

```
include/xynx/
  cfg.hpp dominators.hpp ssa.hpp expr.hpp structurer.hpp
src/
  cfg.cpp dominators.cpp ssa.cpp expr.cpp structurer.cpp demo_main.cpp
CMakeLists.txt
```

## Build

```bash
cmake -S . -B build && cmake --build build
./build/xynx_ssa_demo
```

## Pipeline

```
code[] -> build_cfg -> LengauerTarjan -> place_phi -> SSARename -> ExpressionFolder -> RegionStructurer
```

## Integration

Path in monorepo: `engines/xynx_ssa/`

Python/Vercel stays educational fallback; Docker/Railway can link this next to JTE/Pumbaa.

## Not included

- Full Luau opcode def/use tables for every opcode
- luauDec (no license / no CLI)
