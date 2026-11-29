"""Xynx Decompiler 7v — Vercel-ready Roblox Luau API and web UI."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.middleware.base import BaseHTTPMiddleware

from parser import build_cfg, build_ssa, type_metadata_report, decompile as python_decompile, disassemble, parse_bytecode
from cleaner import offline_clean

VERSION = "7.0.0"
# Vercel has a hard request-body ceiling around 4.5 MB. The standalone ASGI
# deployment can accept 8 MB JSON bodies and up to 6 MiB decoded bytecode.
ON_VERCEL = bool(os.getenv("VERCEL"))
MAX_BYTES = int(os.getenv("MAX_BYTECODE_BYTES", str((3 if ON_VERCEL else 6) * 1024 * 1024)))
MAX_REQUEST_BYTES = int(os.getenv("MAX_REQUEST_BYTES", str(4_300_000 if ON_VERCEL else 8 * 1024 * 1024)))
API_QUEUE_PER_IP = int(os.getenv("API_QUEUE_PER_IP", "5"))
API_DECOMPILE_CONCURRENCY = max(1, int(os.getenv("API_DECOMPILE_CONCURRENCY", "1")))
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))
DIALECTS = {"auto", "lua5.1", "lua5.2", "lua5.3", "lua5.4", "lua5.5", "luajit", "luau"}
B64_RE = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")
BASE_DIR = Path(__file__).resolve().parent
INDEX_FILE = BASE_DIR / "frontend" / "index.html"

app = FastAPI(
    title="Xynx Decompiler 7v",
    description="Roblox Luau bytecode analysis, disassembly, CFG and cleaner. Optional Lua-family engines can be configured separately.",
    version=VERSION,
)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[x.strip() for x in os.getenv("ALLOWED_ORIGINS", "*").split(",") if x.strip()],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Accept", "X-API-Key"],
    max_age=600,
)

# Small in-process rate limiter. For multi-instance production deployments, put
# a shared limiter (e.g. Redis/edge gateway) in front of this service.
_rate_hits: dict[str, tuple[int, float]] = {}


# In-process HTTP queue. Use one Railway replica or replace this with Redis
# for multi-replica deployments. Vercel instances do not share this state.
_api_queue_lock = asyncio.Lock()
_api_queue_counts: dict[str, int] = {}
_api_decompile_semaphore = asyncio.Semaphore(API_DECOMPILE_CONCURRENCY)
_redis_queue_client: Redis | None = None
_REDIS_ACQUIRE = "local current = tonumber(redis.call('GET', KEYS[1]) or '0')\nlocal limit = tonumber(ARGV[1])\nif current >= limit then return -1 end\ncurrent = redis.call('INCR', KEYS[1])\nredis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))\nreturn current - 1"
_REDIS_RELEASE = "local current = redis.call('DECR', KEYS[1])\nif current <= 0 then redis.call('DEL', KEYS[1]) end\nreturn current"

def _redis_queue() -> Redis | None:
    global _redis_queue_client
    url = os.getenv('REDIS_URL', '').strip()
    if not url:
        return None
    if _redis_queue_client is None:
        _redis_queue_client = Redis.from_url(url, decode_responses=True)
    return _redis_queue_client


def _request_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


async def _api_decompile_queued(
    request: Request, data: bytes, dialect: str, options: dict[str, Any], filename: str | None
) -> JSONResponse:
    ip = _request_ip(request)
    redis_client = _redis_queue()
    redis_key = "xynx:api:inflight:" + hashlib.sha256(ip.encode("utf-8")).hexdigest()
    if redis_client is not None:
        try:
            depth = int(await redis_client.eval(_REDIS_ACQUIRE, 1, redis_key, API_QUEUE_PER_IP, 3600))
        except RedisError:
            raise HTTPException(status_code=503, detail="Shared queue is temporarily unavailable")
        if depth < 0:
            raise HTTPException(status_code=429, detail="Too many queued requests for your IP")
    else:
        async with _api_queue_lock:
            depth = _api_queue_counts.get(ip, 0)
            if depth >= API_QUEUE_PER_IP:
                raise HTTPException(status_code=429, detail="Too many queued requests for your IP")
            _api_queue_counts[ip] = depth + 1
    try:
        async with _api_decompile_semaphore:
            if dialect == "luau":
                try:
                    source = await asyncio.to_thread(python_decompile, data, filename=filename, options=options)
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail=f"Invalid bytecode: {exc}")
                except Exception as exc:
                    raise HTTPException(status_code=500, detail=f"Decompilation process failed: {type(exc).__name__}")
            else:
                response = await _call_wasm(data, dialect, options)
                if response.status_code >= 400:
                    try:
                        detail = response.json().get("error", response.text)
                    except Exception:
                        detail = response.text
                    raise HTTPException(status_code=response.status_code, detail=detail)
                source = response.text
            return JSONResponse({"data": source, "queuePosition": depth})
    finally:
        if redis_client is not None:
            try:
                await redis_client.eval(_REDIS_RELEASE, 1, redis_key)
            except RedisError:
                pass  # Admission-key TTL is the cleanup fallback.
        else:
            async with _api_queue_lock:
                remaining = _api_queue_counts.get(ip, 1) - 1
                if remaining <= 0:
                    _api_queue_counts.pop(ip, None)
                else:
                    _api_queue_counts[ip] = remaining


@app.exception_handler(HTTPException)
async def api_http_exception_handler(request: Request, exc: HTTPException):
    # Keep the selected /api/decompile contract stable for clients:
    # success -> {data, queuePosition}; failure -> {error}.
    if request.url.path == "/api/decompile":
        detail = exc.detail
        message = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
        return JSONResponse({"error": message}, status_code=exc.status_code, headers=exc.headers)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)


@app.middleware("http")
async def security_and_rate_limit(request: Request, call_next):
    start = time.perf_counter()
    response = None
    if request.method == "POST" and RATE_LIMIT_PER_MIN > 0:
        forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        client_ip = forwarded or (request.client.host if request.client else "unknown")
        now = time.monotonic()
        count, reset = _rate_hits.get(client_ip, (0, now + 60))
        if reset <= now:
            count, reset = 0, now + 60
        count += 1
        _rate_hits[client_ip] = (count, reset)
        if len(_rate_hits) > 5000:
            _rate_hits.clear()
            _rate_hits[client_ip] = (count, reset)
        if count > RATE_LIMIT_PER_MIN:
            retry = max(1, int(reset - now))
            payload = {"error": "Rate limit exceeded; retry shortly."} if request.url.path == "/api/decompile" else {"ok": False, "error": "Rate limit exceeded; retry shortly."}
            response = JSONResponse(payload, status_code=429, headers={"Retry-After": str(retry)})
    if response is None:
        response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers["X-Process-Time"] = f"{time.perf_counter() - start:.4f}s"
    response.headers["X-Xynx-Version"] = VERSION
    return response


class DecompileOptions(BaseModel):
    model_config = ConfigDict(extra="allow")
    offlineClean: bool = True
    showFunctionInfo: bool = True
    upvalueComments: bool = True
    transformCompoundAssignments: bool = True
    virtualizeContinues: bool = True
    collapseGuardClauses: bool = True
    typeAnnotations: bool = True
    stringInterpolation: bool = True
    emitUtf: bool = True
    useConst: bool = False
    forNumericSugaring: bool = False
    genericForSugaring: bool = False
    expandWhileCondition: bool = False
    inlineEmptyFunctions: bool = True
    inlineThroughBlock: bool = False
    naming: dict[str, Any] | None = None
    generate: dict[str, Any] | None = None


class CleanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=5_000_000)
    mode: str = Field(default="offline", pattern="^(offline|rename|rewrite)$")
    provider: str | None = None
    model: str | None = None
    comments: str | None = Field(default=None, pattern="^(none|light|detailed)$")
    no_cache: bool = False


class CompileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=1_000_000)
    filename: str = Field(default="script.luau", max_length=128)


class BytecodeInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    script: str | None = None
    bytecodeBase64: str | None = None
    bytecode: str | None = None
    dialect: str | None = None
    filename: str | None = None
    options: dict[str, Any] | None = None


def _json_error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status)


def _decode_b64(value: str) -> bytes:
    compact = re.sub(r"\s+", "", value).replace("-", "+").replace("_", "/")
    if not compact or not B64_RE.fullmatch(compact):
        raise HTTPException(status_code=400, detail="Expected valid Base64 bytecode")
    compact += "=" * ((4 - len(compact) % 4) % 4)
    try:
        data = base64.b64decode(compact, validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Base64 bytecode")
    if not data:
        raise HTTPException(status_code=400, detail="Empty bytecode")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail=f"Bytecode exceeds {MAX_BYTES} bytes")
    return data


async def _read_limited(request: Request, limit: int | None = None) -> bytes:
    if limit is None:
        limit = MAX_REQUEST_BYTES
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > limit:
                raise HTTPException(status_code=413, detail="Request body too large")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise HTTPException(status_code=413, detail="Request body too large")
    return bytes(body)


async def _extract_input(request: Request, forced_dialect: str | None = None) -> tuple[bytes, str, dict[str, Any], str | None, bool, bool]:
    raw = await _read_limited(request)
    if not raw:
        raise HTTPException(status_code=400, detail="Empty body")
    ctype = (request.headers.get("content-type") or "").lower()
    payload: dict[str, Any] = {}
    is_json = False
    if "application/json" in ctype or raw.lstrip().startswith(b"{"):
        is_json = True
        try:
            value = json.loads(raw.decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON body")
        if not isinstance(value, dict):
            raise HTTPException(status_code=400, detail="JSON body must be an object")
        payload = value
        encoded = payload.get("script") or payload.get("bytecodeBase64") or payload.get("bytecode")
        if not isinstance(encoded, str):
            raise HTTPException(status_code=400, detail='Expected JSON {"script":"<base64>"}')
        data = _decode_b64(encoded)
    else:
        # Plain-text bodies are Base64; binary bodies are passed through.
        try:
            candidate = raw.decode("ascii")
        except UnicodeDecodeError:
            candidate = ""
        compact = re.sub(r"\s+", "", candidate)
        if compact and B64_RE.fullmatch(compact):
            data = _decode_b64(compact)
        else:
            if len(raw) > MAX_BYTES:
                raise HTTPException(status_code=413, detail=f"Bytecode exceeds {MAX_BYTES} bytes")
            data = raw
    options_present = "options" in payload
    options_value = payload.get("options")
    if options_value is not None and not isinstance(options_value, dict):
        raise HTTPException(status_code=400, detail='"options" must be a JSON object')
    options = options_value if isinstance(options_value, dict) else {}
    dialect = str(forced_dialect or payload.get("dialect") or options.get("dialect") or request.query_params.get("dialect") or "auto").lower()
    if dialect not in DIALECTS:
        raise HTTPException(status_code=400, detail=f"Unsupported dialect. Choose: {', '.join(sorted(DIALECTS))}")
    if forced_dialect == "luau" and payload.get("dialect") not in (None, "luau"):
        raise HTTPException(status_code=400, detail="/luau/decompile only accepts the luau dialect")
    filename = payload.get("filename")
    if filename is not None and not isinstance(filename, str):
        raise HTTPException(status_code=400, detail='"filename" must be a string')
    return data, dialect, options, filename, is_json, options_present


def _normalize_xynx_options(value: Any) -> dict[str, Any]:
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail='"options" must be a JSON object')
    defaults = {
        "renamingType": "INFER",
        "upvalueComment": True,
        "upvalueCommentInline": False,
        "lineDefinedComment": True,
        "resolveUnicode": True,
        "parameterTypeAnnotations": True,
    }
    result = {**defaults, **value}
    if result["renamingType"] not in ("RAW", "INFER"):
        raise HTTPException(status_code=400, detail='"renamingType" must be "RAW" or "INFER"')
    for key in ("upvalueComment", "upvalueCommentInline", "lineDefinedComment", "resolveUnicode", "parameterTypeAnnotations"):
        if not isinstance(result[key], bool):
            raise HTTPException(status_code=400, detail=f'"{key}" must be a boolean')
    return result


def _wasm_base_url() -> str | None:
    explicit = os.getenv("WASM_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    host, port = os.getenv("WASM_HOST", "").strip(), os.getenv("WASM_PORT", "10000").strip()
    return f"http://{host}:{port}" if host else None


def _better_base_url() -> str | None:
    explicit = os.getenv("BETTERDECOMPILER_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    host, port = os.getenv("BETTERDECOMPILER_HOST", "").strip(), os.getenv("BETTERDECOMPILER_PORT", "10000").strip()
    return f"http://{host}:{port}" if host else None


async def _call_wasm(data: bytes, dialect: str, options: dict[str, Any], path: str = "/decompile") -> httpx.Response:
    base = _wasm_base_url()
    if not base:
        raise HTTPException(status_code=503, detail="WASM engine is not configured")
    payload = {
        "script": base64.b64encode(data).decode("ascii"),
        "dialect": dialect,
        "options": options,
    }
    headers = {"Content-Type": "application/json"}
    token = os.getenv("WASM_TOKEN", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=5.0)) as client:
            return await client.post(f"{base}{path}", json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"WASM engine unreachable: {type(exc).__name__}")


async def _call_better_clean(req: CleanRequest) -> dict[str, Any]:
    base = _better_base_url()
    if not base:
        raise HTTPException(status_code=503, detail="BetterDecompiler service is not configured")
    payload: dict[str, Any] = {
        "source": req.source,
        "mode": req.mode,
        "no_cache": req.no_cache,
    }
    for key in ("provider", "model", "comments"):
        value = getattr(req, key)
        if value:
            payload[key] = value
    headers = {"Content-Type": "application/json"}
    token = os.getenv("BETTERDECOMPILER_TOKEN", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=5.0)) as client:
            response = await client.post(f"{base}/v1/clean", json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"BetterDecompiler unreachable: {type(exc).__name__}")
    if response.status_code >= 400:
        detail = response.text[:500]
        raise HTTPException(status_code=response.status_code, detail=detail or "BetterDecompiler failed")
    try:
        return response.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="BetterDecompiler returned invalid JSON")


async def _render_engine_status() -> dict[str, Any]:
    result: dict[str, Any] = {"python_luau_parser": True, "wasm": {"ok": False}, "betterdecompiler": {"ok": False}}
    wasm = _wasm_base_url()
    better = _better_base_url()
    async with httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=1.5)) as client:
        if wasm:
            try:
                r = await client.get(f"{wasm}/health")
                result["wasm"] = r.json() if r.status_code == 200 else {"ok": False, "status": r.status_code}
            except Exception:
                result["wasm"] = {"ok": False, "error": "unreachable"}
        if better:
            try:
                r = await client.get(f"{better}/v1/health")
                result["betterdecompiler"] = r.json() if r.status_code == 200 else {"ok": False, "status": r.status_code}
            except Exception:
                result["betterdecompiler"] = {"ok": False, "error": "unreachable"}
    return result


@app.get("/", response_model=None)
async def root(request: Request):
    accept = (request.headers.get("accept") or "").lower()
    if "text/html" in accept and INDEX_FILE.exists():
        return FileResponse(INDEX_FILE, media_type="text/html", headers={"Content-Security-Policy": "default-src 'self' https://cdn.jsdelivr.net; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none"})
    return {"service": "Xynx Decompiler 7v", "version": VERSION, "ui": "/", "health": "/health", "languages": "/languages", "docs": "/docs"}


@app.get("/health")
async def health():
    engines = await _render_engine_status()
    wasm_ok = bool(engines.get("wasm", {}).get("ok"))
    # This Vercel build ships the Python Luau parser as its primary engine.
    # The optional WASM service is only needed for classic Lua/LuaJIT dialects.
    luau_ok = bool(engines.get("python_luau_parser"))
    overall_ok = luau_ok or wasm_ok
    payload = {
        "ok": overall_ok,
        "service": "Xynx Decompiler 7v",
        "version": VERSION,
        "runtime": "vercel-functions" if os.getenv("VERCEL") else "python-asgi",
        "status": "up" if overall_ok else "degraded",
        "engines": engines,
        "features": {"luau": luau_ok, "lua_family": wasm_ok},
        "maxBytes": MAX_BYTES,
        "upload": "user-supplied bytecode only",
        "note": "Luau is enabled. Lua 5.x/LuaJIT require an optional external WASM_URL engine." if not wasm_ok else None,
    }
    return JSONResponse(payload, status_code=200 if overall_ok else 502)


@app.get("/languages")
async def languages():
    wasm_available = bool(_wasm_base_url())
    languages_list = [
        {"id": "auto", "name": "Auto detect Luau", "dialect": "auto"},
        {"id": "luau", "name": "Luau / Roblox", "dialect": "luau"},
    ]
    if wasm_available:
        languages_list = [
            {"id": "auto", "name": "Auto detect", "dialect": "auto"},
            {"id": "lua51", "name": "Lua 5.1", "dialect": "lua5.1"},
            {"id": "lua52", "name": "Lua 5.2", "dialect": "lua5.2"},
            {"id": "lua53", "name": "Lua 5.3", "dialect": "lua5.3"},
            {"id": "lua54", "name": "Lua 5.4", "dialect": "lua5.4"},
            {"id": "lua55", "name": "Lua 5.5", "dialect": "lua5.5"},
            {"id": "luajit", "name": "LuaJIT", "dialect": "luajit"},
            {"id": "luau", "name": "Luau / Roblox", "dialect": "luau"},
        ]
    return {
        "service": "Xynx Decompiler 7v",
        "version": VERSION,
        "languages": languages_list,
        "engineAvailability": {"luau": True, "lua_family": wasm_available},
        "engineNote": None if wasm_available else "This Vercel build includes the Luau parser. Configure WASM_URL to enable Lua 5.x/LuaJIT.",
        "endpoints": [
            {"method": "GET", "route": "/", "body": "none", "response": "Website or service info JSON"},
            {"method": "GET", "route": "/health", "body": "none", "response": "Site and engine status JSON"},
            {"method": "GET", "route": "/languages", "body": "none", "response": "Language and endpoint catalog JSON"},
            {"method": "POST", "route": "/decompile", "body": 'JSON {"script", "dialect"?, "options"?} or Base64 body', "response": "Plain text; JSON {data} when options supplied"},
            {"method": "POST", "route": "/api/decompile", "body": 'JSON {"script":"<base64>","options"?}', "response": "JSON {data, queuePosition} with legacy ok/output aliases"},
            {"method": "POST", "route": "/v1/decompile, /v4/decompile, /bytefall/decompile", "body": "Same as /decompile", "response": "Plain text"},
            {"method": "POST", "route": "/luau/decompile", "body": "Base64 or JSON; Luau only", "response": "Plain text"},
            {"method": "POST", "route": "/lua/decompile", "body": "Base64 or JSON with dialect", "response": "Plain text"},
            {"method": "POST", "route": "/konstant/decompile", "body": "Raw bytes or Base64 text", "response": "Plain text"},
            {"method": "POST", "route": "/api/disassemble", "body": 'JSON {"bytecodeBase64"} / {"bytecode"}', "response": "Plain-text Luau disassembly"},
            {"method": "POST", "route": "/api/cfg", "body": 'JSON {"bytecodeBase64"} / {"script"}', "response": "Structured CFG and prototype JSON"},
            {"method": "POST", "route": "/api/ssa", "body": "JSON {script, options.renamingType?}", "response": "Conservative register SSA and type metadata report"},
            {"method": "POST", "route": "/api/clean", "body": 'JSON {"source", "mode"?}', "response": "Offline cleaner or BetterDecompiler result JSON"},
            {"method": "POST", "route": "/api/compile", "body": 'JSON {"source", "filename"?}', "response": "JSON {ok, bytecodeBase64}; Luau only"},
            {"method": "POST", "route": "/upload", "body": "multipart/form-data file", "response": "JSON {data, meta}"},
        ],
        "limits": {"maxBytecodeBytes": MAX_BYTES, "rateLimitPerMinutePerIp": RATE_LIMIT_PER_MIN},
    }


def _effective_dialect(data: bytes, requested: str) -> str:
    """Identify Luau chunks from their leading version byte; Lua chunks start with ESC + Lua signature."""
    if requested == "auto" and data and 3 <= data[0] <= 14:
        return "luau"
    return requested


async def _decompile_route(request: Request, output: str, forced_dialect: str | None = None):
    data, dialect, options, filename, is_json, options_present = await _extract_input(request, forced_dialect)
    dialect = _effective_dialect(data, dialect)
    if output == "api":
        options = _normalize_xynx_options(options)
        return await _api_decompile_queued(request, data, dialect, options, filename)
    if filename:
        options = {**options, "filename": filename}
    if dialect == "luau":
        try:
            source = python_decompile(data, filename=filename, options=options)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Luau decompilation failed: {exc}")
    else:
        response = await _call_wasm(data, dialect, options)
        if response.status_code >= 400:
            try:
                detail = response.json().get("error", response.text)
            except Exception:
                detail = response.text
            raise HTTPException(status_code=response.status_code, detail=detail)
        source = response.text
    if output == "dual" and is_json and (options_present or "application/json" in (request.headers.get("accept") or "").lower()):
        return JSONResponse({"data": source, "meta": {"version": VERSION, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "filename": filename}})
    return PlainTextResponse(source, media_type="text/plain; charset=utf-8")


@app.post("/decompile")
async def decompile_primary(request: Request):
    return await _decompile_route(request, "dual")


@app.post("/v1/decompile")
@app.post("/v4/decompile")
@app.post("/bytefall/decompile")
async def decompile_aliases(request: Request):
    return await _decompile_route(request, "text")


@app.post("/luau/decompile")
async def decompile_luau(request: Request):
    return await _decompile_route(request, "text", "luau")


@app.post("/lua/decompile")
async def decompile_lua(request: Request):
    return await _decompile_route(request, "text")


@app.post("/konstant/decompile")
async def decompile_konstant(request: Request):
    # This route accepts binary bytes, Base64 text, or JSON payloads.
    return await _decompile_route(request, "text")


@app.post("/api/decompile")
async def api_decompile(request: Request):
    return await _decompile_route(request, "api")


@app.post("/api/disassemble")
async def api_disassemble(request: Request):
    data, dialect, _options, filename, _is_json, _options_present = await _extract_input(request)
    dialect = _effective_dialect(data, dialect)
    if dialect not in ("auto", "luau"):
        raise HTTPException(status_code=422, detail="The bundled Python disassembler currently supports Luau bytecode only")
    try:
        parsed = parse_bytecode(data)
        result = disassemble(parsed, filename=filename)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Disassembly failed: {exc}")
    return PlainTextResponse(result, media_type="text/plain; charset=utf-8", headers={"X-SHA256": hashlib.sha256(data).hexdigest()})


@app.post("/api/cfg")
async def api_cfg(request: Request):
    data, dialect, options, _filename, _is_json, _options_present = await _extract_input(request)
    dialect = _effective_dialect(data, dialect)
    if dialect == "luau":
        try:
            cfg = build_cfg(parse_bytecode(data))
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"CFG generation failed: {exc}")
        return JSONResponse({"ok": True, "cfg": cfg, "engine": "xynx-python-luau"})
    response = await _call_wasm(data, dialect, options, "/api/cfg")
    if response.status_code >= 400:
        try:
            detail = response.json().get("error", response.text)
        except Exception:
            detail = response.text
        raise HTTPException(status_code=response.status_code, detail=detail)
    return JSONResponse(response.json())


@app.post("/api/ssa")
async def api_ssa(request: Request):
    data, dialect, options, _filename, _is_json, _options_present = await _extract_input(request)
    dialect = _effective_dialect(data, dialect)
    if dialect != "luau":
        raise HTTPException(status_code=422, detail="SSA analysis currently supports Luau bytecode only")
    try:
        bytecode = parse_bytecode(data)
        renaming = options.get("renamingType", "INFER")
        if renaming not in ("RAW", "INFER"):
            raise HTTPException(status_code=400, detail="renamingType must be RAW or INFER")
        return JSONResponse({
            "ok": True,
            "ssa": build_ssa(bytecode, renaming),
            "typeMetadata": type_metadata_report(bytecode),
            "engine": "xynx-python-luau",
        })
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"SSA analysis failed: {exc}")

@app.post("/api/clean")
async def api_clean(request: Request):
    raw = await _read_limited(request)
    try:
        payload = CleanRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False))
    if payload.mode == "offline":
        cleaned, stats = offline_clean(payload.source)
        return JSONResponse({
            "source": cleaned,
            "mode": "offline",
            "provider": "offline",
            "renamed": stats.get("renamed", 0),
            "comments": stats.get("comments_added", 0),
            "rename_map": stats.get("rename_map", {}),
        })
    return JSONResponse(await _call_better_clean(payload))


@app.post("/api/compile")
async def api_compile(request: Request):
    raw = await _read_limited(request)
    try:
        payload = CompileRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False))
    compiler = os.getenv("LUAU_COMPILE_BIN") or shutil.which("luau-compile")
    if not compiler or not Path(compiler).exists():
        raise HTTPException(status_code=503, detail="Luau compiler is not installed on this host")
    # Only write a temporary source file; user code is never executed.
    with tempfile.TemporaryDirectory(prefix="xynx-compile-") as temp_dir:
        source_path = Path(temp_dir) / "input.luau"
        source_path.write_text(payload.source, encoding="utf-8")
        try:
            result = subprocess.run(
                [compiler, "--binary", str(source_path)],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(status_code=408, detail="Compilation timed out")
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", errors="replace")[:2000] or "Compilation failed"
            raise HTTPException(status_code=422, detail=message)
        if not result.stdout:
            message = result.stderr.decode("utf-8", errors="replace")[:2000] or "Compiler returned empty bytecode"
            raise HTTPException(status_code=422, detail=message)
        return JSONResponse({
            "ok": True,
            "filename": payload.filename,
            "bytecodeBase64": base64.b64encode(result.stdout).decode("ascii"),
            "size": len(result.stdout),
            "sha256": hashlib.sha256(result.stdout).hexdigest(),
            "compiler": "Luau luau-compile",
        })


@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename supplied")
    data = await file.read(MAX_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds maximum bytecode size")
    options: dict[str, Any] = {}
    if _effective_dialect(data, "auto") == "luau":
        try:
            source = python_decompile(data, filename=file.filename, options=options)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Luau decompilation failed: {exc}")
    else:
        response = await _call_wasm(data, "auto", options)
        if response.status_code >= 400:
            raise HTTPException(status_code=response.status_code, detail=response.text[:500])
        source = response.text
    return JSONResponse({"data": source, "meta": {"filename": file.filename, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "version": VERSION}})


@app.get("/api/engines")
async def api_engines():
    return await _render_engine_status()
