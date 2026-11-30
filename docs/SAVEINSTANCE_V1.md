# SaveInstance + Xynx V1 integration

File: `integrations/saveinstance_xynx_v1.luau`

This executor-side integration:

1. Defines `decompile(scriptInstance)` and exposes it as `getgenv().decompile`.
2. Reads bytecode with `getscriptbytecode`.
3. Base64-encodes the bytes and POSTs JSON containing only `script` to `https://xynxdecompile.vercel.app/v1/decompile`.
4. Reads the endpoint's **plain-text** source response (not a JSON `data` field).
5. Loads the upstream Universal Syn SaveInstance loader and invokes it with the requested options.

## Usage

Run the Luau file in an executor that supports `getscriptbytecode`, `loadstring`, `game:HttpGet`, and an HTTP request function.

To decompile one accessible script instance manually after the integration loads:

```lua
local source = decompile(game:GetService("Players").LocalPlayer.PlayerScripts:FindFirstChildWhichIsA("LocalScript"))
print(source)
```

The SaveInstance call uses:

```lua
local Options = {
    noscripts = true,
    SaveBytecode = true,
    SafeMode = true,
    XML = true,
}
synsaveinstance(Options)
```

**Important:** SaveInstance's save operation and Xynx decompilation are separate operations. The script exposes `decompile(instance)`; it does not silently replace or hook USSI's internal decompiler. Call it for each script instance you are authorized to inspect.

The API request is Base64 JSON as required by V1. The response is plain text. This file uses Roblox `HttpService:JSONEncode`, so the bundled `json.lua` implementation is not needed.

USSI is an independent upstream project. Its loader is fetched from its upstream repository at runtime; this repository does not redistribute its source. Preserve the upstream project's required credit and license notices when modifying or redistributing that project.
