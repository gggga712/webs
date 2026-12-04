"""Xynx Decompiler 7v — Vercel-ready Roblox Luau API and web UI."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import uuid
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.middleware.base import BaseHTTPMiddleware

from parser import build_cfg, build_ssa, type_metadata_report, decompile as python_decompile, disassemble, parse_bytecode
from engines.luau_backends import (
    EngineExecutionError,
    EngineUnavailableError,
    decompile_luau as hybrid_luau_decompile,
    decompile_standard_lua,
    engine_status as luau_engine_status,
)
from cleaner import offline_clean
from engines.release_luau import ReleaseLuauUnavailable, ReleaseLuauError, obfuscate_luau_source, release_luau_status
from engines.luau_compatibility import analyze_luau_compatibility
from engines.obfuscation_validation import analyze_luau_source
from engines.prometheus_obfuscator import PrometheusUnavailable, PrometheusError, obfuscate_with_prometheus, prometheus_status
from engines.source_obfuscation import SourceTransformError, transform_luau_source

VERSION = "7.3.1"
logger = logging.getLogger("xynx.api")
# Vercel has a hard request-body ceiling around 4.5 MB. The standalone ASGI
# deployment can accept 8 MB JSON bodies and up to 6 MiB decoded bytecode.
ON_VERCEL = bool(os.getenv("VERCEL"))
MAX_BYTES = int(os.getenv("MAX_BYTECODE_BYTES", str((3 if ON_VERCEL else 6) * 1024 * 1024)))
MAX_REQUEST_BYTES = int(os.getenv("MAX_REQUEST_BYTES", str(4_300_000 if ON_VERCEL else 8 * 1024 * 1024)))
API_QUEUE_PER_IP = int(os.getenv("API_QUEUE_PER_IP", "5"))
API_DECOMPILE_CONCURRENCY = max(1, int(os.getenv("API_DECOMPILE_CONCURRENCY", "1")))
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))
RATE_LIMIT_MAX_TRACKED_IPS = 5000
TRUSTED_PROXY_HOPS = max(0, int(os.getenv("XYNX_TRUSTED_PROXY_HOPS", "1")))
DIALECTS = {"auto", "luau", "lua51", "lua52", "lua53", "lua54", "lua55", "luajit"}
B64_RE = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")
# The application package lives under backend/; project assets/config stay at the repository root.
BASE_DIR = Path(__file__).resolve().parent.parent
INDEX_FILE = BASE_DIR / "frontend" / "index.html"

app = FastAPI(
    title="Xynx Decompiler 7v",
    description="Roblox Luau bytecode decompilation, disassembly, CFG and source cleanup.",
    version=VERSION,
)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[x.strip() for x in os.getenv("ALLOWED_ORIGINS", "*").split(",") if x.strip()],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Accept", "X-API-Key", "X-Xynx-Bytecode-Length"],
    max_age=600,
)

# Small in-process rate limiter. For multi-instance production deployments, put
# a shared limiter (e.g. Redis/edge gateway) in front of this service.
_rate_hits: dict[str, tuple[int, float]] = {}


_REDIS_RATE_HIT = (
    "local c = redis.call('INCR', KEYS[1])\n"
    "if c == 1 then redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1])) end\n"
    "local ttl = redis.call('TTL', KEYS[1])\n"
    "if ttl < 0 then redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1])); ttl = tonumber(ARGV[1]) end\n"
    "return {c, ttl}"
)
RATE_LIMIT_WINDOW_SECONDS = 60


def _memory_rate_hit(client_ip: str) -> tuple[int, int]:
    """Count a request in the in-process table; returns (count, retry_after)."""
    now = time.monotonic()
    count, reset = _rate_hits.get(client_ip, (0, now + RATE_LIMIT_WINDOW_SECONDS))
    if reset <= now:
        count, reset = 0, now + RATE_LIMIT_WINDOW_SECONDS
    count += 1
    _rate_hits[client_ip] = (count, reset)
    if len(_rate_hits) > RATE_LIMIT_MAX_TRACKED_IPS:
        _prune_rate_hits(now, keep=client_ip)
    return count, max(1, int(reset - now))


async def _rate_limit_hit(client_ip: str) -> tuple[int, int]:
    """Count a request and return (count, retry_after_seconds).

    With REDIS_URL set the counter is shared by every instance. If Redis is
    unavailable the limiter falls back to this process's own table rather than
    rejecting traffic, because the limiter is protective, not a hard dependency.
    """
    try:
        redis_client = _redis_queue()
    except (RedisError, ValueError, OSError) as exc:
        logger.warning("Redis rate limiter unavailable; using in-process limiter: %s", type(exc).__name__)
        redis_client = None
    if redis_client is not None:
        key = "xynx:api:rate:" + hashlib.sha256(client_ip.encode("utf-8")).hexdigest()
        try:
            count, ttl = await redis_client.eval(_REDIS_RATE_HIT, 1, key, RATE_LIMIT_WINDOW_SECONDS)
            return int(count), max(1, int(ttl))
        except (RedisError, ValueError, TypeError, OSError) as exc:
            logger.warning("Redis rate limiter failed; using in-process limiter: %s", type(exc).__name__)
    return _memory_rate_hit(client_ip)


def _prune_rate_hits(now: float, keep: str) -> None:
    """Bound the limiter table without resetting everyone's counters.

    Expired windows are dropped first; if the table is still too large, the
    windows closest to expiring go next (they would reset soonest anyway).
    """
    for ip in [ip for ip, (_, reset) in _rate_hits.items() if reset <= now and ip != keep]:
        del _rate_hits[ip]
    excess = len(_rate_hits) - RATE_LIMIT_MAX_TRACKED_IPS
    if excess > 0:
        oldest = sorted((reset, ip) for ip, (_, reset) in _rate_hits.items() if ip != keep)[:excess]
        for _, ip in oldest:
            del _rate_hits[ip]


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
    """Return the client address used for rate limiting and queueing.

    ``X-Forwarded-For`` is client-controlled: the first entry is whatever the
    caller sent, so trusting it lets anyone dodge per-IP limits. Each trusted
    proxy appends the address it saw, so the entry ``XYNX_TRUSTED_PROXY_HOPS``
    positions from the right is the one added by our own infrastructure.
    Default is 1 (a single proxy such as Vercel or Railway). Set it to 0 to
    ignore the header and use the socket address when running without a proxy.
    """
    peer = request.client.host if request.client else "unknown"
    hops = TRUSTED_PROXY_HOPS
    if hops <= 0:
        return peer
    entries = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",") if part.strip()]
    if len(entries) >= hops:
        return entries[-hops]
    return peer


async def _api_decompile_queued(
    request: Request, data: bytes, dialect: str, options: dict[str, Any], filename: str | None
) -> JSONResponse:
    ip = _request_ip(request)
    try:
        redis_client = _redis_queue()
    except (RedisError, ValueError, OSError) as exc:
        logger.warning("Redis queue configuration unavailable: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Shared request queue is misconfigured or unavailable")
    redis_key = "xynx:api:inflight:" + hashlib.sha256(ip.encode("utf-8")).hexdigest()
    if redis_client is not None:
        try:
            depth = int(await redis_client.eval(_REDIS_ACQUIRE, 1, redis_key, API_QUEUE_PER_IP, 3600))
        except (RedisError, ValueError, OSError) as exc:
            logger.warning("Redis queue unavailable; request rejected: %s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="Shared request queue is temporarily unavailable")
        if depth < 0:
            raise HTTPException(
                status_code=429,
                detail="Too many queued requests for your IP",
                headers={"Retry-After": "10"},
            )
    else:
        async with _api_queue_lock:
            depth = _api_queue_counts.get(ip, 0)
            if depth >= API_QUEUE_PER_IP:
                raise HTTPException(
                    status_code=429,
                    detail="Too many queued requests for your IP",
                    headers={"Retry-After": "10"},
                )
            _api_queue_counts[ip] = depth + 1
    try:
        async with _api_decompile_semaphore:
            try:
                if dialect == "luau":
                    source = await asyncio.to_thread(hybrid_luau_decompile, data, filename=filename, options=options)
                else:
                    source = await asyncio.to_thread(decompile_standard_lua, data, filename=filename, options=options)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=f"Invalid or unsupported bytecode: {exc}")
            except EngineUnavailableError as exc:
                logger.warning("Decompiler unavailable: %s", exc)
                if dialect == "luau":
                    # Validate the payload independently, but never disguise
                    # disassembly as recovered source when the native engine is absent.
                    try:
                        parse_bytecode(data)
                    except ValueError as parse_exc:
                        raise HTTPException(status_code=422, detail=f"Invalid or unsupported bytecode: {parse_exc}")
                raise HTTPException(status_code=503, detail="The required decompiler engine is not installed on this server")
            except (asyncio.TimeoutError, subprocess.TimeoutExpired) as exc:
                logger.warning("Decompiler timed out: %s", type(exc).__name__)
                raise HTTPException(status_code=504, detail="Decompilation timed out; try a smaller bytecode file")
            except EngineExecutionError as exc:
                logger.warning("Decompiler execution failed: %s", exc)
                raise HTTPException(status_code=502, detail="The decompiler engine could not process this bytecode")
            except Exception:
                request_id = uuid.uuid4().hex[:12]
                logger.exception("Unexpected decompile failure request_id=%s dialect=%s bytes=%d", request_id, dialect, len(data))
                raise HTTPException(status_code=500, detail=f"Internal decompilation error (reference {request_id})")
            return JSONResponse({"data": source, "queuePosition": depth})
    finally:
        if redis_client is not None:
            try:
                await redis_client.eval(_REDIS_RELEASE, 1, redis_key)
            except Exception as exc:
                # Never turn a completed decompilation into HTTP 500 because
                # Redis became unavailable during best-effort queue cleanup.
                logger.warning("Redis queue release failed: %s", type(exc).__name__)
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
    if request.url.path in {"/api/decompile", "/xapi/decompile"}:
        detail = exc.detail
        message = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
        return JSONResponse({"error": message}, status_code=exc.status_code, headers=exc.headers)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    request_id = uuid.uuid4().hex[:12]
    logger.exception("Unhandled request failure request_id=%s path=%s", request_id, request.url.path)
    if request.url.path in {"/api/decompile", "/xapi/decompile"}:
        return JSONResponse(
            {"error": f"Internal server error (reference {request_id})"},
            status_code=500,
        )
    return JSONResponse(
        {"ok": False, "error": f"Internal server error (reference {request_id})"},
        status_code=500,
    )


@app.middleware("http")
async def security_and_rate_limit(request: Request, call_next):
    start = time.perf_counter()
    response = None
    if request.method == "POST" and RATE_LIMIT_PER_MIN > 0:
        count, retry = await _rate_limit_hit(_request_ip(request))
        if count > RATE_LIMIT_PER_MIN:
            payload = {"error": "Rate limit exceeded; retry shortly."} if request.url.path in {"/api/decompile", "/xapi/decompile"} else {"ok": False, "error": "Rate limit exceeded; retry shortly."}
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


class DiffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    script1: str = Field(min_length=1)
    script2: str = Field(min_length=1)
    dialect: str = Field(default="auto")
    filename1: str | None = None
    filename2: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class CleanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=5_000_000)
    mode: str = Field(default="offline", pattern="^offline$")


class CompileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=1_000_000)
    filename: str = Field(default="script.luau", max_length=128)


class ObfuscateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=1_000_000)
    filename: str = Field(default="script.luau", max_length=128)
    level: int = Field(default=1, ge=1, le=4)
    anti_tamper: bool = False
    return_wrapper: bool = False


class PrometheusObfuscateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=1_000_000)
    filename: str = Field(default="script.luau", max_length=128)
    preset: str = Field(default="Weak", pattern="^(Weak|Medium|Strong)$")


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
    if "application/octet-stream" in ctype:
        # Explicit binary mode: preserve every byte exactly. Do not run the
        # Base64 heuristic here; valid bytecode can consist only of ASCII bytes.
        if len(raw) > MAX_BYTES:
            raise HTTPException(status_code=413, detail=f"Bytecode exceeds {MAX_BYTES} bytes")
        expected_length = request.headers.get("x-xynx-bytecode-length")
        if expected_length is not None:
            try:
                expected = int(expected_length)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="Invalid X-Xynx-Bytecode-Length")
            if expected < 0 or expected != len(raw):
                raise HTTPException(
                    status_code=400,
                    detail=f"Byte length mismatch: expected {expected}, received {len(raw)}",
                )
        data = raw
    elif "application/json" in ctype or raw.lstrip().startswith(b"{"):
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
        # Legacy plain-text bodies are Base64; other bodies are raw bytes.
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


async def _render_engine_status() -> dict[str, Any]:
    result: dict[str, Any] = {"python_luau_parser": True, "luau_backends": luau_engine_status(), "release_luau": release_luau_status(), "prometheus": prometheus_status()}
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
    backends = engines.get("luau_backends", {})
    # The Python parser is analysis-only: it cannot recover source and must
    # never make the production decompiler report healthy by itself.
    native_luau_ok = any(
        bool(backends.get(name, {}).get("available"))
        for name in ("jte", "pumbaa")
    )
    lua_family_ok = bool(backends.get("lua_family", {}).get("available"))
    payload = {
        "ok": native_luau_ok,
        "service": "Xynx Decompiler 7v",
        "version": VERSION,
        "runtime": "vercel-functions" if os.getenv("VERCEL") else "python-asgi",
        "status": "up" if native_luau_ok else "degraded",
        "engines": engines,
        "features": {
            "luau": native_luau_ok,
            "lua_family": lua_family_ok,
            "analysis": bool(engines.get("python_luau_parser")),
        },
        "maxBytes": MAX_BYTES,
        "upload": "user-supplied bytecode only",
        "note": "Native JTE or Pumbaa is required for Luau source recovery; the Python parser is analysis-only.",
    }
    return JSONResponse(payload, status_code=200 if native_luau_ok else 503)


@app.get("/languages")
async def languages():
    languages_list = [
        {"id": "auto", "name": "Auto detect", "dialect": "auto"},
        {"id": "luau", "name": "Roblox Luau", "dialect": "luau", "extension": ".luau"},
        {"id": "lua51", "name": "Lua 5.1", "dialect": "lua51", "extension": ".lua"},
        {"id": "lua52", "name": "Lua 5.2", "dialect": "lua52", "extension": ".lua"},
        {"id": "lua53", "name": "Lua 5.3", "dialect": "lua53", "extension": ".lua"},
        {"id": "lua54", "name": "Lua 5.4", "dialect": "lua54", "extension": ".lua"},
        {"id": "lua55", "name": "Lua 5.5", "dialect": "lua55", "extension": ".lua"},
        {"id": "luajit", "name": "LuaJIT 2.0 / 2.1", "dialect": "luajit", "extension": ".lua"},
    ]
    return {
        "service": "Xynx Decompiler 7v",
        "version": VERSION,
        "languages": languages_list,
        "engineAvailability": {"luau": True, "lua_family": bool(luau_engine_status().get("lua_family", {}).get("available"))},
        "engineNote": "Lua-family bytecode uses the JTE native Rust backend; Roblox Luau uses the Luau hybrid backend.",
        "endpoints": [
            {"method": "GET", "route": "/", "body": "none", "response": "Website or service info JSON"},
            {"method": "GET", "route": "/health", "body": "none", "response": "Site and engine status JSON"},
            {"method": "GET", "route": "/languages", "body": "none", "response": "Language and endpoint catalog JSON"},
            {"method": "POST", "route": "/decompile", "body": 'JSON {"script", "dialect"?, "options"?} or Base64 body', "response": "Plain text; JSON {data} when options supplied"},
            {"method": "POST", "route": "/api/decompile, /xapi/decompile", "body": 'JSON {"script":"<base64>","options"?}', "response": "JSON {data, queuePosition} with legacy ok/output aliases"},
            {"method": "POST", "route": "/v1/decompile, /v4/decompile, /bytefall/decompile", "body": "Same as /decompile", "response": "Plain text"},
            {"method": "POST", "route": "/luau/decompile", "body": "Base64 or JSON; Luau only", "response": "Plain text .luau"},
            {"method": "POST", "route": "/lua/decompile", "body": "Base64 or JSON; Lua 5.x / LuaJIT bytecode", "response": "Plain text .lua"},

            {"method": "POST", "route": "/konstant/decompile", "body": "Raw bytes or Base64 text", "response": "Plain text"},
            {"method": "POST", "route": "/api/diff", "body": 'JSON {script1, script2, dialect?, options?}; Base64 bytecode inputs', "response": "Unified diff of native-decompiled source"},
            {"method": "POST", "route": "/api/disassemble", "body": 'JSON {"bytecodeBase64"} / {"bytecode"}', "response": "Plain-text Luau disassembly"},
            {"method": "POST", "route": "/api/cfg", "body": 'JSON {"bytecodeBase64"} / {"script"}', "response": "Structured CFG and prototype JSON"},
            {"method": "POST", "route": "/api/ssa", "body": "JSON {script, options.renamingType?}", "response": "Conservative register SSA and type metadata report"},
            {"method": "POST", "route": "/api/clean", "body": 'JSON {"source", "mode"?}', "response": "Offline Luau source cleanup JSON"},
            {"method": "POST", "route": "/api/compile", "body": 'JSON {"source", "filename"?}', "response": "JSON {ok, bytecodeBase64}; Luau only"},
            {"method": "POST", "route": "/upload", "body": "multipart/form-data file", "response": "JSON {data, meta}"},
        ],
        "limits": {"maxBytecodeBytes": MAX_BYTES, "rateLimitPerMinutePerIp": RATE_LIMIT_PER_MIN},
    }


def _effective_dialect(data: bytes, requested: str) -> str:
    """Validate explicit modes and detect standard Lua/LuaJIT signatures in auto mode."""
    if requested == "auto":
        if data.startswith(b"\x1bLua"):
            version = data[4]
            return {0x51: "lua51", 0x52: "lua52", 0x53: "lua53", 0x54: "lua54", 0x55: "lua55"}.get(version, "lua")
        if data.startswith(b"\x1bLJ"):
            return "luajit"
        return "luau"
    return requested


def _validate_luau_bytecode_version(data: bytes) -> None:
    """Reject unsupported Luau bytecode versions before native engine execution."""
    if not data:
        raise HTTPException(status_code=422, detail="Invalid or unsupported bytecode: empty Luau bytecode")
    version = data[0]
    if not 3 <= version <= 14:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid or unsupported bytecode: unsupported Luau bytecode version {version} (supported: 3-14)",
        )


def _looks_like_luau_source_text(data: bytes) -> bool:
    sample = data.lstrip().lower()
    return sample.startswith((
        b"return ", b"local ", b"function ", b"if ", b"for ",
        b"while ", b"repeat ", b"do ", b"--",
    ))


async def _decompile_route(request: Request, output: str, forced_dialect: str | None = None):
    data, dialect, options, filename, is_json, options_present = await _extract_input(request, forced_dialect)
    dialect = _effective_dialect(data, dialect)
    if dialect == "luau" and forced_dialect == "luau" and _looks_like_luau_source_text(data):
        raise HTTPException(
            status_code=422,
            detail="Received Luau source text, not compiled bytecode (or an invalid bytecode header). Compile it with ReleaseLuau before decompiling.",
        )
    if output == "api" and dialect == "luau":
        _validate_luau_bytecode_version(data)
    if output == "api":
        options = _normalize_xynx_options(options)
        return await _api_decompile_queued(request, data, dialect, options, filename)
    if filename:
        options = {**options, "filename": filename}
    if dialect == "luau":
        try:
            source = hybrid_luau_decompile(data, filename=filename, options=options)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid or unsupported bytecode: {exc}")
        except EngineUnavailableError:
            raise HTTPException(status_code=503, detail="The required decompiler engine is not installed on this server")
        except (asyncio.TimeoutError, subprocess.TimeoutExpired):
            raise HTTPException(status_code=504, detail="Decompilation timed out; try a smaller bytecode file")
        except EngineExecutionError:
            raise HTTPException(status_code=502, detail="The decompiler engine could not process this bytecode")
    else:
        try:
            source = decompile_standard_lua(data, filename=filename, options=options)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid or unsupported bytecode: {exc}")
        except EngineUnavailableError:
            raise HTTPException(status_code=503, detail="The required decompiler engine is not installed on this server")
        except (asyncio.TimeoutError, subprocess.TimeoutExpired):
            raise HTTPException(status_code=504, detail="Decompilation timed out; try a smaller bytecode file")
        except EngineExecutionError:
            raise HTTPException(status_code=502, detail="The decompiler engine could not process this bytecode")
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
async def decompile_standard_lua_route(request: Request):
    return await _decompile_route(request, "text", "auto")


@app.post("/konstant/decompile")
async def decompile_konstant(request: Request):
    # This route accepts binary bytes, Base64 text, or JSON payloads.
    return await _decompile_route(request, "text")


@app.post("/api/decompile")
@app.post("/xapi/decompile")
async def api_decompile(request: Request):
    return await _decompile_route(request, "api")


@app.post("/api/diff")
async def api_diff(request: Request):
    """Decompile two Base64 bytecode inputs and return a unified source diff."""
    raw = await _read_limited(request)
    try:
        payload = DiffRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False))
    if payload.dialect not in DIALECTS:
        raise HTTPException(status_code=400, detail=f"Unsupported dialect. Choose: {', '.join(sorted(DIALECTS))}")
    first = _decode_b64(payload.script1)
    second = _decode_b64(payload.script2)
    dialect1 = _effective_dialect(first, payload.dialect)
    dialect2 = _effective_dialect(second, payload.dialect)
    if dialect1 != dialect2:
        raise HTTPException(status_code=422, detail="Both bytecode inputs must resolve to the same dialect")
    options = _normalize_xynx_options(payload.options)

    async def recover(data: bytes, filename: str | None) -> str:
        try:
            if dialect1 == "luau":
                return await asyncio.to_thread(hybrid_luau_decompile, data, filename=filename, options=options)
            return await asyncio.to_thread(decompile_standard_lua, data, filename=filename, options=options)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid or unsupported bytecode: {exc}")
        except EngineUnavailableError:
            raise HTTPException(status_code=503, detail="The required native decompiler engine is not installed")
        except (asyncio.TimeoutError, subprocess.TimeoutExpired):
            raise HTTPException(status_code=504, detail="Decompilation timed out")
        except EngineExecutionError:
            raise HTTPException(status_code=502, detail="The native decompiler could not process one of the inputs")

    import difflib
    source1, source2 = await asyncio.gather(
        recover(first, payload.filename1),
        recover(second, payload.filename2),
    )
    diff = "\\n".join(difflib.unified_diff(
        source1.splitlines(), source2.splitlines(),
        fromfile=payload.filename1 or "script1",
        tofile=payload.filename2 or "script2",
        lineterm="",
    ))
    return JSONResponse({
        "ok": True,
        "dialect": dialect1,
        "diff": diff,
        "identical": source1 == source2,
        "source1": source1,
        "source2": source2,
    })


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
    raise HTTPException(status_code=422, detail="CFG generation currently supports Luau bytecode only")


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
    cleaned, stats = offline_clean(payload.source)
    return JSONResponse({
        "source": cleaned,
        "mode": "offline",
        "provider": "offline",
        "renamed": stats.get("renamed", 0),
        "comments": stats.get("comments_added", 0),
        "rename_map": stats.get("rename_map", {}),
    })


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



@app.post("/api/obfuscate")
async def api_obfuscate(request: Request):
    raw = await _read_limited(request)
    try:
        payload = ObfuscateRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False))
    validation = await asyncio.to_thread(analyze_luau_source, payload.source, filename=payload.filename)
    if validation.get("engineAvailable") is False:
        raise HTTPException(status_code=503, detail=validation["diagnostics"][0]["message"])
    if not validation["compatible"]:
        raise HTTPException(status_code=422, detail={"message": "Luau compatibility validation failed", "diagnostics": validation["diagnostics"]})
    try:
        output, build_id = await asyncio.to_thread(
            obfuscate_luau_source, payload.source, filename=payload.filename,
            level=payload.level, anti_tamper=payload.anti_tamper,
            return_wrapper=payload.return_wrapper
        )
    except ReleaseLuauUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ReleaseLuauError as exc:
        logger.warning("ReleaseLuau obfuscation failed: %s", type(exc).__name__)
        raise HTTPException(status_code=422, detail=str(exc))
    return JSONResponse({
        "ok": True,
        "data": output,
        "filename": Path(payload.filename).stem + ".luau",
        "buildId": build_id,
        "engine": "ReleaseLuau",
    })


@app.post("/api/obfuscate/source")
async def api_obfuscate_source(request: Request):
    """Apply conservative source-level transforms independently of the native VM."""
    raw = await _read_limited(request)
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Expected a JSON request body")
    if not isinstance(payload, dict) or not isinstance(payload.get("source"), str):
        raise HTTPException(status_code=422, detail="source must be a string")
    options = payload.get("options") or {}
    if not isinstance(options, dict):
        raise HTTPException(status_code=422, detail="options must be an object")
    try:
        output, stats = await asyncio.to_thread(
            transform_luau_source,
            payload["source"],
            minify=options.get("minify", False),
            mask_numbers=options.get("maskNumbers", False),
            encode_strings=options.get("encodeStrings", False),
        )
    except SourceTransformError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return JSONResponse({"ok": True, "data": output, "stats": stats, "engine": "Xynx Source Transformer"})


@app.post("/api/obfuscate/prometheus")
async def api_obfuscate_prometheus(request: Request):
    """Run the pinned Prometheus AST-based obfuscator in LuaU mode."""
    raw = await _read_limited(request)
    try:
        payload = PrometheusObfuscateRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False))
    try:
        output, build_id = await asyncio.to_thread(
            obfuscate_with_prometheus,
            payload.source,
            filename=payload.filename,
            preset=payload.preset,
        )
    except PrometheusUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except PrometheusError as exc:
        logger.warning("Prometheus obfuscation failed: %s", type(exc).__name__)
        raise HTTPException(status_code=422, detail=str(exc))
    return JSONResponse({
        "ok": True,
        "data": output,
        "filename": Path(payload.filename).stem + ".obfuscated.luau",
        "buildId": build_id,
        "engine": "Prometheus",
        "preset": payload.preset,
        "target": "LuaU",
        "compatibility": "Upstream Luau support is basic/incomplete; validate in Roblox Studio.",
    })


@app.post("/api/obfuscate/analyze")
async def api_obfuscation_analyze(request: Request):
    """Validate compiler syntax and the exact native ReleaseLuau subset."""
    raw = await _read_limited(request)
    try:
        payload = ObfuscateRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False))
    report = await asyncio.to_thread(analyze_luau_source, payload.source, filename=payload.filename)
    analysis = {**report, "status": "within_known_subset" if report["compatible"] else "unsupported_syntax"}
    status_code = 200 if report["compatible"] else 503 if report.get("engineAvailable") is False else 422
    return JSONResponse({"ok": report["compatible"], "analysis": analysis, **report}, status_code=status_code)


@app.post("/api/obfuscate/benchmark")
async def api_obfuscation_benchmark(request: Request):
    raw = await _read_limited(request)
    try:
        payload = ObfuscateRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False))
    try:
        from engines.obfuscation_benchmark import run_obfuscation_benchmark
        report = await asyncio.to_thread(
            run_obfuscation_benchmark, payload.source, payload.filename
        )
    except ReleaseLuauUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ReleaseLuauError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return JSONResponse(report)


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
    try:
        source = hybrid_luau_decompile(data, filename=file.filename, options=options)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Luau decompilation failed: {exc}")
    return JSONResponse({"data": source, "meta": {"filename": file.filename, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "version": VERSION}})


@app.get("/api/engines")
async def api_engines():
    return await _render_engine_status()
