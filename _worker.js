// Xynx Decompiler 7v — Cloudflare Pages API router.
// Pages variables/secrets:
//   UPSTREAM          Full URL of the WASM engine's /decompile endpoint.
//   UPSTREAM_TOKEN    Optional shared Bearer token for the WASM engine.
//   RATE_LIMIT_PER_MIN Requests per IP/minute (default 30; 0 disables).
//   ALLOWED_ORIGIN    CORS origin (default "*").

const DEFAULT_UPSTREAM = "https://kynx-upstream.kynxyy.workers.dev/decompile";
const MAX_BYTES = 4 * 1024 * 1024;
const MAX_BODY = Math.ceil((MAX_BYTES * 4) / 3) + 8192;
const DEFAULT_RATE_LIMIT = 30;
const RATE_WINDOW_MS = 60_000;
const DIALECTS = new Set(["auto", "lua5.1", "lua5.2", "lua5.3", "lua5.4", "lua5.5", "luajit", "luau"]);
const BASE64_RE = /^[A-Za-z0-9+/_-]+={0,2}$/;

function baseHeaders(env, contentType) {
  return {
    "Content-Type": contentType,
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Access-Control-Allow-Origin": (env && env.ALLOWED_ORIGIN) || "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization, Accept",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
  };
}

function text(body, status = 200, env, extra = {}) {
  return new Response(body, { status, headers: { ...baseHeaders(env, "text/plain; charset=utf-8"), ...extra } });
}

function json(obj, status = 200, env, extra = {}) {
  return new Response(JSON.stringify(obj), { status, headers: { ...baseHeaders(env, "application/json; charset=utf-8"), ...extra } });
}

const hits = new Map();
function rateLimited(ip, limit) {
  if (!limit || limit <= 0) return 0;
  const now = Date.now();
  if (hits.size > 5000) {
    for (const [key, entry] of hits) if (entry.resetAt <= now) hits.delete(key);
    if (hits.size > 5000) hits.clear();
  }
  let entry = hits.get(ip);
  if (!entry || entry.resetAt <= now) {
    entry = { count: 0, resetAt: now + RATE_WINDOW_MS };
    hits.set(ip, entry);
  }
  entry.count++;
  return entry.count > limit ? Math.max(1, Math.ceil((entry.resetAt - now) / 1000)) : 0;
}

async function readBodyCapped(request, limit) {
  const declared = Number(request.headers.get("content-length") || 0);
  if (declared > limit) return null;
  if (!request.body) return new Uint8Array(0);
  const reader = request.body.getReader();
  const chunks = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > limit) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const out = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) { out.set(chunk, offset); offset += chunk.byteLength; }
  return out;
}

