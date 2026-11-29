-- Xynx Decompiler provider for compatible SaveInstance builds.
-- Load AFTER SaveInstance and BEFORE calling saveinstance().
-- Only processes Script instances whose bytecode is available to the client.

local ENV = (getgenv and getgenv()) or _G
local API_URL = "https://xynxdecompile.vercel.app/api/decompile"

local httpRequest = request or http_request
local getBytecode = getscriptbytecode
local HttpService = game:GetService("HttpService")
local waitFn = (task and task.wait) or wait

-- Shared gate: serializes requests even when SaveInstance uses parallel workers.
local gate = ENV.__XynxRequestGate
if type(gate) ~= "table" then
    gate = { Busy = false, LastRequest = 0 }
    ENV.__XynxRequestGate = gate
end

local MIN_REQUEST_INTERVAL = 1.5
local MAX_ATTEMPTS = 5
local REQUEST_TIMEOUT = 45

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

    error("Xynx: no supported Base64 encoder found")
end

local function getHeader(headers, wanted)
    if type(headers) ~= "table" then
        return nil
    end

    for key, value in pairs(headers) do
        if type(key) == "string" and string.lower(key) == string.lower(wanted) then
            return value
        end
    end

    return nil
end

local function acquireGate()
    while gate.Busy do
        waitFn(0.1)
    end

    gate.Busy = true

    local elapsed = os.clock() - (tonumber(gate.LastRequest) or 0)
    if elapsed < MIN_REQUEST_INTERVAL then
        waitFn(MIN_REQUEST_INTERVAL - elapsed)
    end
end

local function releaseGate()
    gate.LastRequest = os.clock()
    gate.Busy = false
end

local function sendWithRetry(body)
    acquireGate()

    local ok, result = pcall(function()
        local lastError = "Unknown request failure"

        for attempt = 1, MAX_ATTEMPTS do
            local requestOk, response = pcall(function()
                return httpRequest({
                    Url = API_URL,
                    Method = "POST",
                    Headers = {
                        ["Content-Type"] = "application/json",
                        ["Accept"] = "application/json",
                    },
                    Body = body,
                    Timeout = REQUEST_TIMEOUT,
                })
            end)

            if requestOk and type(response) == "table" then
                local status = tonumber(response.StatusCode or response.Status)

                if status and status >= 200 and status < 300 then
                    return response
                end

                local responseBody = type(response.Body) == "string" and response.Body or ""
                lastError = "HTTP " .. tostring(status) .. ": " .. responseBody

                local retryable = status == 429 or (status and status >= 500 and status <= 599)
                if not retryable then
                    error(lastError)
                end

                if attempt < MAX_ATTEMPTS then
                    local retryAfter = tonumber(
                        getHeader(response.Headers, "Retry-After")
                        or getHeader(response.Headers, "X-RateLimit-Reset-After")
                    )

                    local delay = retryAfter or math.min(2 ^ attempt, 30)
                    delay = math.max(1, math.min(delay, 60))

                    warn("[Xynx] API returned HTTP " .. tostring(status)
                        .. "; retry " .. tostring(attempt) .. "/" .. tostring(MAX_ATTEMPTS)
                        .. " in " .. tostring(delay) .. "s")
                    waitFn(delay)
                end
            else
                lastError = tostring(response)
                if attempt < MAX_ATTEMPTS then
                    local delay = math.min(2 ^ attempt, 30)
                    warn("[Xynx] Request failed; retry " .. tostring(attempt)
                        .. "/" .. tostring(MAX_ATTEMPTS) .. " in " .. tostring(delay) .. "s")
                    waitFn(delay)
                end
            end
        end

        error("Xynx: request failed after " .. tostring(MAX_ATTEMPTS)
            .. " attempts. " .. lastError)
    end)

    releaseGate()

    if not ok then
        error(result)
    end

    return result
end

local function xynxDecompile(scriptInstance)
    if typeof(scriptInstance) ~= "Instance" then
        error("Xynx: expected an Instance, got " .. typeof(scriptInstance))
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

    local bytecodeOk, bytecode = pcall(getBytecode, scriptInstance)
    if not bytecodeOk then
        error("Xynx: getscriptbytecode failed: " .. tostring(bytecode))
    end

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

    local jsonBody = HttpService:JSONEncode(payload)
    local response = sendWithRetry(jsonBody)
    local body = response.Body

    if type(body) ~= "string" or body == "" then
        error("Xynx: API response body is missing")
    end

    local decodedOk, decoded = pcall(function()
        return HttpService:JSONDecode(body)
    end)

    if not decodedOk or type(decoded) ~= "table" then
        error("Xynx: API returned invalid JSON")
    end

    if type(decoded.error) == "string" then
        error("Xynx API: " .. decoded.error)
    end

    if type(decoded.data) ~= "string" or decoded.data == "" then
        error("Xynx: API response did not contain decompiled source")
    end

    return decoded.data
end

-- Provider hooks exposed for SaveInstance integrations that support these names.
ENV.decompile = xynxDecompile
ENV.__SaveInstanceDecompiler = {
    Name = "Xynx Decompiler",
    Function = xynxDecompile,
}

print("[Xynx] SaveInstance provider registered.")
print("[Xynx] Requests are serialized with rate-limit retries enabled.")
print("[Xynx] Recommended SaveInstance decompile concurrency: 1.")
