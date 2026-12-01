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
    81: "IDIV",
    82: "IDIVK",
    83: "GETUDATAKS",
    84: "SETUDATAKS",
    85: "NAMECALLUDATA",
    86: "NEWCLASSMEMBER",
    87: "CALLFB",
    88: "CMPPROTO",
    89: "FASTPCALL",
    90: "NEWCLASS",
    91: "CONSTRUCT",
    92: "FINCONSTRUCT",
    93: "GETPRIVATEFIELD",
    94: "SETPRIVATEFIELD",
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


# These opcodes consume the following 32-bit word as AUX in the supported
# Luau bytecode instruction set. NEWCLOSURE is followed by CAPTURE opcodes;
# DUPCLOSURE has no AUX word.
AUX_OPCODE_NAMES = frozenset({
    "GETGLOBAL", "SETGLOBAL", "GETIMPORT", "GETTABLEKS", "SETTABLEKS",
    "NAMECALL",
    "JUMPIFEQ", "JUMPIFLE", "JUMPIFLT", "JUMPIFNOTEQ",
    "JUMPIFNOTLE", "JUMPIFNOTLT",
    "NEWTABLE", "SETLIST", "FORGLOOP", "FASTCALL3", "LOADKX",
    "FASTCALL2", "FASTCALL2K",
    "JUMPXEQKNIL", "JUMPXEQKB", "JUMPXEQKN", "JUMPXEQKS",
    "GETUDATAKS", "SETUDATAKS", "NAMECALLUDATA", "NEWCLASSMEMBER",
    "CALLFB", "CMPPROTO", "NEWCLASS", "CONSTRUCT",
    "GETPRIVATEFIELD", "SETPRIVATEFIELD",
})


@dataclass(frozen=True)
class DecodedInstruction:
    pc: int
    word: int
    opcode: int
    name: str
    a: int
    b: int
    c: int
    d: int
    e: int
    aux: Optional[int] = None

    @property
    def size(self) -> int:
        return 2 if self.aux is not None else 1

    @property
    def next_pc(self) -> int:
        return self.pc + self.size


def decode_instruction_words(code: List[int]) -> List[DecodedInstruction]:
    """Decode logical instructions while retaining their raw word PCs.

    AUX words are attached to their owning instruction and never emitted as
    standalone opcodes. Branch offsets and debug-local ranges continue to use
    bytecode word PCs, not the compacted instruction-list index.
    """
    decoded: List[DecodedInstruction] = []
    pc = 0
    while pc < len(code):
        word = code[pc]
        opcode = word & 0xFF
        name = OPCODES.get(opcode, f"OP_{opcode}")
        aux: Optional[int] = None
        if name in AUX_OPCODE_NAMES:
            if pc + 1 >= len(code):
                raise ValueError(f"Missing AUX word for {name} at pc {pc}")
            aux = code[pc + 1] & 0xFFFFFFFF

        d = (word >> 16) & 0xFFFF
        if d & 0x8000:
            d -= 0x10000
        e = (word >> 8) & 0xFFFFFF
        if e & 0x800000:
            e -= 0x1000000

        decoded.append(DecodedInstruction(
            pc=pc,
            word=word,
            opcode=opcode,
            name=name,
            a=(word >> 8) & 0xFF,
            b=(word >> 16) & 0xFF,
            c=(word >> 24) & 0xFF,
            d=d,
            e=e,
            aux=aux,
        ))
        pc += 2 if aux is not None else 1
    return decoded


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
    """Produce a word-PC-accurate disassembly with AUX attached to its owner."""
    lines: List[str] = []
    header = f"-- Luau bytecode v{bc.version} (type v{bc.type_version})"
    if filename:
        header += f"  |  {filename}"
    lines.append(header)
    lines.append(f"-- strings: {len(bc.strings)}   protos: {len(bc.protos)}   main: {bc.main_proto}")
    lines.append("")

    if bc.strings:
        lines.append("-- === String Table ===")
        for i, value in enumerate(bc.strings, 1):
            preview = repr(value) if len(value) < 80 else repr(value[:77]) + "..."
            lines.append(f"--  [{i}] {preview}")
        lines.append("")

    for proto_index, proto in enumerate(bc.protos):
        name = proto.debug_name or f"proto_{proto_index}"
        lines.append(f"-- === Function {proto_index}: {name} ===")
        lines.append(
            f"-- params={proto.num_params}  stack={proto.max_stack_size}  "
            f"upvalues={proto.num_upvalues}  vararg={proto.is_vararg}  line={proto.line_defined}"
        )

        if proto.constants:
            lines.append("-- constants:")
            for constant_index, constant in enumerate(proto.constants):
                if constant.kind == "string":
                    value = repr(constant.value)
                elif constant.kind == "import":
                    value = f"0x{constant.value:08x}"
                else:
                    value = repr(constant.value)
                lines.append(f"--   [{constant_index}] {constant.kind}: {value}")

        lines.append("")
        for insn in decode_instruction_words(proto.code):
            operands = f"A={insn.a:<3} B={insn.b:<3} C={insn.c:<3}"
            if insn.aux is not None:
                operands += f"  ; AUX=0x{insn.aux:08x}"
            if insn.name == "JUMPX":
                operands += f"  ; E={insn.e}"
            elif insn.name in {
                "JUMP", "JUMPBACK", "JUMPIF", "JUMPIFNOT",
                "JUMPIFEQ", "JUMPIFLE", "JUMPIFLT", "JUMPIFNOTEQ",
                "JUMPIFNOTLE", "JUMPIFNOTLT", "FORNPREP", "FORNLOOP",
                "FORGLOOP", "FORGPREP", "FORGPREP_INEXT", "FORGPREP_NEXT",
                "JUMPXEQKNIL", "JUMPXEQKB", "JUMPXEQKN", "JUMPXEQKS",
            }:
                operands += f"  ; D={insn.d}"
            lines.append(f"{insn.pc:4d}  {insn.name:<16} {operands}")

        lines.append("")

    return "\n".join(lines)