function bytesToBase64(bytes) {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

function normalizeBase64(input) {
  const value = String(input || "").replace(/\s+/g, "").replace(/-/g, "+").replace(/_/g, "/");
  if (!value || !BASE64_RE.test(value)) return null;
  try { atob(value); } catch { return null; }
  return value;
}

function validOptions(value) {
  return value === undefined || (value !== null && typeof value === "object" && !Array.isArray(value));
}

// Returns normalized bytecode + engine settings, or { error, status }.
async function readScript(request, route, url) {
  const raw = !!route.raw;
  const bodyBytes = await readBodyCapped(request, raw ? MAX_BYTES : MAX_BODY);
  if (bodyBytes === null) return { error: "File too large (max 4 MB)", status: 413 };
  if (bodyBytes.length === 0) return { error: "Empty body", status: 400 };

  let body = null;
  let source;
  let options = {};
  let optionsPresent = false;
  let dialect = url.searchParams.get("dialect") || route.dialect || "auto";

  if (raw) {
    source = bytesToBase64(bodyBytes);
  } else {
    const bodyText = new TextDecoder().decode(bodyBytes).trim();
    if (!bodyText) return { error: "Empty body", status: 400 };
    source = bodyText;
    if (bodyText.startsWith("{")) {
      try { body = JSON.parse(bodyText); }
      catch { return { error: "Invalid JSON", status: 400 }; }
      if (!body || typeof body !== "object" || Array.isArray(body)) return { error: "JSON body must be an object", status: 400 };
      source = body.script ?? body.bytecodeBase64 ?? body.bytecode;
      optionsPresent = Object.prototype.hasOwnProperty.call(body, "options");
      if (!validOptions(body.options)) return { error: '"options" must be a JSON object', status: 400 };
      options = body.options || {};
      // The dialect in the JSON body takes precedence over query parameters.
      dialect = body.dialect ?? options.dialect ?? dialect;
    }
  }

  if (typeof source !== "string") return { error: 'Expected Base64 body or JSON {"script":"<base64>"}', status: 400 };
  const script = normalizeBase64(source);
  if (!script) return { error: "Bytecode is not valid Base64", status: 400 };
  if (Math.floor(script.replace(/=+$/, "").length * 3 / 4) > MAX_BYTES) return { error: "File too large (max 4 MB)", status: 413 };
  if (!DIALECTS.has(String(dialect).toLowerCase())) return { error: `Unsupported dialect. Choose: ${Array.from(DIALECTS).join(", ")}`, status: 400 };

  // The Luau-only alias cannot be used to force a different bytecode dialect.
  if (route.dialect === "luau" && String(dialect).toLowerCase() !== "luau") {
    return { error: 'The /luau/decompile route only accepts dialect "luau".', status: 400 };
  }

  const engineOptions = { ...options, dialect: String(dialect).toLowerCase() };
  if (!optionsPresent && !Object.prototype.hasOwnProperty.call(engineOptions, "naming")) {
    const renaming = (url.searchParams.get("renaming") || "").toUpperCase();
    if (renaming === "INFER") engineOptions.naming = { mode: "heuristic" };
    if (renaming === "RAW") engineOptions.naming = { mode: "debug-like" };
  }
  delete engineOptions.dialect;
  return { script, dialect: String(dialect).toLowerCase(), options: engineOptions, optionsPresent };
}

function upstreamUrl(env, path = "/decompile") {
  const configured = env.UPSTREAM || DEFAULT_UPSTREAM;
  const target = new URL(configured);
  target.pathname = path;
  target.search = "";
  return target;
}

async function callEngine(request, env, parsed, path = "/decompile") {
  const target = upstreamUrl(env, path);
  if (target.host === new URL(request.url).host) return { error: "UPSTREAM points at this site; configure a separate engine URL.", status: 500 };
  const headers = { "Content-Type": "application/json" };
  if (env.UPSTREAM_TOKEN) headers.Authorization = `Bearer ${env.UPSTREAM_TOKEN}`;
  const response = await fetch(target.href, {
    method: "POST",
    headers,
    body: JSON.stringify({ script: parsed.script, dialect: parsed.dialect, options: parsed.options }),
  });
  const output = await response.text();
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) return { error: "Upstream rejected the proxy credentials; check UPSTREAM_TOKEN.", status: 502 };
    return { error: output.slice(0, 500) || `Upstream error (HTTP ${response.status})`, status: response.status };
  }
  return { output, response };
}

async function handleDecompile(request, env, route, url) {
  if (request.method !== "POST") return json({ ok: false, error: "Use POST" }, 405, env, { Allow: "POST, OPTIONS" });
  if (url.searchParams.get("mode") === "disasm") return json({ ok: false, error: "Disassembly is not supported in this engine build." }, 501, env);
  const configured = env.RATE_LIMIT_PER_MIN;
  const limit = configured === undefined || configured === "" ? DEFAULT_RATE_LIMIT : Number(configured);
  const retry = rateLimited(request.headers.get("CF-Connecting-IP") || "unknown", Number.isFinite(limit) ? limit : DEFAULT_RATE_LIMIT);
  if (retry) return json({ ok: false, error: "Rate limit exceeded, slow down" }, 429, env, { "Retry-After": String(retry) });

  const parsed = await readScript(request, route, url);
  if (parsed.error) return json({ ok: false, error: parsed.error }, parsed.status, env);
  try {
    const result = await callEngine(request, env, parsed);
    if (result.error) return json({ ok: false, error: result.error }, result.status, env);
    if (route.output === "api") return json({ ok: true, output: result.output }, 200, env);
    if (route.output === "dual" && parsed.optionsPresent) {
      return json({ data: result.output }, 200, env);
    }
    return text(result.output, 200, env);
  } catch {
    return json({ ok: false, error: "Upstream unreachable" }, 502, env);
  }
}

