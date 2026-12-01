[stdout cut: the last 4000 of 15159 bytes]
nkeypatch):
    captured = {}
    payload = bytes([14, 0x00, 0xFF, 0x81, 0x7F, 0x0A])

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- raw binary accepted"

    monkeypatch.setattr(main, "hybrid_luau_decompile", fake_decompile)
    response = client.post(
        "/luau/decompile",
        content=payload,
        headers={
            "content-type": "application/octet-stream",
            "x-xynx-bytecode-length": str(len(payload)),
        },
    )
    assert response.status_code == 200
    assert response.text == "-- raw binary accepted"
    assert captured["data"] == payload


def test_luau_base64_transport_decodes_to_identical_bytes(monkeypatch):
    captured = {}
    payload = bytes([14, 0x00, 0xFF, 0x81, 0x7F, 0x0A])

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- base64 accepted"

    monkeypatch.setattr(main, "hybrid_luau_decompile", fake_decompile)
    response = client.post(
        "/luau/decompile",
        content=base64.b64encode(payload),
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 200
    assert response.text == "-- base64 accepted"
    assert captured["data"] == payload


def test_luau_raw_binary_transport_rejects_wrong_declared_length():
    payload = bytes([14, 0x00, 0xFF, 0x81, 0x7F])
    response = client.post(
        "/luau/decompile",
        content=payload,
        headers={
            "content-type": "application/octet-stream",
            "x-xynx-bytecode-length": str(len(payload) + 1),
        },
    )
    assert response.status_code == 400
    assert "Byte length mismatch" in response.json()["detail"]


def test_api_accepts_luau_bytecode_version_14(monkeypatch):
    captured = {}
    payload = bytes([14, 0x00, 0xFF, 0x81, 0x7F, 0x0A])

    def fake_decompile(data, filename=None, options=None):
        captured["data"] = data
        return "-- v14 accepted"

    monkeypatch.setattr(main, "hybrid_luau_decompile", fake_decompile)
    response = client.post(
        "/api/decompile",
        content=payload,
        headers={"content-type": "application/octet-stream"},
    )
    assert response.status_code == 200
    assert response.json()["data"] == "-- v14 accepted"
    assert captured["data"] == payload


def test_auto_detects_real_lua54_and_luajit_bytecode(tmp_path):
    import subprocess

    lua_source = tmp_path / "sample.lua"
    lua_source.write_text("return 42", encoding="utf-8")
    lua54 = subprocess.run(["luac5.4", "-o", "-", str(lua_source)], check=True, capture_output=True).stdout
    luajit = subprocess.run(["luajit", "-b", str(lua_source), "-"], check=True, capture_output=True).stdout
    assert main._effective_dialect(lua54, "auto") == "lua54"
    assert main._effective_dialect(luajit, "auto") == "luajit"


def test_explicit_dialect_rejects_mismatched_real_bytecode(tmp_path):
    import subprocess

    lua_source = tmp_path / "sample.lua"
    lua_source.write_text("return 42", encoding="utf-8")
    lua54 = subprocess.run(["luac5.4", "-o", "-", str(lua_source)], check=True, capture_output=True).stdout
    with pytest.raises(HTTPException) as error:
        main._effective_dialect(lua54, "luau")
    assert error.value.status_code == 422
    assert "Bytecode type mismatch" in str(error.value.detail)


def test_luau_version_gate_accepts_every_advertised_version():
    for version in range(3, 15):
        main._validate_luau_bytecode_version(bytes([version, 0]))


def test_luau_version_gate_rejects_out_of_range_versions():
    for version in (0, 1, 2, 15, 255):
        with pytest.raises(HTTPException) as error:
            main._validate_luau_bytecode_version(bytes([version, 0]))
        assert error.value.status_code == 422


def test_luau_version_gate_rejects_empty_bytecode():
    with pytest.raises(HTTPException) as error:
        main._validate_luau_bytecode_version(b"")
    assert error.value.status_code == 422