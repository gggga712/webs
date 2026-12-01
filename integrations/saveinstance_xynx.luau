-- Xynx Decompiler provider for compatible SaveInstance builds.
-- Load AFTER SaveInstance and BEFORE calling saveinstance().
-- Only processes Script instances whose bytecode is available to the client.
--
-- Set getgenv().XYNX_API_URL to your native Railway/API deployment URL
-- (for example: "https://your-service.up.railway.app/api/decompile").
-- Raw bytecode is sent as application/octet-stream; no Base64 conversion.

local ENV = (getgenv and getgenv()) or _G
local API_URL = ENV.XYNX_API_URL

local httpRequest = request or http_request
local getBytecode = getscriptbytecode
local HttpService = game:GetService("HttpService")
local waitFn = (task and task.wait) or wait

local gate = ENV.__XynxRequestGate
if type(gate) ~= "table" then
    gate = { Busy = false, LastRequest = 0 }
    ENV.__XynxRequestGate = gate
end

local MIN_REQUEST_INTERVAL = 2.2
local MAX_ATTEMPTS = 4
local REQUEST_TIMEOUT = 120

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

local function sendWithRetry(bytecode)
    if type(API_URL) ~= "string" or API_URL == "" then
        error("Xynx: native API URL is not configured. Set getgenv().XYNX_API_URL to your Railway/Docker native decompiler endpoint; the Vercel Python deployment cannot recover Luau source by itself.")
    end

    acquireGate()

    local ok, result = pcall(function()
        local lastError = "Unknown request failure"

        for attempt = 1, MAX_ATTEMPTS do
            local requestOk, response = pcall(function()
                return httpRequest({
                    Url = API_URL,
                    Method = "POST",
                    Headers = {
                        ["Content-Type"] = "application/octet-stream",
                        ["Accept"] = "application/json",
                        ["X-Xynx-Bytecode-Length"] = tostring(#bytecode),
                    },
                    Body = bytecode,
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
                    delay = math.max(2, math.min(delay, 90))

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

    local response = sendWithRetry(bytecode)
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

    -- Current /api/decompile returns "output"; older compatible hosts
    -- return "data". Accept both response contracts.
    local source = decoded.data or decoded.output
    if type(source) ~= "string" or source == "" then
        error("Xynx: API response did not contain decompiled source (expected data/output)")
    end

    return source
end

ENV.decompile = xynxDecompile
ENV.__SaveInstanceDecompiler = {
    Name = "Xynx Decompiler",
    Function = xynxDecompile,
}

print("[Xynx] SaveInstance provider registered.")
print("[Xynx] Raw bytecode transport enabled (no Base64).")
print("[Xynx] Requests are serialized; recommended decompile concurrency: 1.")
