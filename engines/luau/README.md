# Roblox Luau engine

Roblox Luau bytecode handling currently lives in the shared adapter `engines/luau_backends.py`. This directory is the destination for the dedicated Luau implementation as it is separated into modules. The existing adapter remains in place so imports and deployments do not break during the migration.
