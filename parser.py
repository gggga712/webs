"""
Minimal Luau bytecode parser (header + string table + basic prototype info).
Enough for educational decompilation of client-side .luauc files.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple


# Common opcodes we care about for disassembly
OPCODES = {
    0: "NOP",
    1: "BREAK",
    2: "LOADNIL",
    3: "LOADB",
    4: "LOADN",
    5: "LOADK",
    6: "MOVE",
    7: "GETGLOBAL",
    8: "SETGLOBAL",
    9: "GETUPVAL",
    10: "SETUPVAL",
    11: "CLOSEUPVALS",
    12: "GETIMPORT",
    13: "GETTABLE",
    14: "SETTABLE",
    15: "GETTABLEKS",
    16: "SETTABLEKS",
    17: "GETTABLEN",
    18: "SETTABLEN",
    19: "NEWCLOSURE",
    20: "NAMECALL",
    21: "CALL",
    22: "RETURN",
    23: "JUMP",
    24: "JUMPBACK",
    25: "JUMPIF",
    26: "JUMPIFNOT",
    27: "JUMPIFEQ",
    28: "JUMPIFLE",
    29: "JUMPIFLT",
    30: "JUMPIFNOTEQ",
    31: "JUMPIFNOTLE",
    32: "JUMPIFNOTLT",
    33: "ADD",
    34: "SUB",
    35: "MUL",
    36: "DIV",
    37: "MOD",
    38: "POW",
    39: "ADDK",
    40: "SUBK",
    41: "MULK",
    42: "DIVK",
    43: "MODK",
    44: "POWK",
    45: "AND",
    46: "OR",
    47: "ANDK",
    48: "ORK",
    49: "CONCAT",
    50: "NOT",
    51: "MINUS",
    52: "LENGTH",
    53: "NEWTABLE",
    54: "DUPTABLE",
    55: "SETLIST",
    56: "FORNPREP",
    57: "FORNLOOP",
    58: "FORGLOOP",
    59: "FORGPREP_INEXT",
    60: "FASTCALL3",
    61: "FORGPREP_NEXT",
    62: "NATIVECALL",
    63: "GETVARARGS",
    64: "DUPCLOSURE",
    65: "PREPVARARGS",
    66: "LOADKX",
    67: "JUMPX",
    68: "FASTCALL",
    69: "COVERAGE",
    70: "CAPTURE",
    71: "SUBRK",
    72: "DIVRK",
    73: "FASTCALL1",
    74: "FASTCALL2",
    75: "FASTCALL2K",
    76: "FORGPREP",
    77: "JUMPXEQKNIL",
    78: "JUMPXEQKB",
    79: "JUMPXEQKN",
    80: "JUMPXEQKS",
    81: "IDIV",
    82: "IDIVK",
}


@dataclass
class Constant:
    kind: str
    value: object


@dataclass
class LocalVariable:
    name: str
    start_pc: int
    end_pc: int
    register: int


@dataclass
class Proto:
    max_stack_size: int = 0
    num_params: int = 0
    num_upvalues: int = 0
    is_vararg: bool = False
    flags: int = 0
    type_metadata: bytes = b""
    type_info: Optional[bytes] = None
    locals: List[LocalVariable] = field(default_factory=list)
    upvalue_names: List[str] = field(default_factory=list)
    code: List[int] = field(default_factory=list)
    constants: List[Constant] = field(default_factory=list)
    child_protos: List[int] = field(default_factory=list)
    line_defined: int = 0
    debug_name: Optional[str] = None
    source: Optional[str] = None

    def __post_init__(self) -> None:
        if self.type_info is None:
            self.type_info = self.type_metadata
        else:
            self.type_metadata = self.type_info


@dataclass
class Bytecode:
    version: int
    type_version: int
    strings: List[str]
    protos: List[Proto]
    main_proto: int


class BytecodeReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def remaining(self) -> int:
        return len(self.data) - self.pos

    def read_byte(self) -> int:
        if self.pos >= len(self.data):
            raise ValueError("Unexpected end of bytecode")
        b = self.data[self.pos]
        self.pos += 1
        return b

    def read_bytes(self, n: int) -> bytes:
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise ValueError("Invalid byte length")
        if n > self.remaining():
            raise ValueError("Unexpected end of bytecode")
        chunk = self.data[self.pos : self.pos + n]
        self.pos += n
        return chunk

    def read_varint(self) -> int:
        """Read an unsigned 32-bit Luau varint (at most five 7-bit groups)."""
        result = 0
        for index in range(5):
            b = self.read_byte()
            # The fifth group can contain only the low four bits of uint32.
            if index == 4 and (b & 0xF0):
                raise ValueError("Varint overflow")
            result |= (b & 0x7F) << (index * 7)
            if not (b & 0x80):
                return result
        raise ValueError("Varint too long")

    def read_int32(self) -> int:
        return struct.unpack("<i", self.read_bytes(4))[0]

    def read_uint32(self) -> int:
        return struct.unpack("<I", self.read_bytes(4))[0]

    def read_double(self) -> float:
        return struct.unpack("<d", self.read_bytes(8))[0]


def parse_bytecode(data: bytes) -> Bytecode:
    r = BytecodeReader(data)

    version = r.read_byte()
    if version == 0:
        # Error bytecode produced by compiler
        msg = r.data[r.pos :].decode("utf-8", errors="replace")
        raise ValueError(f"Compiler error bytecode: {msg}")

    if version < 3 or version > 14:
        raise ValueError(f"Unsupported Luau bytecode version: {version}")

    type_version = 0
    if version >= 4:
        type_version = r.read_byte()

    # String table
    string_count = r.read_varint()
    strings: List[str] = []
    for _ in range(string_count):
        length = r.read_varint()
        if length == 0:
            strings.append("")
        else:
            raw = r.read_bytes(length)
            try:
                strings.append(raw.decode("utf-8"))
            except UnicodeDecodeError:
                strings.append(raw.decode("utf-8", errors="replace"))

    def get_string(idx: int) -> Optional[str]:
        if idx == 0:
            return None
        if 1 <= idx <= len(strings):
            return strings[idx - 1]
        return f"<invalid string #{idx}>"

    # Userdata type mappings (v4+)
    if version >= 4:
        while True:
            index = r.read_byte()
            if index == 0:
                break
            _ = r.read_varint()  # name string id (skip)

    # Prototypes
    proto_count = r.read_varint()
    protos: List[Proto] = []

    for _ in range(proto_count):
        p = Proto()
        p.max_stack_size = r.read_byte()
        p.num_params = r.read_byte()
        p.num_upvalues = r.read_byte()
        p.is_vararg = r.read_byte() != 0

        if version >= 4:
            p.flags = r.read_byte()
            type_size = r.read_varint()
            if type_size:
                p.type_metadata = r.read_bytes(type_size)
                p.type_info = p.type_metadata

        # Code
        code_size = r.read_varint()
        p.code = [r.read_uint32() for _ in range(code_size)]

        # Constants
        const_count = r.read_varint()
        for _ in range(const_count):
            kind = r.read_byte()
            if kind == 0:  # NIL
                p.constants.append(Constant("nil", None))
            elif kind == 1:  # BOOLEAN
                p.constants.append(Constant("boolean", r.read_byte() != 0))
            elif kind == 2:  # NUMBER
                p.constants.append(Constant("number", r.read_double()))
            elif kind == 3:  # STRING
                idx = r.read_varint()
                p.constants.append(Constant("string", get_string(idx)))
            elif kind == 4:  # IMPORT
                # 32-bit import id
                imp = r.read_uint32()
                p.constants.append(Constant("import", imp))
            elif kind == 5:  # TABLE
                # shape: list of keys
                length = r.read_varint()
                keys = [r.read_varint() for _ in range(length)]
                p.constants.append(Constant("table", keys))
            elif kind == 6:  # CLOSURE
                proto_id = r.read_varint()
                p.constants.append(Constant("closure", proto_id))
            elif kind == 7:  # VECTOR
                x = r.read_double()
                y = r.read_double()
                z = r.read_double()
                w = r.read_double()
                p.constants.append(Constant("vector", (x, y, z, w)))
            else:
                # Constant payloads are type-specific. Continuing without knowing
                # their layout would desynchronize the reader and corrupt all
                # following prototypes, so fail explicitly instead.
                raise ValueError(f"Unsupported Luau constant type {kind} in prototype {_}")

        # Child protos
        child_count = r.read_varint()
        p.child_protos = [r.read_varint() for _ in range(child_count)]

        # Debug info
        p.line_defined = r.read_varint()
        debug_name_id = r.read_varint()
        p.debug_name = get_string(debug_name_id)

        # Line info
        lineinfo_size = r.read_varint()
        if lineinfo_size:
            r.read_bytes(lineinfo_size)  # skip

        # Debug info (locals / upvalues)
        debug_size = r.read_varint()
        if debug_size:
            debug_reader = BytecodeReader(r.read_bytes(debug_size))
            local_count = debug_reader.read_varint()
            for local_index in range(local_count):
                local_name = get_string(debug_reader.read_varint()) or f"local_{local_index}"
                start_pc = debug_reader.read_varint()
                end_pc = debug_reader.read_varint()
                register = debug_reader.read_byte()
                p.locals.append(LocalVariable(local_name, start_pc, end_pc, register))
            upvalue_count = debug_reader.read_varint()
            p.upvalue_names = [
                get_string(debug_reader.read_varint()) or f"upvalue_{index}"
                for index in range(upvalue_count)
            ]
            if debug_reader.remaining():
                debug_reader.read_bytes(debug_reader.remaining())

        protos.append(p)

    main_proto = r.read_varint()
    if not protos:
        raise ValueError("Bytecode contains no prototypes")
    if main_proto >= len(protos):
        raise ValueError(f"Main prototype index {main_proto} is out of range")
    for proto_index, proto in enumerate(protos):
        for child_index in proto.child_protos:
            if child_index >= len(protos):
                raise ValueError(
                    f"Child prototype index {child_index} in prototype {proto_index} is out of range"
                )

    return Bytecode(
        version=version,
        type_version=type_version,
        strings=strings,
        protos=protos,
        main_proto=main_proto,
    )


def disassemble(bc: "Bytecode", filename: Optional[str] = None) -> str:
    """Produce a human-readable disassembly."""
    lines: List[str] = []
    header = f"-- Luau bytecode v{bc.version} (type v{bc.type_version})"
    if filename:
        header += f"  |  {filename}"
    lines.append(header)
    lines.append(f"-- strings: {len(bc.strings)}   protos: {len(bc.protos)}   main: {bc.main_proto}")
    lines.append("")

    if bc.strings:
        lines.append("-- === String Table ===")
        for i, s in enumerate(bc.strings, 1):
            preview = repr(s) if len(s) < 80 else repr(s[:77]) + "..."
            lines.append(f"--  [{i}] {preview}")
        lines.append("")

    for pi, proto in enumerate(bc.protos):
        name = proto.debug_name or f"proto_{pi}"
        lines.append(f"-- === Function {pi}: {name} ===")
        lines.append(
            f"-- params={proto.num_params}  stack={proto.max_stack_size}  "
            f"upvalues={proto.num_upvalues}  vararg={proto.is_vararg}  line={proto.line_defined}"
        )

        if proto.constants:
            lines.append("-- constants:")
            for ci, c in enumerate(proto.constants):
                if c.kind == "string":
                    val = repr(c.value)
                elif c.kind == "import":
                    val = f"0x{c.value:08x}"
                else:
                    val = repr(c.value)
                lines.append(f"--   [{ci}] {c.kind}: {val}")

        lines.append("")
        i = 0
        while i < len(proto.code):
            insn = proto.code[i]
            op = insn & 0xFF
            a = (insn >> 8) & 0xFF
            b = (insn >> 16) & 0xFF
            c = (insn >> 24) & 0xFF
            name = OPCODES.get(op, f"OP_{op}")

            # Most AUX-carrying opcodes
            if name in ("GETIMPORT", "GETTABLEKS", "SETTABLEKS", "NAMECALL", "NEWCLOSURE", "DUPCLOSURE") and i + 1 < len(proto.code):
                aux = proto.code[i + 1]
                lines.append(f"{i:4d}  {name:<14} A={a:<3} B={b:<3} C={c:<3}  ; aux={aux}")
                i += 2
                continue

            lines.append(f"{i:4d}  {name:<14} A={a:<3} B={b:<3} C={c}")
            i += 1

        lines.append("")

    return "\n".join(lines)


def build_cfg(bc: "Bytecode") -> dict:
    """Build a conservative basic-block CFG for every prototype."""
    jump_ops = {
        "JUMP", "JUMPBACK", "JUMPIF", "JUMPIFNOT",
        "JUMPIFEQ", "JUMPIFLE", "JUMPIFLT",
        "JUMPIFNOTEQ", "JUMPIFNOTLE", "JUMPIFNOTLT",
        "FORNPREP", "FORNLOOP", "FORGLOOP", "FORGPREP",
        "JUMPX", "JUMPXEQKNIL", "JUMPXEQKB", "JUMPXEQKN", "JUMPXEQKS",
    }
    result = {"version": bc.version, "protos": []}

    for pi, proto in enumerate(bc.protos):
        code = proto.code
        name = proto.debug_name or f"proto_{pi}"
        leaders = {0} if code else set()

        for i, insn in enumerate(code):
            op_name = OPCODES.get(insn & 0xFF, "")
            if op_name not in jump_ops:
                continue
            displacement = (insn >> 16) & 0xFFFF
            if displacement >= 0x8000:
                displacement -= 0x10000
            target = i + 1 + displacement
            if 0 <= target < len(code):
                leaders.add(target)
            # The instruction after a branch starts a new block only if it exists.
            if i + 1 < len(code):
                leaders.add(i + 1)

        starts = sorted(x for x in leaders if 0 <= x < len(code))
        blocks = []
        for bi, block_start in enumerate(starts):
            block_end = starts[bi + 1] - 1 if bi + 1 < len(starts) else len(code) - 1
            if block_end >= block_start:
                blocks.append({"id": len(blocks), "start": block_start, "end": block_end})

        edges = []
        for bi, block in enumerate(blocks):
            last = code[block["end"]]
            op_name = OPCODES.get(last & 0xFF, "")
            if op_name in jump_ops:
                displacement = (last >> 16) & 0xFFFF
                if displacement >= 0x8000:
                    displacement -= 0x10000
                target = block["end"] + 1 + displacement
                for target_block in blocks:
                    if target_block["start"] <= target <= target_block["end"]:
                        conditional_ops = {
                            "JUMPIF", "JUMPIFNOT", "JUMPIFEQ", "JUMPIFLE",
                            "JUMPIFLT", "JUMPIFNOTEQ", "JUMPIFNOTLE",
                            "JUMPIFNOTLT", "JUMPXEQKNIL", "JUMPXEQKB",
                            "JUMPXEQKN", "JUMPXEQKS",
                        }
                        edge_type = "branch" if op_name in conditional_ops else "jump"
                        edges.append({"from": bi, "to": target_block["id"], "type": edge_type})
                        break
            if bi + 1 < len(blocks):
                edges.append({"from": bi, "to": bi + 1, "type": "fallthrough"})

        result["protos"].append({
            "id": pi,
            "name": name,
            "num_instructions": len(code),
            "blocks": blocks,
            "edges": edges,
        })

    return result


def _try_source(bc: "Bytecode") -> str:
    """Best-effort approximate Luau source from constants + simple patterns."""
    lines: List[str] = []
    lines.append("-- Approximate source recovery (educational)")
    lines.append("")

    # Emit string table as comments for reference
    if bc.strings:
        lines.append("-- Strings used by the script:")
        for i, s in enumerate(bc.strings, 1):
            if s and len(s) < 60 and s.isprintable():
                lines.append(f"--   [{i}] {s!r}")
        lines.append("")

    for pi, proto in enumerate(bc.protos):
        name = proto.debug_name or (f"func_{pi}" if pi != bc.main_proto else "main")
        params = ", ".join(f"arg{i}" for i in range(proto.num_params))
        if proto.is_vararg:
            params = (params + ", ...") if params else "..."

        if pi == bc.main_proto:
            lines.append(f"-- main chunk")
        else:
            lines.append(f"local function {name}({params})")

        # Very rough reconstruction from constants + a few opcodes
        indent = "    " if pi != bc.main_proto else ""
        seen_print = False
        for ci, c in enumerate(proto.constants):
            if c.kind == "string" and c.value:
                # Heuristic: if we saw GETIMPORT/CALL patterns we just show strings
                lines.append(f"{indent}-- const[{ci}] = {c.value!r}")
            elif c.kind == "number":
                lines.append(f"{indent}-- const[{ci}] = {c.value}")
            elif c.kind == "import":
                lines.append(f"{indent}-- import[{ci}] = 0x{c.value:08x}")

        # Scan for very common patterns: LOADK + CALL (print)
        i = 0
        while i < len(proto.code):
            insn = proto.code[i]
            op = insn & 0xFF
            a = (insn >> 8) & 0xFF
            name_op = OPCODES.get(op, "")
            if name_op == "LOADK" and a < len(proto.constants):
                c = proto.constants[a]
                if c.kind == "string" and c.value in ("print", "warn", "error"):
                    # look ahead for CALL
                    pass
            if name_op == "RETURN":
                lines.append(f"{indent}return")
            i += 1

        if pi != bc.main_proto:
            lines.append("end")
            lines.append("")

    if len(lines) < 6:
        # fallback – just say we only have disassembly
        lines.append("-- (no high-level patterns recovered, see disassembly below)")
        lines.append("")

    return "\n".join(lines)


def build_ssa(bc: "Bytecode", renaming: str = "INFER") -> dict:
    """Build conservative per-instruction register SSA where effects are known.

    This is deliberately not complete control-flow SSA: values at joins are
    not phi-merged, and instructions with dynamic register effects are marked
    unknown rather than guessed.
    """
    protos = []
    for proto_index, proto in enumerate(bc.protos):
        versions: dict[int, int] = {}
        instructions = []
        debug_name = proto.debug_name or f"proto_{proto_index}"
        for pc, word in enumerate(proto.code):
            opcode = word & 0xFF
            a, b, c = (word >> 8) & 0xFF, (word >> 16) & 0xFF, (word >> 24) & 0xFF
            opname = OPCODES.get(opcode, f"OP_{opcode}")
            uses: list[dict[str, int]] = []
            definition = None
            status = "known"
            dest = None
            if opname == "MOVE":
                uses = [{"register": b, "version": versions.get(b, 0)}]
                dest = a
            elif opname in {"LOADNIL", "LOADB", "LOADN", "LOADK", "GETGLOBAL",
                            "GETUPVAL", "GETIMPORT", "NEWTABLE", "DUPTABLE",
                            "NOT", "MINUS", "LENGTH"}:
                dest = a
            elif opname in {"GETTABLE", "GETTABLEKS", "GETTABLEN", "NAMECALL"}:
                uses = [{"register": b, "version": versions.get(b, 0)}]
                dest = a
            elif opname in {"ADD", "SUB", "MUL", "DIV", "MOD", "POW", "AND",
                            "OR", "CONCAT", "IDIV", "SUBRK", "DIVRK"}:
                uses = [
                    {"register": b, "version": versions.get(b, 0)},
                    {"register": c, "version": versions.get(c, 0)},
                ]
                dest = a
            elif opname in {"ADDK", "SUBK", "MULK", "DIVK", "MODK", "POWK",
                            "ANDK", "ORK", "IDIVK"}:
                uses = [{"register": b, "version": versions.get(b, 0)}]
                dest = a
            elif opname in {"CALL", "FORGLOOP", "NATIVECALL", "SETLIST", "GETVARARGS"}:
                status = "unknown-effects"
            elif opname in {"SETGLOBAL", "SETUPVAL", "CLOSEUPVALS", "SETTABLE",
                            "SETTABLEKS", "SETTABLEN", "RETURN", "JUMP", "JUMPBACK",
                            "JUMPIF", "JUMPIFNOT"}:
                if opname in {"RETURN", "JUMPIF", "JUMPIFNOT"}:
                    uses = [{"register": a, "version": versions.get(a, 0)}]
            else:
                status = "unknown-effects"

            if dest is not None:
                version = versions.get(dest, 0) + 1
                versions[dest] = version
                local = next((item for item in proto.locals
                              if item.register == dest and item.start_pc <= pc <= item.end_pc), None)
                base_name = local.name if local and renaming.upper() == "INFER" else f"r{dest}"
                definition = {"register": dest, "version": version, "name": f"{base_name}_{version}"}
            instructions.append({
                "pc": pc, "opcode": opname, "uses": uses,
                "definition": definition, "status": status,
            })
        protos.append({
            "id": proto_index, "name": debug_name, "instructions": instructions,
            "complete": False,
            "reason": "Conservative local register SSA; control-flow joins and dynamic effects are not phi-resolved.",
        })
    return {
        "available": True, "complete": False, "mode": "conservative-register-ssa",
        "renaming": renaming, "prototype_count": len(bc.protos), "protos": protos,
    }


def type_metadata_report(bc: "Bytecode") -> dict:
    """Report retained annotation payloads without claiming schema decoding."""
    protos = []
    for index, proto in enumerate(bc.protos):
        raw = proto.type_info if proto.type_info is not None else proto.type_metadata
        raw = raw or b""
        protos.append({"id": index, "bytes": len(raw), "hex": raw.hex()})
    return {
        "available": any(item["bytes"] for item in protos),
        "decoded": False,
        "protos": protos,
        "prototypes": protos,
        "reason": "Type annotation bytes are preserved verbatim; parameterTypeAnnotations schema decoding is not implemented.",
    }


def decompile(
    data: bytes,
    filename: Optional[str] = None,
    options: Any = None,
) -> str:
    """Emit retained debug metadata for metadata-only fixtures.

    Real bytecode source recovery remains the responsibility of a native
    decompiler. This function never invents executable source from constants.
    """
    bc = parse_bytecode(data)
    opts = options if isinstance(options, dict) else {}
    include_line = opts.get("lineDefinedComment", True)
    include_upvalues = opts.get("upvalueComment", True)
    inline_upvalues = opts.get("upvalueCommentInline", False)
    lines = [f"-- Luau bytecode v{bc.version} (type v{bc.type_version})"]
    if any(proto.code for proto in bc.protos):
        raise RuntimeError(
            "Python fallback can parse and disassemble Luau bytecode but cannot reconstruct source. "
            "Install the JTE or Pumbaa native Luau decompiler for source recovery."
        )
    for index, proto in enumerate(bc.protos):
        name = proto.debug_name or f"proto_{index}"
        if include_line and proto.line_defined:
            lines.append(f"-- {name}: defined at source line {proto.line_defined}")
        if include_upvalues and proto.upvalue_names:
            if inline_upvalues:
                lines.append(f"-- {name}: upvalues [{', '.join(proto.upvalue_names)}]")
            else:
                lines.append(f"-- {name} captured upvalues:")
                lines.extend(f"--   {upvalue}" for upvalue in proto.upvalue_names)
        for local in proto.locals:
            lines.append(f"-- {local.name}: register {local.register}, pc {local.start_pc}..{local.end_pc}")
    return "\n".join(lines) + "\n"
