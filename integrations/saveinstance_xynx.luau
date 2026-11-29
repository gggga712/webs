-- Xynx Decompiler provider for SaveInstance 420 Edition.
-- Load this AFTER the SaveInstance loader and BEFORE calling saveinstance().
-- Only decompiles Script instances whose bytecode is available to the client.

local ENV = (getgenv and getgenv()) or _G
local API_URL = "https://xynxdecompile.vercel.app/api/decompile"

local httpRequest = request or http_request
local getBytecode = getscriptbytecode
local HttpService = game:GetService("HttpService")

local function encodeBase64(value)
    local encoders = {
        base64encode,
        crypt and crypt.base64 and crypt.base64.encode,
        syn and syn.crypt and syn.crypt.base64 and syn.crypt.base64.encode,
    }

    for _, encoder in ipairs(encoders) do
        if type(encoder) == "function" then
            local ok, encoded = pcall(encoder, value)
            if ok and type(encoded) == "string" and #encoded > 0 then
                return encoded
            end
        end
    end

    error("No supported Base64 encoder found in this executor")
end

local function xynxDecompile(scriptInstance)
    if typeof(scriptInstance) ~= "Instance" then
        error("Xynx: expected a Script instance, got " .. typeof(scriptInstance))
    end

    if not (
        scriptInstance:IsA("Script")
        or scriptInstance:IsA("LocalScript")
        or scriptInstance:IsA("ModuleScript")
    ) then
        error("Xynx: unsupported instance class " .. scriptInstance.ClassName)
    end

    if type(httpRequest) ~= "function" then
        error("Xynx: request/http_request is unavailable")
    end

    if type(getBytecode) ~= "function" then
        error("Xynx: getscriptbytecode is unavailable")
    end

    local bytecode = getBytecode(scriptInstance)
    if type(bytecode) ~= "string" or #bytecode == 0 then
        error("Xynx: getscriptbytecode returned empty or invalid bytecode")
    end

    local payload = {
        script = encodeBase64(bytecode),
        options = {
            renamingType = "INFER",
            upvalueComment = true,
            upvalueCommentInline = false,
            lineDefinedComment = true,
            resolveUnicode = true,
            parameterTypeAnnotations = true,
        },
    }

    local response = httpRequest({
        Url = API_URL,
        Method = "POST",
        Headers = {
            ["Content-Type"] = "application/json",
            ["Accept"] = "application/json",
        },
        Body = HttpService:JSONEncode(payload),
        Timeout = 35,
    })

    if type(response) ~= "table" then
        error("Xynx: HTTP request returned an invalid response")
    end

    local status = tonumber(response.StatusCode or response.Status)
    local body = response.Body

    if type(body) ~= "string" then
        error("Xynx: API response body is missing")
    end

    local decodedOk, decoded = pcall(function()
        return HttpService:JSONDecode(body)
    end)

    if not decodedOk or type(decoded) ~= "table" then
        error("Xynx: API returned invalid JSON (HTTP " .. tostring(status) .. ")")
    end

    if status and (status < 200 or status >= 300) then
        error("Xynx API HTTP " .. status .. ": " .. tostring(decoded.error or body))
    end

    if type(decoded.error) == "string" then
        error("Xynx API: " .. decoded.error)
    end

    if type(decoded.data) ~= "string" or decoded.data == "" then
        error("Xynx: API response did not contain decompiled source")
    end

    return decoded.data
end

-- SaveInstance reads this hook and uses the registered name for its report.
ENV.decompile = xynxDecompile
ENV.__SaveInstanceDecompiler = {
    Name = "Xynx Decompiler",
    Function = xynxDecompile,
}

print("[Xynx] SaveInstance provider registered.")
print("[Xynx] Use DecompileConcurrency = 3 or 4 to stay below the API queue limit.")
