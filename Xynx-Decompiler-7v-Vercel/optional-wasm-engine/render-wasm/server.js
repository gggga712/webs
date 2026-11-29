import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { initSync, decompile, decompileRich, supportedOptionValues } from "./src/unluac_wasm.js";

const here = dirname(fileURLToPath(import.meta.url));
const MAX_BYTES = 4 * 1024 * 1024;
const MAX_BODY = Math.ceil(MAX_BYTES * 4 / 3) + 64 * 1024;
const DIALECTS = new Set(["auto", "lua5.1", "lua5.2", "lua5.3", "lua5.4", "lua5.5", "luajit", "luau"]);
const wasmBytes = readFileSync(join(here, "src", "unluac_wasm_bg.wasm"));
initSync({ module: wasmBytes });
const catalog = supportedOptionValues();

function send(res, status, value, contentType = "application/json; charset=utf-8") {
  res.writeHead(status, {
    "Content-Type": contentType,
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization",
  });
  res.end(typeof value === "string" ? value : JSON.stringify(value, (_k, v) => typeof v === "bigint" ? v.toString() : v));
}

async function readBody(req) {
  const declared = Number(req.headers["content-length"] || 0);
  if (declared > MAX_BODY) throw Object.assign(new Error("Request body too large"), { status: 413 });
  const chunks = [];
  let total = 0;
  for await (const chunk of req) {
    total += chunk.length;
    if (total > MAX_BODY) throw Object.assign(new Error("Request body too large"), { status: 413 });
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

function decodeBase64(value) {
  if (typeof value !== "string") throw Object.assign(new Error('Expected Base64 string in "script"'), { status: 400 });
  const normalized = value.replace(/\s+/g, "").replace(/-/g, "+").replace(/_/g, "/");
  if (!normalized || !/^[A-Za-z0-9+/]*={0,2}$/.test(normalized)) throw Object.assign(new Error("Invalid Base64"), { status: 400 });
  const bytes = Buffer.from(normalized, "base64");
  if (!bytes.length || bytes.toString("base64").replace(/=+$/, "") !== normalized.replace(/=+$/, "")) {
    throw Object.assign(new Error("Invalid or empty Base64"), { status: 400 });
  }
  if (bytes.length > MAX_BYTES) throw Object.assign(new Error("Bytecode exceeds 4 MB"), { status: 413 });
  return new Uint8Array(bytes);
}

function parseInput(body, contentType) {
  let payload = {};
  let bytes;
  if (contentType.includes("application/json") || (body.length && body[0] === 0x7b)) {
    try { payload = JSON.parse(body.toString("utf8")); }
    catch { throw Object.assign(new Error("Invalid JSON"), { status: 400 }); }
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw Object.assign(new Error("JSON body must be an object"), { status: 400 });
    bytes = decodeBase64(payload.script ?? payload.bytecodeBase64 ?? payload.bytecode);
  } else {
    const plain = body.toString("utf8");
    if (/^[\x09\x0a\x0d\x20-\x7e]*$/.test(plain) && /^[A-Za-z0-9+/_=\-\s]+$/.test(plain.trim())) bytes = decodeBase64(plain);
    else {
      if (!body.length) throw Object.assign(new Error("Empty bytecode"), { status: 400 });
      if (body.length > MAX_BYTES) throw Object.assign(new Error("Bytecode exceeds 4 MB"), { status: 413 });
      bytes = new Uint8Array(body);
    }
  }
  const options = payload.options && typeof payload.options === "object" && !Array.isArray(payload.options) ? payload.options : {};
  if (payload.options !== undefined && (!payload.options || typeof payload.options !== "object" || Array.isArray(payload.options))) {
    throw Object.assign(new Error('"options" must be a JSON object'), { status: 400 });
  }
  const dialect = String(payload.dialect ?? options.dialect ?? "auto").toLowerCase();
  if (!DIALECTS.has(dialect)) throw Object.assign(new Error("Unsupported dialect"), { status: 400 });
  return { bytes, dialect, options };
}

const server = createServer(async (req, res) => {
  if (req.method === "OPTIONS") return send(res, 204, "", "text/plain; charset=utf-8");
  const url = new URL(req.url || "/", "http://localhost");
  if (req.method === "GET" && url.pathname === "/health") {
    return send(res, 200, { ok: true, engine: "unluac-js-wasm", version: "7.0.0", dialects: catalog.dialects, options: catalog });
  }
  if (req.method === "GET" && url.pathname === "/") return send(res, 200, { service: "Xynx WASM Engine", version: "7.0.0", health: "/health" });
  if (req.method !== "POST" || !["/decompile", "/api/cfg"].includes(url.pathname)) return send(res, 404, { ok: false, error: "Not found" });

  const expected = process.env.WASM_TOKEN || "";
  if (expected) {
    const auth = req.headers.authorization || "";
    if (auth !== `Bearer ${expected}`) return send(res, 401, { ok: false, error: "Unauthorized" });
  }

  try {
    const body = await readBody(req);
    const input = parseInput(body, String(req.headers["content-type"] || ""));
    if (url.pathname === "/api/cfg") {
      const result = decompileRich(input.bytes, { ...input.options, dialect: input.dialect });
      return send(res, 200, { ok: true, source: result.source || "", kind: result.kind || "", protos: result.protos || [], cfgs: result.cfgs || [] });
    }
    const source = decompile(input.bytes, { ...input.options, dialect: input.dialect });
    return send(res, 200, String(source), "text/plain; charset=utf-8");
  } catch (error) {
    const status = Number(error.status) || 422;
    return send(res, status, { ok: false, error: error.message || "WASM engine failed" });
  }
});

const port = Number(process.env.PORT || 10000);
server.listen(port, "0.0.0.0", () => process.stdout.write(`Xynx WASM Engine listening on 0.0.0.0:${port}\n`));
