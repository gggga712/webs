import parser


def make_instruction(opcode, a=0, b=0, c=0):
    return opcode | (a << 8) | (b << 16) | (c << 24)


def test_cfg_has_branch_and_fallthrough_edges():
    # LOADB; JUMPIF; RETURN; RETURN
    proto = parser.Proto(code=[
        make_instruction(3, 0, 1, 0),
        make_instruction(25, 0, 1, 0),
        make_instruction(22),
        make_instruction(22),
    ])
    cfg = parser.build_cfg(parser.Bytecode(6, 3, [], [proto], 0))
    blocks = cfg["protos"][0]["blocks"]
    edges = cfg["protos"][0]["edges"]
    assert len(blocks) >= 2
    assert any(edge["type"] == "branch" for edge in edges)
    assert any(edge["type"] == "fallthrough" for edge in edges)


def test_conservative_ssa_tracks_supported_register_definitions():
    proto = parser.Proto(code=[
        make_instruction(4, 0),       # LOADN R0
        make_instruction(6, 1, 0),    # MOVE R1, R0
        make_instruction(6, 0, 1),    # MOVE R0, R1
        make_instruction(21),         # CALL: effects intentionally unknown
    ])
    result = parser.build_ssa(parser.Bytecode(6, 3, [], [proto], 0))
    rows = result["protos"][0]["instructions"]
    assert rows[0]["definition"]["name"] == "r0_1"
    assert rows[1]["uses"] == [{"register": 0, "version": 1}]
    assert rows[2]["definition"]["name"] == "r0_2"
    assert rows[3]["status"] == "unknown-effects"


def test_infer_ssa_uses_debug_local_names_when_available():
    proto = parser.Proto(
        code=[make_instruction(4, 2)],
        locals=[parser.LocalVariable("count", 0, 3, 2)],
    )
    result = parser.build_ssa(parser.Bytecode(6, 3, [], [proto], 0), "INFER")
    assert result["protos"][0]["instructions"][0]["definition"]["name"] == "count_1"


def test_type_metadata_is_preserved_and_reported_as_opaque():
    proto = parser.Proto(type_info=b"\x01\x02\x03")
    report = parser.type_metadata_report(parser.Bytecode(6, 3, [], [proto], 0))
    assert report["protos"][0]["hex"] == "010203"
    assert report["decoded"] is False


def test_varint_rejects_more_than_five_bytes():
    reader = parser.BytecodeReader(bytes([0x80, 0x80, 0x80, 0x80, 0x80, 0x00]))
    try:
        reader.read_varint()
    except ValueError as exc:
        assert "Varint" in str(exc)
    else:
        raise AssertionError("overflowing varint was accepted")


def test_read_bytes_rejects_negative_length():
    reader = parser.BytecodeReader(b"abc")
    try:
        reader.read_bytes(-1)
    except ValueError as exc:
        assert "length" in str(exc)
    else:
        raise AssertionError("negative length was accepted")


def test_aux_words_are_attached_and_never_decoded_as_opcodes():
    # GETIMPORT R0, AUX word whose low byte resembles JUMPIF; RETURN
    aux_word = make_instruction(25, 0, 0, 0)
    proto = parser.Proto(code=[
        make_instruction(12, 0), aux_word,
        make_instruction(22),
    ])
    decoded = parser.decode_instruction_words(proto.code)
    assert [(item.pc, item.name, item.aux) for item in decoded] == [
        (0, "GETIMPORT", aux_word),
        (2, "RETURN", None),
    ]
    listing = parser.disassemble(parser.Bytecode(6, 3, [], [proto], 0))
    assert "AUX=0x" in listing
    assert "   1  JUMPIF" not in listing


def test_cfg_uses_word_pcs_and_skips_aux_payloads():
    # GETIMPORT (2 words); JUMPIF at pc 2 -> pc 4; RETURN at pc 3/4.
    proto = parser.Proto(code=[
        make_instruction(12, 0), make_instruction(23, 0, 0, 0),
        make_instruction(25, 0, 1, 0),
        make_instruction(22),
        make_instruction(22),
    ])
    cfg = parser.build_cfg(parser.Bytecode(6, 3, [], [proto], 0))
    blocks = cfg["protos"][0]["blocks"]
    edges = cfg["protos"][0]["edges"]
    assert all(block["start"] != 1 for block in blocks)
    assert any(edge["type"] == "branch" for edge in edges)
    assert any(edge["type"] == "fallthrough" for edge in edges)


def test_ssa_records_aux_and_namecall_implicit_receiver_definition():
    proto = parser.Proto(code=[
        make_instruction(20, 2, 0, 0), make_instruction(3, 0, 0, 0),
        make_instruction(21, 2, 3, 2),
    ])
    rows = parser.build_ssa(parser.Bytecode(6, 3, [], [proto], 0))["protos"][0]["instructions"]
    assert rows[0]["opcode"] == "NAMECALL"
    assert rows[0]["size"] == 2
    assert [item["register"] for item in rows[0]["definitions"]] == [2, 3]
    assert rows[1]["pc"] == 2
    assert rows[1]["opcode"] == "CALL"
    assert rows[1]["uses"] == [
        {"register": 2, "version": 1},
        {"register": 3, "version": 1},
        {"register": 4, "version": 0},
    ]


def test_aux_decoder_rejects_truncated_instruction():
    proto = parser.Proto(code=[make_instruction(12)])
    try:
        parser.decode_instruction_words(proto.code)
    except ValueError as exc:
        assert "Missing AUX" in str(exc)
    else:
        raise AssertionError("truncated AUX instruction was accepted")
