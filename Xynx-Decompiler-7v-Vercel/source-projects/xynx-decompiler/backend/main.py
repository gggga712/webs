"""
Xynx Decompiler v7
Compatible multi-route decompile API (Kynx-style) + toolkit endpoints.
"""

from __future__ import annotations

import base64
import hashlib
import re
import time
from typing import Any, Dict, List, Literal, Optional, Union

from fastapi import FastAPI, File, Request, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.base import BaseHTTPMiddleware

from parser import decompile, parse_bytecode, disassemble, build_cfg
from cleaner import offline_clean

VERSION = "7.0.0"
MAX_BYTES = 16 * 1024 * 1024
_B64_RE = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")

app = FastAPI(
    title="Xynx Decompiler",
    description="Xynx Decompiler v7 — multi-route Luau bytecode toolkit",
    version=VERSION,
)


class TimingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Process-Time"] = f"{time.perf_counter() - start:.4f}s"
        response.headers["X-Xynx-Version"] = VERSION
        return response


app.add_middleware(TimingMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    max_age=600,
)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class DecompileOptions(BaseModel):
    model_config = ConfigDict(extra="ignore")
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


class ScriptJson(BaseModel):
    """{"script":"<base64>"} or with options / filename."""
    model_config = ConfigDict(extra="ignore")
    script: Optional[str] = None
    bytecodeBase64: Optional[str] = None
    options: Optional[DecompileOptions] = None
    filename: Optional[str] = None
    dialect: Optional[str] = None


class BytecodeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    bytecode: str = Field(..., min_length=4)
    filename: Optional[str] = None
    options: Optional[DecompileOptions] = None

    @field_validator("bytecode")
    @classmethod
    def b64_shape(cls, v: str) -> str:
        v = re.sub(r"\s+", "", v)
        if not _B64_RE.match(v):
            raise ValueError("bytecode must be base64")
        return v


class CleanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: str = Field(..., min_length=1, max_length=5_000_000)
    mode: Literal["offline"] = "offline"


class CompileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(..., min_length=1)
    filename: Optional[str] = "script.luau"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _b64_decode(s: str) -> bytes:
    s = re.sub(r"\s+", "", s).replace("-", "+").replace("_", "/")
    if not _B64_RE.match(s):
        raise HTTPException(status_code=400, detail="Expected valid base64 bytecode")
    pad = 4 - (len(s) % 4)
    if pad != 4:
        s += "=" * pad
    try:
        data = base64.b64decode(s, validate=True)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid base64: {e}")
    if not data:
        raise HTTPException(status_code=400, detail="Empty bytecode")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Bytecode too large (max 16 MB)")
    return data


def _run(data: bytes, filename: Optional[str] = None, opts: Optional[DecompileOptions] = None) -> str:
    opts = opts or DecompileOptions()
    try:
        text = decompile(data, filename=filename, options=opts)
        if opts.offlineClean:
            text, _ = offline_clean(text)
        return text
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Decompile failed: {e}")


async def _extract_bytes_from_request(request: Request) -> tuple[bytes, Optional[str], DecompileOptions]:
    """
    Accept:
      - JSON {"script":"<b64>"} / {"bytecodeBase64":"..."} / {"bytecode":"..."}
      - JSON {"script","options"}
      - raw body as base64 text
      - raw body as binary bytecode
    """
    ctype = (request.headers.get("content-type") or "").lower()
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty body")
    if len(raw) > MAX_BYTES * 2:
        raise HTTPException(status_code=413, detail="Body too large")

    filename = None
    opts = DecompileOptions()

    if "application/json" in ctype or raw[:1] in (b"{", b"["):
        try:
            import json
            obj = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON body")
        if not isinstance(obj, dict):
            raise HTTPException(status_code=400, detail="JSON body must be an object")
        b64 = obj.get("script") or obj.get("bytecodeBase64") or obj.get("bytecode")
        if not isinstance(b64, str):
            raise HTTPException(
                status_code=400,
                detail='Expected JSON {"script":"<base64>"} or {"bytecodeBase64":"..."}',
            )
        filename = obj.get("filename")
        if isinstance(obj.get("options"), dict):
            try:
                opts = DecompileOptions(**obj["options"])
            except Exception:
                opts = DecompileOptions()
        return _b64_decode(b64), filename, opts

    # text/plain or no content-type: try base64 text, else raw bytes
    text = raw.decode("utf-8", errors="strict") if raw.isascii() else None
    if text is not None:
        stripped = re.sub(r"\s+", "", text)
        if _B64_RE.match(stripped) and len(stripped) >= 4:
            try:
                return _b64_decode(stripped), None, opts
            except HTTPException:
                pass
    # raw bytecode bytes
    if len(raw) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Bytecode too large (max 16 MB)")
    return raw, None, opts


# ---------------------------------------------------------------------------
# Core info / health / languages
# ---------------------------------------------------------------------------

@app.get("/")
async def root():
    return {
        "service": "Xynx Decompiler",
        "version": VERSION,
        "docs": "/docs",
        "health": "/health",
        "languages": "/languages",
        "primary": 'POST /decompile  JSON {"script","options"} → JSON {"data"}',
    }


@app.get("/health")
async def health():
    return {
        "ok": True,
        "service": "Xynx Decompiler",
        "version": VERSION,
        "engine": "python-parser+cleaner",
        "status": "up",
    }


