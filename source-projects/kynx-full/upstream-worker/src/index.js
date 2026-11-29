// Xynx Decompiler 7v — WASM bytecode engine.
// POST /decompile: JSON {script, dialect?, options?} -> plain-text source.
// POST /api/cfg: JSON {script|bytecode|bytecodeBase64, dialect?, options?} -> CFG JSON.
// GET /health: engine readiness and supported dialect/option catalog.
import { initSync, decompile, decompileRich, supportedOptionValues } from "./unluac_wasm.js";
import wasmModule from "./unluac_wasm_bg.wasm";

const MAX_BYTES = 4 * 1024 * 1024;
const MAX_BODY = Math.ceil((MAX_BYTES * 4) / 3) + 8192;
const DIALECTS = new Set(["auto", "lua5.1", "lua5.2", "lua5.3", "lua5.4", "lua5.5", "luajit", "luau"]);
const text = (body, status = 200, extra = {}) => new Response(body, { status, headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", ...extra } });
const json = (value, status = 200, extra = {}) => new Response(JSON.stringify(value, (_key, item) => typeof item === "bigint" ? item.toString() : item), { status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", ...extra } });

function ensureInit() { initSync({ module: wasmModule }); }

async function authorized(request, env) {
  const expected = env && env.UPSTREAM_TOKEN;
  if (!expected) return true;
  const header = request.headers.get("Authorization") || "";
  const provided = header.startsWith("Bearer ") ? header.slice(7) : "";
  const enc = new TextEncoder();
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(provided)),
    crypto.subtle.digest("SHA-256", enc.encode(expected)),
  ]);
  let diff = 0;
  const aa = new Uint8Array(a), bb = new Uint8Array(b);
  for (let i = 0; i < aa.length; i++) diff |= aa[i] ^ bb[i];
  return diff === 0;
}

async function readBodyCapped(request, limit) {
  const declared = Number(request.headers.get("content-length") || 0);
  if (declared > limit) return null;
  if (!request.body) return new Uint8Array(0);
  const reader = request.body.getReader();
  const chunks = []; let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > limit) { await reader.cancel(); return null; }
    chunks.push(value);
  }
  const out = new Uint8Array(total); let offset = 0;
  for (const chunk of chunks) { out.set(chunk, offset); offset += chunk.byteLength; }
  return out;
}

function parseRequest(bodyText) {
  let body;
  try { body = JSON.parse(bodyText); } catch { return { error: "Invalid JSON", status: 400 }; }
  if (!body || typeof body !== "object" || Array.isArray(body)) return { error: "JSON body must be an object", status: 400 };
  const script = body.script ?? body.bytecodeBase64 ?? body.bytecode;
  if (typeof script !== "string" || !script.trim()) return { error: 'Expected {"script":"<base64>"}', status: 400 };
  const clean = script.replace(/\s+/g, "").replace(/-/g, "+").replace(/_/g, "/");
  let bytes;
  try {
    const binary = atob(clean);
    bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  } catch { return { error: "script is not valid base64", status: 400 }; }
  if (!bytes.length) return { error: "script is empty", status: 400 };
  if (bytes.length > MAX_BYTES) return { error: "Bytecode too large (max 4 MB)", status: 413 };
  const dialect = String(body.dialect || body.options?.dialect || "auto").toLowerCase();
  if (!DIALECTS.has(dialect)) return { error: "Unsupported dialect", status: 400 };
  if (body.options !== undefined && (!body.options || typeof body.options !== "object" || Array.isArray(body.options))) return { error: '"options" must be a JSON object', status: 400 };
  const options = { ...(body.options || {}), dialect };
  return { bytes, options, dialect };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type, Authorization" } });

    if (url.pathname === "/" && request.method === "GET") return json({ service: "Xynx Decompiler engine", version: "7.0.0", status: "online", health: "/health" });

    if (url.pathname === "/health" && request.method === "GET") {
      try {
        ensureInit();
        const options = supportedOptionValues();
        return json({ ok: true, engine: "unluac-js-wasm", version: "7.0.0", dialects: options.dialects, options });
      } catch (err) {
        return json({ ok: false, engine: "unluac-js-wasm", error: err && err.message ? err.message : String(err) }, 502);
      }
    }

    if (url.pathname !== "/decompile" && url.pathname !== "/api/cfg") return text("Not found", 404);
    if (request.method !== "POST") return text("Use POST", 405, { Allow: "POST, OPTIONS" });
    if (!(await authorized(request, env))) return text("Unauthorized", 401, { "WWW-Authenticate": "Bearer" });

    const raw = await readBodyCapped(request, MAX_BODY);
    if (raw === null) return text(`Request too large (max ${MAX_BYTES / 1024 / 1024} MB of bytecode)`, 413);
    const parsed = parseRequest(new TextDecoder().decode(raw));
    if (parsed.error) return url.pathname === "/api/cfg" ? json({ ok: false, error: parsed.error }, parsed.status) : text(parsed.error, parsed.status);

    try { ensureInit(); }
    catch (err) {
      const message = err && err.message ? err.message : String(err);
      return url.pathname === "/api/cfg" ? json({ ok: false, error: `Engine failed to initialize: ${message}` }, 500) : text(`Engine failed to initialize: ${message}`, 500);
    }

    try {
      if (url.pathname === "/api/cfg") {
        const result = decompileRich(parsed.bytes, parsed.options);
        return json({ ok: true, source: result.source || "", protos: result.protos || [], cfgs: result.cfgs || [] });
      }
      const source = decompile(parsed.bytes, parsed.options);
      return text(typeof source === "string" ? source : String(source), 200);
    } catch (err) {
      const message = err && err.message ? err.message : String(err);
      return url.pathname === "/api/cfg" ? json({ ok: false, error: message }, 422) : text(`Decompilation failed: ${message}`, 422);
    }
  },
};
