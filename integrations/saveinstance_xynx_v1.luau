-- Xynx + Universal Syn SaveInstance
-- Saves the place using USSI and exposes Xynx V1 bytecode decompilation.
-- Use only for experiences and scripts you own or are authorized to inspect.
--
-- USSI project credit: UniversalSynSaveInstance https://discord.gg/wx4ThpAsmw
-- Upstream loader: https://github.com/luau/UniversalSynSaveInstance

local Params = {
    RepoURL = "https://raw.githubusercontent.com/luau/UniversalSynSaveInstance/main/",
    SSI = "saveinstance",
}

local Xynx = {
    API_URL = "https://xynxdecompile.vercel.app/v1/decompile",
}

local ENV = (getgenv and getgenv()) or _G
local HttpService = game:GetService("HttpService")
local httpRequest = (syn and syn.request) or request or http_request
local getBytecode = getscriptbytecode

if type(httpRequest) ~= "function" then
    error("[Xynx] request/http_request is unavailable")
end

if type(getBytecode) ~= "function" then
    error("[Xynx] getscriptbytecode is unavailable")
end

-- Base64-encode raw bytecode. No external JSON or Base64 module is required.
local BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

local function base64Encode(data)
    local output = table.create(math.ceil(#data / 3) * 4)
    local outIndex = 1

    for i = 1, #data, 3 do
        local a = string.byte(data, i) or 0
        local b = string.byte(data, i + 1)
        local c = string.byte(data, i + 2)

        local n = bit32.bor(
            bit32.lshift(a, 16),
            bit32.lshift(b or 0, 8),
            c or 0
        )

        local i1 = bit32.band(bit32.rshift(n, 18), 63) + 1
        local i2 = bit32.band(bit32.rshift(n, 12), 63) + 1
        local i3 = bit32.band(bit32.rshift(n, 6), 63) + 1
        local i4 = bit32.band(n, 63) + 1

        output[outIndex] = string.sub(BASE64_ALPHABET, i1, i1)
        output[outIndex + 1] = string.sub(BASE64_ALPHABET, i2, i2)
        output[outIndex + 2] = b and string.sub(BASE64_ALPHABET, i3, i3) or "="
        output[outIndex + 3] = c and string.sub(BASE64_ALPHABET, i4, i4) or "="
        outIndex += 4
    end

    return table.concat(output)
end

local function decompile(scriptInstance)
    if typeof(scriptInstance) ~= "Instance" then
        error("[Xynx] decompile expects a Script, LocalScript, or ModuleScript instance")
    end

    if not (
        scriptInstance:IsA("Script")
        or scriptInstance:IsA("LocalScript")
        or scriptInstance:IsA("ModuleScript")
    ) then
        error("[Xynx] Unsupported instance class: " .. scriptInstance.ClassName)
    end

    local ok, bytecode = pcall(getBytecode, scriptInstance)
    if not ok then
        error("[Xynx] getscriptbytecode failed: " .. tostring(bytecode))
    end

    if type(bytecode) ~= "string" or #bytecode == 0 then
        error("[Xynx] getscriptbytecode returned empty or invalid bytecode")
    end

    local body = HttpService:JSONEncode({
        script = base64Encode(bytecode),
    })

    local requestOk, response = pcall(function()
        return httpRequest({
            Url = Xynx.API_URL,
            Method = "POST",
            Headers = {
                ["Content-Type"] = "application/json",
                ["Accept"] = "text/plain",
            },
            Body = body,
        })
    end)

    if not requestOk then
        error("[Xynx] HTTP request failed: " .. tostring(response))
    end

    if type(response) ~= "table" then
        error("[Xynx] HTTP library returned an invalid response")
    end

    local status = tonumber(response.StatusCode or response.Status)
    local responseBody = response.Body

    if status ~= 200 then
        error("[Xynx] API returned HTTP " .. tostring(status)
            .. ": " .. tostring(responseBody or "empty response"))
    end

    if type(responseBody) ~= "string" or responseBody == "" then
        error("[Xynx] API returned an empty source response")
    end

    -- V1 returns plain-text source, not a JSON {data: ...} object.
    return responseBody
end

-- Make the function available to the executor session and other scripts.
ENV.decompile = decompile
ENV.XynxDecompile = decompile

-- Load the upstream SaveInstance loader.
local loaderUrl = Params.RepoURL .. Params.SSI .. ".luau"
local fetchOk, loaderSource = pcall(function()
    return game:HttpGet(loaderUrl, true)
end)

if not fetchOk or type(loaderSource) ~= "string" or loaderSource == "" then
    error("[Xynx] Could not download SaveInstance loader: " .. tostring(loaderSource))
end

local compileLoader, compileError = loadstring(loaderSource, Params.SSI)
if type(compileLoader) ~= "function" then
    error("[Xynx] SaveInstance loader compilation failed: " .. tostring(compileError))
end

local loadOk, synsaveinstance = pcall(compileLoader)
if not loadOk or type(synsaveinstance) ~= "function" then
    error("[Xynx] SaveInstance did not return a callable function: " .. tostring(synsaveinstance))
end

local Options = {
    noscripts = true,
    SaveBytecode = true,
    SafeMode = true,
    XML = true,
}

synsaveinstance(Options)

print("[Xynx] SaveInstance finished.")
print("[Xynx] Base64 V1 decompiler available as decompile(scriptInstance).")
