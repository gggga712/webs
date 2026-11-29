import parser


def sample_bytecode():
    proto = parser.Proto(
        max_stack_size=2,
        num_params=1,
        num_upvalues=2,
        line_defined=17,
        debug_name="worker",
        locals=[parser.LocalVariable("input", 0, 4, 0)],
        upvalue_names=["shared", "config"],
    )
    return parser.Bytecode(
        version=6,
        type_version=3,
        strings=[],
        protos=[proto],
        main_proto=0,
    )


def test_decompile_emits_debug_metadata_by_default(monkeypatch):
    monkeypatch.setattr(parser, "parse_bytecode", lambda _data: sample_bytecode())
    output = parser.decompile(b"fixture")
    assert "worker: defined at source line 17" in output
    assert "worker captured upvalues:" in output
    assert "--   shared" in output
    assert "input: register 0, pc 0..4" in output


def test_decompile_can_disable_debug_metadata(monkeypatch):
    monkeypatch.setattr(parser, "parse_bytecode", lambda _data: sample_bytecode())
    output = parser.decompile(
        b"fixture",
        options={"lineDefinedComment": False, "upvalueComment": False},
    )
    assert "DEBUG METADATA" not in output
    assert "defined at source line" not in output
    assert "captured upvalues" not in output


def test_decompile_supports_inline_upvalue_comments(monkeypatch):
    monkeypatch.setattr(parser, "parse_bytecode", lambda _data: sample_bytecode())
    output = parser.decompile(
        b"fixture",
        options={"lineDefinedComment": False, "upvalueComment": True, "upvalueCommentInline": True},
    )
    assert "worker: upvalues [shared, config]" in output
    assert "worker captured upvalues:" not in output