@app.get("/languages")
async def languages():
    return {
        "languages": [
            {
                "id": "luau",
                "name": "Luau (Roblox)",
                "bytecodeVersions": "3–14 (best effort)",
                "routes": ["/decompile", "/luau/decompile", "/v4/decompile", "/v1/decompile", "/bytefall/decompile", "/api/decompile"],
            },
            {
                "id": "lua",
                "name": "Lua (generic label)",
                "note": "Same engine; Luau-oriented parser",
                "routes": ["/lua/decompile"],
            },
        ]
    }


# ---------------------------------------------------------------------------
# Primary: JSON {script, options} → JSON {data}
# ---------------------------------------------------------------------------

@app.post("/decompile")
async def decompile_xynx(request: Request):
    """
    Dual mode for compatibility:
    - If client asks JSON / sends options → {"data": "..." }
    - If Accept text or legacy clients → plain text source
    Default for application/json body with options or Accept application/json → JSON {data}
    """
    data, filename, opts = await _extract_bytes_from_request(request)
    source = _run(data, filename, opts)

    accept = (request.headers.get("accept") or "").lower()
    # Prefer JSON {data} when client clearly wants JSON
    wants_json = (
        "application/json" in accept
        or (request.headers.get("content-type") or "").lower().find("application/json") >= 0
    )
    # Always return JSON {data} for the canonical Xynx contract when body was JSON
    ctype = (request.headers.get("content-type") or "").lower()
    if "application/json" in ctype or "application/json" in accept:
        return JSONResponse(
            content={
                "data": source,
                "meta": {
                    "version": VERSION,
                    "sha256": _sha256(data),
                    "size": len(data),
                    "filename": filename,
                },
            }
        )
    return PlainTextResponse(source, media_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------------------
# Kynx-compatible aliases → plain text (unless noted)
# ---------------------------------------------------------------------------

async def _plain_decompile(request: Request) -> PlainTextResponse:
    data, filename, opts = await _extract_bytes_from_request(request)
    source = _run(data, filename, opts)
    return PlainTextResponse(source, media_type="text/plain; charset=utf-8")


@app.post("/v4/decompile")
@app.post("/v1/decompile")
@app.post("/bytefall/decompile")
async def decompile_aliases(request: Request):
    return await _plain_decompile(request)


@app.post("/luau/decompile")
async def decompile_luau(request: Request):
    """Luau only — same engine, plain text."""
    return await _plain_decompile(request)


@app.post("/lua/decompile")
async def decompile_lua(request: Request):
    """Lua label route — same engine (Luau parser), plain text."""
    return await _plain_decompile(request)


@app.post("/konstant/decompile")
async def decompile_konstant(request: Request):
    """Raw bytecode bytes (text/plain or binary) → plain text source."""
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty body")
    if len(raw) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Bytecode too large (max 16 MB)")
    # If looks like base64 text, decode; else treat as raw bytes
    data = raw
    if raw.isascii():
        stripped = re.sub(r"\s+", "", raw.decode("ascii", errors="ignore"))
        if _B64_RE.match(stripped) and len(stripped) >= 8:
            try:
                data = _b64_decode(stripped)
            except HTTPException:
                data = raw
    source = _run(data, None, DecompileOptions())
    return PlainTextResponse(source, media_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------------------
# /api/* toolkit (luau-decompiler-web style)
# ---------------------------------------------------------------------------

@app.post("/api/decompile")
async def api_decompile(request: Request):
    """
    JSON {"bytecodeBase64":"..."} or {"script":"..."} or BytecodeRequest
    → JSON {"ok": true, "output": "..."}  (sabre/kynx style)
    Also accepts our BytecodeRequest {"bytecode":"..."}.
    """
    data, filename, opts = await _extract_bytes_from_request(request)
    source = _run(data, filename, opts)
    return JSONResponse(
        content={
            "ok": True,
            "output": source,
            "sha256": _sha256(data),
            "size": len(data),
            "version": VERSION,
        }
    )


@app.post("/api/disassemble")
async def api_disassemble(req: BytecodeRequest):
    data = _b64_decode(req.bytecode)
    try:
        text = disassemble(parse_bytecode(data), filename=req.filename)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Disassemble failed: {e}")
    return PlainTextResponse(text, media_type="text/plain; charset=utf-8", headers={"X-SHA256": _sha256(data)})


@app.post("/api/cfg")
async def api_cfg(req: BytecodeRequest):
    data = _b64_decode(req.bytecode)
    try:
        cfg = build_cfg(parse_bytecode(data))
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"CFG failed: {e}")
    return JSONResponse(content=cfg)


@app.post("/api/clean")
async def api_clean(req: CleanRequest):
    cleaned, stats = offline_clean(req.source)
    return JSONResponse(
        content={
            "source": cleaned,
            "mode": req.mode,
            "renamed": stats.get("renamed", 0),
            "rename_map": stats.get("rename_map", {}),
        }
    )


@app.post("/api/compile")
async def api_compile(req: CompileRequest):
    return JSONResponse(
        status_code=501,
        content={
            "ok": False,
            "error": "Compile not available in this educational build.",
            "hint": "Use luau-compile --binary script.luau > out.luauc",
            "filename": req.filename,
        },
    )


# Explicit 501 for disassemble alias if someone hits wrong path
@app.post("/disassemble")
async def disassemble_root_not_primary():
    return JSONResponse(
        status_code=501,
        content={
            "ok": False,
            "error": "Use POST /api/disassemble with JSON {\"bytecode\":\"<base64>\"}",
        },
    )


# Multipart upload for frontend
@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(raw) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="File too large")
    source = _run(raw, file.filename, DecompileOptions())
    return JSONResponse(
        content={
            "data": source,
            "meta": {
                "filename": file.filename,
                "size": len(raw),
                "sha256": _sha256(raw),
                "version": VERSION,
            },
        }
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
