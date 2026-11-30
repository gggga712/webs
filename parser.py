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
    name: Optional[str]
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
    code: List[int] = field(default_factory=list)
    constants: List[Constant] = field(default_factory=list)
    child_protos: List[int] = field(default_factory=list)
    line_defined: int = 0
    debug_name: Optional[str] = None
    source: Optional[str] = None
    type_info: bytes = b""
    locals: List[LocalVariable] = field(default_factory=list)
    upvalue_names: List[Optional[str]] = field(default_factory=list)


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
        if not isinstance(n, int) or n < 0:
            raise ValueError("Invalid bytecode length")
        if self.pos + n > len(self.data):
            raise ValueError("Unexpected end of bytecode")
        chunk = self.data[self.pos : self.pos + n]
        self.pos += n
        return chunk

    def read_varint(self) -> int:
        """Read a bounded unsigned 32-bit Luau varint."""
        result = 0
        for index in range(5):
            byte = self.read_byte()
            if index == 4 and (byte & 0xF0):
                raise ValueError("Varint exceeds 32-bit range")
            result |= (byte & 0x7F) << (index * 7)
            if not (byte & 0x80):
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
        # Readable Luau source is sometimes accidentally sent to this bytecode API.
        # For example, "return ..." begins with ASCII 114, not a Luau bytecode header.
        sample = data[:256].lstrip(bytes((0xEF, 0xBB, 0xBF, 0x00, 0x09, 0x0A, 0x0D, 0x20)))
        try:
            text_sample = sample.decode("utf-8")
        except UnicodeDecodeError:
            text_sample = ""
        source_prefixes = ("--", "local ", "local\\t", "return ", "return\\t", "function ", "if ", "for ", "while ", "repeat", "do\\n")
        if text_sample and (text_sample.startswith(source_prefixes) or (text_sample[0].isalpha() and any(token in text_sample[:160] for token in ("=", "(", ")", "game.", "script.", "print")))):
            raise ValueError("Input looks like Luau source text, not compiled bytecode. Use RBX Obfuscator / ReleaseLuau with source code, or compile it before decompiling.")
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
                p.type_info = r.read_bytes(type_size)  # preserve opaque type metadata for version-aware decoding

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
                # Unknown / future constant – try to skip safely
                p.constants.append(Constant(f"unknown({kind})", None))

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

        # Debug info is a length-prefixed sub-record.
        debug_size = r.read_varint()
        if debug_size:
            debug = BytecodeReader(r.read_bytes(debug_size))
            try:
                local_count = debug.read_varint()
                if local_count > 1_000_000:
                    raise ValueError("Unreasonable debug local count")
                for _ in range(local_count):
                    name_id = debug.read_varint()
                    start_pc = debug.read_varint()
                    end_pc = debug.read_varint()
                    register = debug.read_byte()
                    p.locals.append(LocalVariable(get_string(name_id), start_pc, end_pc, register))
                upvalue_count = debug.read_varint()
                if upvalue_count > 255:
                    raise ValueError("Unreasonable debug upvalue count")
                for _ in range(upvalue_count):
                    p.upvalue_names.append(get_string(debug.read_varint()))
            except (ValueError, IndexError):
                p.locals.clear()
                p.upvalue_names.clear()

        protos.append(p)

    main_proto = r.read_varint()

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


def _jump_target(code: List[int], pc: int) -> Optional[int]:
    """Decode the signed sBx field used by the common Luau jump family."""
    if pc < 0 or pc >= len(code):
        return None
    displacement = (code[pc] >> 16) & 0xFFFF
    if displacement & 0x8000:
        displacement -= 0x10000
    target = pc + 1 + displacement
    return target if 0 <= target < len(code) else None


def build_cfg(bc: "Bytecode") -> dict:
    """Build basic blocks with branch, fallthrough, and return edges."""
    conditional = {
        "JUMPIF", "JUMPIFNOT", "JUMPIFEQ", "JUMPIFLE", "JUMPIFLT",
        "JUMPIFNOTEQ", "JUMPIFNOTLE", "JUMPIFNOTLT",
        "JUMPXEQKNIL", "JUMPXEQKB", "JUMPXEQKN", "JUMPXEQKS",
        "FORNPREP", "FORNLOOP", "FORGLOOP", "FORGPREP",
        "FORGPREP_INEXT", "FORGPREP_NEXT",
    }
    unconditional = {"JUMP", "JUMPBACK", "JUMPX"}
    terminators = conditional | unconditional | {"RETURN"}
    result = {"version": bc.version, "protos": []}

    for pi, proto in enumerate(bc.protos):
        code = proto.code
        leaders = {0} if code else set()
        for pc, insn in enumerate(code):
            op_name = OPCODES.get(insn & 0xFF, "")
            if op_name in terminators:
                target = _jump_target(code, pc)
                if target is not None:
                    leaders.add(target)
                if op_name != "RETURN" and pc + 1 < len(code):
                    leaders.add(pc + 1)

        starts = sorted(leaders)
        blocks = []
        pc_to_block = {}
        for block_id, block_start in enumerate(starts):
            block_end = (starts[block_id + 1] - 1) if block_id + 1 < len(starts) else len(code) - 1
            blocks.append({"id": block_id, "start": block_start, "end": block_end})
            for pc in range(block_start, block_end + 1):
                pc_to_block[pc] = block_id

        edges = []
        for block in blocks:
            last_pc = block["end"]
            op_name = OPCODES.get(code[last_pc] & 0xFF, "")
            target = _jump_target(code, last_pc) if op_name in conditional | unconditional else None
            if target is not None and target in pc_to_block:
                edges.append({"from": block["id"], "to": pc_to_block[target], "type": "branch"})
            if op_name in conditional and block["id"] + 1 < len(blocks):
                edges.append({"from": block["id"], "to": block["id"] + 1, "type": "fallthrough"})
            elif op_name not in unconditional | {"RETURN"} and block["id"] + 1 < len(blocks):
                edges.append({"from": block["id"], "to": block["id"] + 1, "type": "fallthrough"})

        result["protos"].append({
            "id": pi,
            "name": proto.debug_name or f"proto_{pi}",
            "num_instructions": len(code),
            "blocks": blocks,
            "edges": edges,
        })
    return result