async function handleCfg(request, env, url) {
  if (request.method !== "POST") return json({ ok: false, error: "Use POST" }, 405, env, { Allow: "POST, OPTIONS" });
  const raw = await readBodyCapped(request, MAX_BODY);
  if (raw === null) return json({ ok: false, error: "Request body too large" }, 413, env);
  let body;
  try { body = JSON.parse(new TextDecoder().decode(raw)); }
  catch { return json({ ok: false, error: "Expected JSON body" }, 400, env); }
  if (!body || typeof body !== "object" || Array.isArray(body)) return json({ ok: false, error: "JSON body must be an object" }, 400, env);
  const source = body.bytecodeBase64 ?? body.bytecode ?? body.script;
  const script = normalizeBase64(source);
  if (!script) return json({ ok: false, error: 'Expected Base64 in "bytecodeBase64" (or "bytecode" / "script")' }, 400, env);
  if (Math.floor(script.replace(/=+$/, "").length * 3 / 4) > MAX_BYTES) return json({ ok: false, error: "Bytecode exceeds the 4 MB limit" }, 413, env);
  const configured = env.RATE_LIMIT_PER_MIN;
  const limit = configured === undefined || configured === "" ? DEFAULT_RATE_LIMIT : Number(configured);
  const retry = rateLimited(request.headers.get("CF-Connecting-IP") || "unknown", Number.isFinite(limit) ? limit : DEFAULT_RATE_LIMIT);
  if (retry) return json({ ok: false, error: "Rate limit exceeded, slow down" }, 429, env, { "Retry-After": String(retry) });
  const dialect = body.dialect || body.options?.dialect || url.searchParams.get("dialect") || "auto";
  if (!DIALECTS.has(String(dialect).toLowerCase())) return json({ ok: false, error: "Unsupported dialect" }, 400, env);
  const options = validOptions(body.options) ? (body.options || {}) : null;
  if (options === null) return json({ ok: false, error: '"options" must be a JSON object' }, 400, env);
  try {
    const result = await callEngine(request, env, { script, dialect: String(dialect).toLowerCase(), options }, "/api/cfg");
    if (result.error) return json({ ok: false, error: result.error }, result.status, env);
    return new Response(result.output, { status: 200, headers: baseHeaders(env, "application/json; charset=utf-8") });
  } catch {
    return json({ ok: false, error: "Upstream unreachable" }, 502, env);
  }
}

async function health(request, env) {
  let engine;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5000);
  try {
    const target = upstreamUrl(env, "/health");
    if (target.host === new URL(request.url).host) throw new Error("UPSTREAM points at this site");
    const headers = {};
    if (env.UPSTREAM_TOKEN) headers.Authorization = `Bearer ${env.UPSTREAM_TOKEN}`;
    const response = await fetch(target.href, { method: "GET", headers, signal: controller.signal });
    if (!response.ok) throw new Error(`Engine health returned ${response.status}`);
    engine = await response.json();
    if (!engine || engine.ok !== true) throw new Error("Engine health check failed");
  } catch (err) {
    return json({ ok: false, service: "Xynx Decompiler", site: "up", engine: { ok: false, error: err && err.name === "AbortError" ? "timeout" : "unreachable" } }, 502, env);
  } finally {
    clearTimeout(timer);
  }
  return json({ ok: true, service: "Xynx Decompiler", version: "7.0.0", site: "up", engine }, 200, env);
}

const ROUTES = {
  "/decompile": { output: "dual" },
  "/v1/decompile": { output: "text" },
  "/v4/decompile": { output: "text" },
  "/bytefall/decompile": { output: "text" },
  "/luau/decompile": { output: "text", dialect: "luau" },
  "/lua/decompile": { output: "text" },
  "/konstant/decompile": { output: "text", raw: true },
  "/api/decompile": { output: "api" },
};