def _instruction_jump_target(insn: DecodedInstruction) -> Optional[int]:
    """Return a branch destination in raw Luau word-PC coordinates."""
    if insn.name == "JUMPX":
        displacement = insn.e
    elif insn.name in {"FASTCALL", "FASTCALL1", "FASTCALL2", "FASTCALL2K", "FASTCALL3", "FASTPCALL", "FINCONSTRUCT"}:
        displacement = insn.c
    elif insn.name == "LOADB":
        if insn.c == 0:
            return None
        displacement = insn.c
    else:
        displacement = insn.d
    return insn.pc + 1 + displacement


def build_cfg(bc: "Bytecode") -> dict:
    """Build a CFG from logical instructions, never interpreting AUX as code."""
    conditional_jumps = {
        "JUMPIF", "JUMPIFNOT", "JUMPIFEQ", "JUMPIFLE", "JUMPIFLT",
        "JUMPIFNOTEQ", "JUMPIFNOTLE", "JUMPIFNOTLT",
        "FORNPREP", "FORNLOOP", "FORGLOOP",
        "JUMPXEQKNIL", "JUMPXEQKB", "JUMPXEQKN", "JUMPXEQKS",
        "CMPPROTO",
        "FASTCALL", "FASTCALL1", "FASTCALL2", "FASTCALL2K", "FASTCALL3",
        "FASTPCALL", "FINCONSTRUCT",
    }
    unconditional_jumps = {
        "JUMP", "JUMPBACK", "JUMPX",
        "FORGPREP", "FORGPREP_INEXT", "FORGPREP_NEXT",
    }
    result = {"version": bc.version, "protos": []}

    for proto_index, proto in enumerate(bc.protos):
        instructions = decode_instruction_words(proto.code)
        name = proto.debug_name or f"proto_{proto_index}"
        if not instructions:
            result["protos"].append({
                "id": proto_index, "name": name, "num_instructions": 0,
                "num_words": 0, "blocks": [], "edges": [], "unresolved_targets": [],
            })
            continue

        instruction_pcs = {item.pc for item in instructions}
        leaders = {instructions[0].pc}
        unresolved_targets: list[int] = []

        for insn in instructions:
            has_jump = (
                insn.name in conditional_jumps
                or insn.name in unconditional_jumps
                or (insn.name == "LOADB" and insn.c != 0)
            )
            if has_jump:
                target = _instruction_jump_target(insn)
                if target is not None:
                    if target in instruction_pcs:
                        leaders.add(target)
                    elif 0 <= target < len(proto.code):
                        unresolved_targets.append(target)
            if has_jump or insn.name == "RETURN":
                if insn.next_pc in instruction_pcs:
                    leaders.add(insn.next_pc)

        starts = sorted(leaders)
        start_indices = [next(i for i, item in enumerate(instructions) if item.pc == pc) for pc in starts]
        blocks: list[dict[str, int]] = []
        block_instructions: list[list[DecodedInstruction]] = []
        for block_index, first_index in enumerate(start_indices):
            next_index = start_indices[block_index + 1] if block_index + 1 < len(start_indices) else len(instructions)
            chunk = instructions[first_index:next_index]
            if not chunk:
                continue
            block_instructions.append(chunk)
            blocks.append({
                "id": len(blocks),
                "start": chunk[0].pc,
                "end": chunk[-1].next_pc - 1,
                "instruction_count": len(chunk),
            })

        block_by_start = {block["start"]: block["id"] for block in blocks}
        edges: list[dict[str, Any]] = []
        edge_keys: set[tuple[int, int, str]] = set()

        def add_edge(source_id: int, target_pc: int, edge_type: str) -> None:
            target_id = block_by_start.get(target_pc)
            if target_id is None:
                if 0 <= target_pc < len(proto.code):
                    unresolved_targets.append(target_pc)
                return
            key = (source_id, target_id, edge_type)
            if key not in edge_keys:
                edge_keys.add(key)
                edges.append({"from": source_id, "to": target_id, "type": edge_type})

        for block, chunk in zip(blocks, block_instructions):
            last = chunk[-1]
            block_id = block["id"]
            if last.name in conditional_jumps:
                target = _instruction_jump_target(last)
                if target is not None:
                    add_edge(block_id, target, "branch")
                add_edge(block_id, last.next_pc, "fallthrough")
            elif last.name in unconditional_jumps or (last.name == "LOADB" and last.c != 0):
                target = _instruction_jump_target(last)
                if target is not None:
                    add_edge(block_id, target, "jump")
            elif last.name == "RETURN":
                pass
            else:
                add_edge(block_id, last.next_pc, "fallthrough")

        result["protos"].append({
            "id": proto_index,
            "name": name,
            "num_instructions": len(instructions),
            "num_words": len(proto.code),
            "blocks": blocks,
            "edges": edges,
            "unresolved_targets": sorted(set(unresolved_targets)),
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
    """Build conservative register SSA over logical instructions.

    AUX words are metadata owned by the preceding opcode. They are excluded
    from the instruction stream while all program counters remain raw word PCs.
    CALL/NAMECALL operands and multi-register CONCAT ranges are represented
    explicitly; control-flow joins are still not phi-resolved.
    """
    protos = []
    for proto_index, proto in enumerate(bc.protos):
        versions: dict[int, int] = {}
        instructions = []
        debug_name = proto.debug_name or f"proto_{proto_index}"

        def use(register: int) -> dict[str, int]:
            return {"register": register, "version": versions.get(register, 0)}

        for insn in decode_instruction_words(proto.code):
            opname = insn.name
            a, b, c = insn.a, insn.b, insn.c
            uses: list[dict[str, int]] = []
            dest_registers: list[int] = []
            status = "known"

            if opname == "MOVE":
                uses = [use(b)]
                dest_registers = [a]
            elif opname in {
                "LOADNIL", "LOADB", "LOADN", "LOADK", "LOADKX",
                "GETGLOBAL", "GETUPVAL", "GETIMPORT", "NEWTABLE", "DUPTABLE",
                "NEWCLOSURE", "DUPCLOSURE",
            }:
                dest_registers = [a]
            elif opname in {"GETTABLE", "GETTABLEKS", "GETTABLEN"}:
                uses = [use(b)]
                if opname == "GETTABLE":
                    uses.append(use(c))
                dest_registers = [a]
            elif opname in {"NAMECALL", "NAMECALLUDATA"}:
                uses = [use(b)]
                # NAMECALL writes the method to A and copies the receiver to A+1.
                dest_registers = [a, a + 1]
            elif opname in {
                "ADD", "SUB", "MUL", "DIV", "MOD", "POW",
                "AND", "OR", "IDIV", "SUBRK", "DIVRK",
            }:
                uses = [use(b), use(c)]
                dest_registers = [a]
            elif opname == "CONCAT":
                if b <= c:
                    uses = [use(register) for register in range(b, c + 1)]
                dest_registers = [a]
            elif opname in {
                "ADDK", "SUBK", "MULK", "DIVK", "MODK", "POWK",
                "ANDK", "ORK", "IDIVK",
            }:
                uses = [use(b)]
                dest_registers = [a]
            elif opname in {"NOT", "MINUS", "LENGTH"}:
                uses = [use(b)]
                dest_registers = [a]
            elif opname == "CALL":
                # B is argument count + 1, including the function register.
                if b:
                    uses = [use(register) for register in range(a, a + b)]
                else:
                    uses = [use(a)]
                    status = "unknown-effects"
                # C is result count + 1; C == 0 is the dynamic MULTRET form.
                if c:
                    dest_registers = list(range(a, a + max(0, c - 1)))
                else:
                    status = "unknown-effects"
            elif opname in {"RETURN"}:
                if insn.b:
                    uses = [use(register) for register in range(a, a + max(0, insn.b - 1))]
                else:
                    uses = [use(a)]
                    status = "unknown-effects"
            elif opname in {"SETGLOBAL", "SETUPVAL"}:
                uses = [use(a)]
            elif opname == "SETTABLE":
                uses = [use(a), use(b), use(c)]
            elif opname in {"SETTABLEKS", "SETTABLEN", "SETPRIVATEFIELD"}:
                uses = [use(a), use(b)]
            elif opname == "SETLIST":
                uses = [use(a)]
                if c:
                    uses.extend(use(register) for register in range(b, b + max(0, c - 1)))
                else:
                    status = "unknown-effects"
            elif opname == "CLOSEUPVALS":
                uses = [use(a)]
            elif opname in {"FORNPREP", "FORNLOOP"}:
                uses = [use(register) for register in range(a, a + 4)]
                status = "unknown-effects"
            elif opname == "FORGLOOP":
                uses = [use(register) for register in range(a, a + 3)]
                variable_count = (insn.aux or 0) & 0xFF
                dest_registers = [a + 2] + list(range(a + 3, a + 3 + variable_count))
                status = "unknown-effects"
            elif opname in {"GETUDATAKS", "GETPRIVATEFIELD"}:
                uses = [use(b)]
                dest_registers = [a]
            elif opname in {"SETUDATAKS"}:
                uses = [use(a), use(b)]
            elif opname == "GETVARARGS":
                if b:
                    dest_registers = list(range(a, a + max(0, b - 1)))
                else:
                    dest_registers = [a]
                    status = "unknown-effects"
            elif opname == "CAPTURE":
                # Capture A=0/1 reads a local register; A=2 refers to an upvalue.
                if a in (0, 1):
                    uses = [use(b)]
            elif opname in {
                "JUMP", "JUMPBACK", "JUMPX", "JUMPIF", "JUMPIFNOT",
                "JUMPIFEQ", "JUMPIFLE", "JUMPIFLT", "JUMPIFNOTEQ",
                "JUMPIFNOTLE", "JUMPIFNOTLT",
                "JUMPXEQKNIL", "JUMPXEQKB", "JUMPXEQKN", "JUMPXEQKS",
            }:
                if opname in {"JUMPIF", "JUMPIFNOT", "JUMPXEQKNIL", "JUMPXEQKB", "JUMPXEQKN", "JUMPXEQKS"}:
                    uses = [use(a)]
                elif opname in {"JUMPIFEQ", "JUMPIFLE", "JUMPIFLT", "JUMPIFNOTEQ", "JUMPIFNOTLE", "JUMPIFNOTLT"}:
                    uses = [use(a), use((insn.aux or 0) & 0xFF)]
            else:
                status = "unknown-effects"

            definitions = []
            for dest in dest_registers:
                version = versions.get(dest, 0) + 1
                versions[dest] = version
                local = next((
                    item for item in proto.locals
                    if item.register == dest and item.start_pc <= insn.pc <= item.end_pc
                ), None)
                base_name = local.name if local and renaming.upper() == "INFER" else f"r{dest}"
                definitions.append({
                    "register": dest,
                    "version": version,
                    "name": f"{base_name}_{version}",
                })

            instructions.append({
                "pc": insn.pc,
                "next_pc": insn.next_pc,
                "size": insn.size,
                "opcode": opname,
                "aux": insn.aux,
                "uses": uses,
                "definition": definitions[0] if definitions else None,
                "definitions": definitions,
                "implicitDefinitions": definitions[1:],
                "status": status,
            })

        protos.append({
            "id": proto_index,
            "name": debug_name,
            "instructions": instructions,
            "complete": False,
            "reason": "Conservative linear register SSA; AUX is decoded, CALL effects are partial, and control-flow joins are not phi-resolved.",
        })
    return {
        "available": True,
        "complete": False,
        "mode": "conservative-register-ssa",
        "renaming": renaming,
        "prototype_count": len(bc.protos),
        "protos": protos,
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