def build_ssa(bc: "Bytecode", renaming_type: str = "INFER") -> dict:
    """Conservative register-version analysis; unknown opcode effects are not guessed."""
    if renaming_type not in ("RAW", "INFER"):
        raise ValueError("renaming_type must be RAW or INFER")
    supported_defs = {"LOADNIL", "LOADB", "LOADN", "LOADK", "MOVE", "NOT", "MINUS", "LENGTH"}
    supported_uses = {"MOVE": (("B",),), "NOT": (("B",),), "MINUS": (("B",),), "LENGTH": (("B",),)}
    results = []
    for proto_id, proto in enumerate(bc.protos):
        versions = {}
        rows = []
        for pc, insn in enumerate(proto.code):
            opcode = insn & 0xFF
            name = OPCODES.get(opcode, f"OP_{opcode}")
            a, b, cbyte = (insn >> 8) & 255, (insn >> 16) & 255, (insn >> 24) & 255
            if name not in supported_defs:
                rows.append({"pc": pc, "opcode": name, "status": "unknown-effects"})
                continue
            uses = []
            if name in supported_uses:
                for field_name in supported_uses[name][0]:
                    reg = b if field_name == "B" else cbyte
                    uses.append({"register": reg, "version": versions.get(reg, 0)})
            previous = versions.get(a, 0)
            current = previous + 1
            versions[a] = current
            local = next((item.name for item in proto.locals if item.register == a and item.start_pc <= pc < item.end_pc and item.name), None)
            base_name = local if renaming_type == "INFER" and local else f"r{a}"
            rows.append({
                "pc": pc, "opcode": name, "uses": uses,
                "definition": {"register": a, "version": current, "name": f"{base_name}_{current}"},
                "status": "linear-register-version",
            })
        results.append({"proto": proto_id, "name": proto.debug_name or f"proto_{proto_id}", "instructions": rows})
    return {"kind": "conservative-register-ssa", "protos": results}


def type_metadata_report(bc: "Bytecode") -> dict:
    """Expose preserved type blobs without claiming to decode undocumented layouts."""
    return {
        "type_version": bc.type_version,
        "protos": [
            {"proto": index, "byte_length": len(proto.type_info), "hex": proto.type_info.hex()}
            for index, proto in enumerate(bc.protos)
        ],
        "decoded": False,
        "note": "Type blobs are preserved verbatim; Luau type metadata decoding is version-specific and not yet implemented.",
    }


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


def decompile(
    data: bytes,
    filename: Optional[str] = None,
    options: Any = None,
) -> str:
    """Best-effort educational source reconstruction plus full disassembly."""
    bc = parse_bytecode(data)
    opts = options if isinstance(options, dict) else {}
    parts: List[str] = []
    if filename:
        parts.append(f"-- file: {filename}")
    parts.append(f"-- Luau bytecode v{bc.version} (type v{bc.type_version})")
    parts.append("-- Educational decompiler – full SSA recovery is still WIP")
    parts.append("")
    parts.append(_try_source(bc))
    if opts.get("lineDefinedComment", True) or opts.get("upvalueComment", True):
        parts.append("-- ========== DEBUG METADATA ==========")
        for pi, proto in enumerate(bc.protos):
            name = proto.debug_name or f"proto_{pi}"
            if opts.get("lineDefinedComment", True):
                parts.append(f"-- {name}: defined at source line {proto.line_defined}")
            if opts.get("upvalueComment", True) and proto.upvalue_names:
                names = ", ".join(value or f"upvalue_{i}" for i, value in enumerate(proto.upvalue_names))
                if opts.get("upvalueCommentInline", False):
                    parts.append(f"-- {name}: upvalues [{names}]")
                else:
                    parts.append(f"-- {name} captured upvalues:")
                    for i, value in enumerate(proto.upvalue_names):
                        parts.append(f"--   {value or f'upvalue_{i}'}")
            if proto.locals:
                parts.append(f"-- {name} debug locals:")
                for local in proto.locals:
                    parts.append(f"--   {local.name or 'local'}: register {local.register}, pc {local.start_pc}..{local.end_pc}")
    parts.append("")
    parts.append("-- ========== DISASSEMBLY ==========")
    parts.append("")
    parts.append(disassemble(bc, filename=None))
    return "\n".join(parts)
