[stdout cut: the last 4000 of 37194 bytes]
n(payload.source)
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
    try:
        output, build_id = await asyncio.to_thread(
            obfuscate_luau_source, payload.source, filename=payload.filename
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