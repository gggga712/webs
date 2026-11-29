# Standard Lua and LuaJIT engines

Standard Lua 5.1–5.5 and LuaJIT bytecode are routed through `decompile_standard_lua` in `engines/luau_backends.py` today. This directory reserves a clear home for the standard Lua implementation. The current adapter is deliberately retained until native-engine packaging and runtime tests are verified.
