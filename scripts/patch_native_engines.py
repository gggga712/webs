#!/usr/bin/env python3
"""Apply narrowly-scoped warning and correctness fixes to pinned native engines.

The upstream engines are cloned at immutable commits by both Docker and CI.
This script applies the same reviewed patch to those fresh checkouts before
Release builds, without maintaining a divergent upstream fork.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path


def replace_exact(path: Path, old: str, new: str, *, expected: int = 1) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count == 0 and text.count(new) >= expected:
        return  # Idempotent when re-run against an already patched checkout.
    if count != expected:
        raise RuntimeError(f"{path}: expected {expected} occurrence(s), found {count}: {old[:100]!r}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def replace_regex(path: Path, pattern: str, replacement: str, *, marker: str) -> None:
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE | re.DOTALL)
    if count == 0:
        if marker in text:
            return
        raise RuntimeError(f"{path}: patch target not found ({marker})")
    path.write_text(updated, encoding="utf-8")


def replace_region(path: Path, start_marker: str, end_marker: str, replacement: str, *, already_marker: str) -> None:
    """Replace a whole source region; fail closed if pinned source drifted."""
    text = path.read_text(encoding="utf-8")
    start = text.find(start_marker)
    if start < 0:
        if already_marker in text:
            return
        raise RuntimeError(f"{path}: start marker not found ({start_marker})")
    end = text.find(end_marker, start + len(start_marker))
    if end < 0:
        raise RuntimeError(f"{path}: end marker not found ({end_marker})")
    path.write_text(text[:start] + replacement + text[end:])


def make_macro_comment_ordinary(path: Path, marker: str, end_marker: str) -> None:
    text = path.read_text(encoding="utf-8")
    start = text.find(marker)
    if start < 0:
        if marker.replace("///", "//", 1) in text:
            return
        raise RuntimeError(f"{path}: documentation comment not found: {marker}")
    end = text.find(end_marker, start)
    if end < 0:
        raise RuntimeError(f"{path}: end marker not found after {marker}")
    block = text[start:end]
    changed = "\n".join("//" + line[3:] if line.startswith("///") else line
                        for line in block.split("\n"))
    path.write_text(text[:start] + changed + text[end:], encoding="utf-8")


def patch_jte(root: Path) -> None:
    # The pinned upstream utils workspace member has only src/main.rs and no
    # library target. These three crates never import it; remove the stale path
    # dependencies instead of inventing an empty library just to silence Cargo.
    for manifest in ("cli/Cargo.toml", "decompiler/Cargo.toml", "disassembler/Cargo.toml"):
        replace_exact(
            root / manifest,
            'utils = { path = "../utils" }\n',
            "",
        )

    # Integer/Integer division is already handled by the first match arm.
    # The second identical pattern was unreachable and duplicated the same
    # float-division behavior.
    replace_exact(
        root / "deobfuscator/src/pass1_fold.rs",
        "        // Integer promoted to float for div\n"
        "        (Expr::Integer(a), Expr::Integer(b)) if matches!(op, BinOp::Div) && *b != 0 => {\n"
        "            return Some(Expr::Float(*a as f64 / *b as f64));\n"
        "        }\n",
        "",
    )

    # The old recursive substitution helpers were superseded by transform_block.
    replace_regex(
        root / "deobfuscator/src/pass5_perm.rs",
        r"\nfn subst_stat\(.*\Z",
        "",
        marker="fn subst_stat(",
    )

    replace_exact(
        root / "decompiler/src/declare.rs",
        "        for (p, i) in &o.sites {\n"
        "            let common = prefix.iter().zip(p.iter()).take_while(|(a, b)| a == b).count();",
        "        for (p, _) in &o.sites {\n"
        "            let common = prefix.iter().zip(p.iter()).take_while(|(a, b)| a == b).count();",
    )
    replace_exact(
        root / "decompiler/src/simplify.rs",
        "let mut use_e =",
        "let use_e =",
        expected=2,
    )
    replace_exact(
        root / "decompiler/src/lib.rs",
        "let mut add_name =",
        "let add_name =",
    )

    # Node.pc remains part of the public graph-inspection shape; internal
    # lifting uses Op::Pc directly, so document the intentional dead field.
    replace_exact(
        root / "decompiler/src/flow.rs",
        "    pub pc: usize,",
        "    #[allow(dead_code)] // Retained for external graph diagnostics.\n"
        "    pub pc: usize,",
    )

    replace_exact(
        root / "decompiler/src/ir.rs",
        "pub const LUAU_OP_KEY: u8 = 227;",
        "#[allow(dead_code)] // Reserved for Roblox client-mangled opcode decoding.\n"
        "pub const LUAU_OP_KEY: u8 = 227;",
    )
    replace_exact(
        root / "decompiler/src/ir.rs",
        "    pub const JUMPIFEQ: u32 = 27; pub const JUMPIFLE: u32 = 28; pub const JUMPIFLT: u32 = 29;\n"
        "    pub const JUMPIFNOTEQ: u32 = 30; pub const JUMPIFNOTLE: u32 = 31; pub const JUMPIFNOTLT: u32 = 32;",
        "    pub const JUMPIFEQ: u32 = 27;\n"
        "    #[allow(dead_code)] // Named members of the contiguous jump-opcode range below.\n"
        "    pub const JUMPIFLE: u32 = 28;\n"
        "    #[allow(dead_code)]\n"
        "    pub const JUMPIFLT: u32 = 29;\n"
        "    #[allow(dead_code)]\n"
        "    pub const JUMPIFNOTEQ: u32 = 30;\n"
        "    #[allow(dead_code)]\n"
        "    pub const JUMPIFNOTLE: u32 = 31;\n"
        "    pub const JUMPIFNOTLT: u32 = 32;",
    )
    replace_exact(
        root / "decompiler/src/ir.rs",
        "    pub const JUMPXEQKNIL: u32 = 77; pub const JUMPXEQKB: u32 = 78; pub const JUMPXEQKN: u32 = 79;\n"
        "    pub const JUMPXEQKS: u32 = 80; pub const IDIV: u32 = 81; pub const IDIVK: u32 = 82;",
        "    pub const JUMPXEQKNIL: u32 = 77; pub const JUMPXEQKB: u32 = 78;\n"
        "    #[allow(dead_code)] // Named member of the contiguous constant-jump range below.\n"
        "    pub const JUMPXEQKN: u32 = 79;\n"
        "    pub const JUMPXEQKS: u32 = 80; pub const IDIV: u32 = 81; pub const IDIVK: u32 = 82;",
    )

    replace_regex(
        root / "cli/src/main.rs",
        r"\nfn dump_chunk\(chunk: &luac_parser::LuaChunk, depth: usize\) \{.*?\n\}\n(?=\nfn process_file\()",
        "",
        marker="fn dump_chunk(",
    )
    replace_exact(root / "cli/src/main.rs", "    //dump_chunk(&parsed.main_chunk, 0);\n", "")


def patch_pumbaa(root: Path) -> None:
    # This heuristic was deliberately disabled after corpus testing showed that
    # operand shapes are insufficient evidence to classify unknown opcodes.
    # Remove the obsolete implementation after its unconditional return.
    replace_region(
        root / "crates/luau-core/src/parser/opmap.rs",
        "/// Roblox native bitwise operator detection.",
        "/// Detect Roblox-specific opcodes beyond canonical 91 (RbxExt92-95).",
        "/// Roblox native bitwise opcode inference is intentionally disabled.\n"
        "/// Operand-shape heuristics misclassified ordinary instructions in real\n"
        "/// client bytecode, so unknown opcodes are left unresolved rather than\n"
        "/// emitting fabricated bitwise expressions.\n"
        "fn detect_bitwise_ops(chunk: &Chunk, ctx: &mut DetectCtx) {\n"
        "    let _ = (chunk, ctx);\n"
        "}\n\n",
        already_marker="/// Roblox native bitwise opcode inference is intentionally disabled.",
    )

    lifter = root / "crates/luau-core/src/decompiler/lifter/mod.rs"
    make_macro_comment_ordinary(
        lifter,
        "/// Eliminate unreachable code and empty blocks.",
        "thread_local! {",
    )
    make_macro_comment_ordinary(
        lifter,
        "/// The proto currently being lifted, for traces that have no `&Proto` to hand.",
        "thread_local! {",
    )
    make_macro_comment_ordinary(
        lifter,
        "/// The branch whose arms are currently being merged: `(cond_pc, merge_pc)`.",
        "static MERGE_SITE:",
    )
    replace_exact(
        lifter,
        '                    Some(_) => "other".to_string(),\n',
        "",
    )
    replace_exact(
        lifter,
        "pub(crate) fn current_pass_id() -> usize {\n"
        "    PASS_ID.with(|p| p.get())\n"
        "}\n\n",
        "",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jte", type=Path, required=True)
    parser.add_argument("--pumbaa", type=Path, required=True)
    args = parser.parse_args()
    if not (args.jte / "Cargo.toml").is_file():
        parser.error(f"JTE checkout is missing: {args.jte}")
    if not (args.pumbaa / "Cargo.toml").is_file():
        parser.error(f"Pumbaa checkout is missing: {args.pumbaa}")
    patch_jte(args.jte)
    patch_pumbaa(args.pumbaa)
    print("Applied pinned JTE and Pumbaa Rust warning/correctness patches.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