const LANGUAGES = {
  service: "Xynx Decompiler",
  version: "7.0.0",
  maxBytes: MAX_BYTES,
  languages: [
    { id: "luau", name: "Luau / Roblox", dialect: "luau", route: "/luau/decompile" },
    { id: "lua51", name: "Lua 5.1", dialect: "lua5.1", route: "/lua/decompile" },
    { id: "lua52", name: "Lua 5.2", dialect: "lua5.2", route: "/lua/decompile" },
    { id: "lua53", name: "Lua 5.3", dialect: "lua5.3", route: "/lua/decompile" },
    { id: "lua54", name: "Lua 5.4", dialect: "lua5.4", route: "/lua/decompile" },
    { id: "lua55", name: "Lua 5.5", dialect: "lua5.5", route: "/lua/decompile" },
    { id: "luajit", name: "LuaJIT", dialect: "luajit", route: "/lua/decompile" },
    { id: "auto", name: "Auto detect", dialect: "auto", route: "/decompile" },
  ],
  endpoints: [
    { method: "GET", route: "/", request: "none", response: "Service info JSON (when Accept is not text/html); website for browsers" },
    { method: "GET", route: "/health", request: "none", response: "JSON site and live engine status; 502 when engine is unreachable" },
    { method: "GET", route: "/languages", request: "none", response: "JSON language and endpoint catalog" },
    { method: "POST", route: "/decompile", request: 'JSON {script, dialect?, options?} or Base64 body', response: "Plain text; JSON {data} when options are supplied" },
    { method: "POST", route: "/api/decompile", request: 'JSON {bytecodeBase64} (also accepts script)', response: "JSON {ok, output}" },
    { method: "POST", route: "/v1/decompile, /v4/decompile, /bytefall/decompile", request: "Same as /decompile", response: "Plain text" },
    { method: "POST", route: "/luau/decompile", request: "Base64 text or JSON; Luau only", response: "Plain text" },
    { method: "POST", route: "/lua/decompile", request: "Base64 text or JSON with optional dialect", response: "Plain text" },
    { method: "POST", route: "/konstant/decompile", request: "Raw bytecode bytes", response: "Plain text" },
    { method: "POST", route: "/api/disassemble", request: "JSON", response: "501 — not supported in this engine build" },
    { method: "POST", route: "/api/cfg", request: 'JSON {bytecodeBase64} or {bytecode}', response: "CFG JSON with prototype metadata" },
    { method: "POST", route: "/api/clean", request: 'JSON {source}', response: "501 — cleaner is not bundled" },
    { method: "POST", route: "/api/compile", request: 'JSON {source}', response: "501 — compiler is not bundled" },
  ],
};

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";

    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: baseHeaders(env, "text/plain; charset=utf-8") });

    if (path === "/") {
      if (request.method !== "GET") return json({ ok: false, error: "Use GET" }, 405, env, { Allow: "GET, OPTIONS" });
      const accept = request.headers.get("Accept") || "";
      if (!accept.includes("text/html")) return json({ service: "Xynx Decompiler", version: "7.0.0", status: "online", endpoints: "/languages" }, 200, env);
    }
    if (path === "/health") {
      if (request.method !== "GET") return json({ ok: false, error: "Use GET" }, 405, env, { Allow: "GET, OPTIONS" });
      return health(request, env);
    }
    if (path === "/languages") {
      if (request.method !== "GET") return json({ ok: false, error: "Use GET" }, 405, env, { Allow: "GET, OPTIONS" });
      return json(LANGUAGES, 200, env);
    }
    if (ROUTES[path]) return handleDecompile(request, env, ROUTES[path], url);
    if (path === "/api/cfg") return handleCfg(request, env, url);
    if (path === "/api/disassemble" || path === "/api/clean" || path === "/api/compile") {
      if (request.method !== "POST") return json({ ok: false, error: "Use POST" }, 405, env, { Allow: "POST, OPTIONS" });
      const feature = path.split("/").pop();
      return json({ ok: false, error: `${feature} is not implemented in this build.` }, 501, env);
    }
    if (path.startsWith("/api/")) return json({ ok: false, error: "API endpoint not found" }, 404, env);
    return env.ASSETS.fetch(request);
  },
};
