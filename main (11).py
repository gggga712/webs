"""
Luau Decompiler Web – FastAPI backend
Educational Roblox Luau bytecode toolkit + offline cleaner.
Strengthened Pydantic v2 validation (field/model validators + JSON Schema constraints).
"""

from __future__ import annotations

import base64
import hashlib
import re
from typing import Any, Dict, List, Literal, Optional

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
import time
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from parser import decompile, parse_bytecode, disassemble, build_cfg
from cleaner import offline_clean

app = FastAPI(
    title="Luau Decompiler Web",
    description="Educational Roblox Luau bytecode toolkit (parser / disassembler / decompiler / cleaner)",
    version="0.3.1",
)

class TimingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Process-Time"] = f"{time.perf_counter() - start:.4f}s"
        return response


# Order: last added runs first on request.
app.add_middleware(TimingMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    max_age=600,
)

# Base64url / standard base64 (optional padding)
_B64_RE = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")


# ---------------------------------------------------------------------------
# Pydantic models — strengthened validation
# ---------------------------------------------------------------------------

class DecompileOptions(BaseModel):
    """
    Output formatting flags.
    JSON Schema: all properties are booleans with defaults.
    """
    model_config = ConfigDict(
        extra="forbid",  # reject unknown keys
        json_schema_extra={
            "examples": [
                {
                    "offlineClean": True,
                    "showFunctionInfo": True,
                    "useConst": False,
                }
            ]
        },
    )

    transformCompoundAssignments: bool = Field(default=True, description="Collapse x = x + 1 → x += 1")
    virtualizeContinues: bool = Field(default=True, description="Recover continue keyword")
    showFunctionInfo: bool = Field(default=True, description="Append line/name comments on functions")
    upvalueComments: bool = Field(default=True, description="Comment captured upvalues")
    forNumericSugaring: bool = Field(default=False, description="Keep explicit step=1 in numeric for")
    genericForSugaring: bool = Field(default=False, description="Keep nil state/control in generic for")
    collapseGuardClauses: bool = Field(default=True, description="if not x then return end on one line")
    expandWhileCondition: bool = Field(default=False, description="Keep guard as break inside while true")
    inlineEmptyFunctions: bool = Field(default=True, description="function() end on one line")
    emitUtf: bool = Field(default=True, description="Print high bytes as UTF-8 text")
    useConst: bool = Field(default=False, description="Emit Luau const where safe")
    stringInterpolation: bool = Field(default=True, description="Rewrite :format to backtick strings")
    typeAnnotations: bool = Field(default=True, description="Add inferred type annotations")
    inlineThroughBlock: bool = Field(default=False, description="Aggressive cross-block inlining")
    offlineClean: bool = Field(default=True, description="Run offline renamer after decompile")


class BytecodeRequest(BaseModel):
    """
    Base64-encoded Luau bytecode chunk.
    JSON Schema constraints: bytecode minLength, pattern-like check via validator.
    """
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "bytecode": "BgECAXB...",
                    "filename": "script.luau",
                    "options": {"offlineClean": True},
                }
            ]
        },
    )

    bytecode: str = Field(
        ...,
        min_length=4,
        max_length=24_000_000,  # ~18MB base64 ≈ 16MB binary
        description="Base64-encoded Luau bytecode",
        json_schema_extra={"examples": ["BgEC..."]},
    )
    filename: Optional[str] = Field(
        default=None,
        max_length=255,
        pattern=r"^[\w.\- ()\[\]]+$",
        description="Optional display name",
    )
    options: Optional[DecompileOptions] = None

    @field_validator("bytecode")
    @classmethod
    def validate_base64_shape(cls, v: str) -> str:
        v = v.strip().replace("\n", "").replace("\r", "")
        if not _B64_RE.match(v):
            raise ValueError(
                "bytecode must be standard or URL-safe base64 (A–Z a–z 0–9 + / - _ and optional = padding)"
            )
        # Quick length check: base64 length should be multiple of 4 after padding idea
        # (we allow missing padding; decoder adds it later)
        if len(v) < 4:
            raise ValueError("bytecode too short to be valid base64")
        return v

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip()
        if not v:
            return None
        # block path traversal
        if ".." in v or "/" in v or "\\" in v:
            raise ValueError("filename must not contain path separators or '..'")
        return v


class CleanRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "source": "local v1 = game:GetService(\"Players\")\nlocal v2 = v1.LocalPlayer",
                    "mode": "offline",
                }
            ]
        },
    )

    source: str = Field(
        ...,
        min_length=1,
        max_length=5_000_000,
        description="Already decompiled Luau source",
    )
    mode: Literal["offline"] = Field(
        default="offline",
        description="Only offline heuristics are implemented",
    )

    @field_validator("source")
    @classmethod
    def source_not_whitespace_only(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("source must not be empty or whitespace-only")
        return v


class CompileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source: str = Field(..., min_length=1, max_length=2_000_000)
    filename: Optional[str] = Field(default="script.luau", max_length=255)

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return "script.luau"
        v = v.strip()
        if not v:
            return "script.luau"
        if ".." in v or "/" in v or "\\" in v:
            raise ValueError("filename must not contain path separators or '..'")
        return v


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _decode_bytecode(b64: str) -> bytes:
    try:
        b64 = b64.strip().replace("-", "+").replace("_", "/")
        padding = 4 - (len(b64) % 4)
        if padding != 4:
            b64 += "=" * padding
        data = base64.b64decode(b64, validate=True)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid base64 bytecode: {e}")
    if not data:
        raise HTTPException(status_code=400, detail="Decoded bytecode is empty")
    return data


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
async def root():
    return {
        "service": "Luau Decompiler Web",
        "version": "0.3.1",
        "endpoints": {
            "POST /api/decompile": "base64 bytecode → disassembly (+ offline clean)",
            "POST /api/disassemble": "base64 bytecode → pure opcodes",
            "POST /api/cfg": "base64 bytecode → control-flow graph",
            "POST /api/clean": "source text → offline renamed version",
            "POST /api/compile": "Luau source → bytecode (stub)",
            "POST /decompile": "legacy multipart upload",
        },
        "validation": "Pydantic v2 field/model validators + JSON Schema constraints (extra=forbid)",
        "docs": "/docs",
    }


@app.post("/api/decompile")
async def api_decompile(req: BytecodeRequest):
    data = _decode_bytecode(req.bytecode)
    if len(data) > 16 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Bytecode too large (max 16 MB)")

    opts = req.options or DecompileOptions()

    try:
        text = decompile(data, filename=req.filename, options=opts)
        if opts.offlineClean:
            text, _stats = offline_clean(text)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Decompile error: {e}")

    return PlainTextResponse(
        content=text,
        media_type="text/plain; charset=utf-8",
        headers={"X-SHA256": _sha256(data)},
    )


@app.post("/api/disassemble")
async def api_disassemble(req: BytecodeRequest):
    data = _decode_bytecode(req.bytecode)
    try:
        text = disassemble(parse_bytecode(data), filename=req.filename)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Disassemble error: {e}")
    return PlainTextResponse(content=text, media_type="text/plain; charset=utf-8")


@app.post("/api/cfg")
async def api_cfg(req: BytecodeRequest):
    data = _decode_bytecode(req.bytecode)
    try:
        cfg = build_cfg(parse_bytecode(data))
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"CFG error: {e}")
    return JSONResponse(content=cfg)


@app.post("/api/clean")
async def api_clean(req: CleanRequest):
    cleaned, stats = offline_clean(req.source)
    return JSONResponse(
        content={
            "source": cleaned,
            "mode": req.mode,
            "renamed": stats.get("renamed", 0),
            "comments_added": stats.get("comments_added", 0),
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
            "hint": "Use official luau-compile --binary script.luau > out.luauc",
            "filename": req.filename,
        },
    )


@app.post("/decompile")
async def decompile_multipart(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")
    # light filename safety
    if ".." in file.filename or file.filename.startswith(("/", "\\")):
        raise HTTPException(status_code=400, detail="Invalid filename")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(data) > 16 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (max 16 MB)")

    try:
        text = decompile(data, filename=file.filename)
        text, stats = offline_clean(text)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Parse error: {e}")

    return JSONResponse(
        content={
            "filename": file.filename,
            "size": len(data),
            "sha256": _sha256(data),
            "code": text,
            "cleaner": stats,
        }
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
