#include "xynx/cfg.hpp"
#include <algorithm>
#include <unordered_set>

namespace xynx {

static int opcode(uint32_t insn) { return insn & 0xFF; }

bool is_return(uint32_t insn) {
    return opcode(insn) == 22;
}

bool is_unconditional_jump(uint32_t insn) {
    int op = opcode(insn);
    return op == 23 || op == 24 || op == 67;
}

bool is_terminator(uint32_t insn) {
    int op = opcode(insn);
    if (op == 22) return true;
    if (op >= 23 && op <= 32) return true;
    if (op == 56 || op == 57 || op == 58 || op == 59 || op == 61 || op == 76) return true;
    if (op >= 77 && op <= 80) return true;
    if (op == 67) return true;
    return false;
}

bool has_aux(uint32_t insn) {
    int op = opcode(insn);
    return op == 12 || op == 15 || op == 16 || op == 20 || op == 19 || op == 64
        || (op >= 77 && op <= 80);
}

std::optional<int> jump_target(const std::vector<uint32_t>& code, int pc) {
    if (pc < 0 || pc >= static_cast<int>(code.size())) return std::nullopt;
    int disp = static_cast<int>((code[pc] >> 16) & 0xFFFF);
    if (disp & 0x8000) disp -= 0x10000;
    int target = pc + 1 + disp;
    if (target < 0 || target >= static_cast<int>(code.size())) return std::nullopt;
    return target;
}

std::string opcode_name(uint32_t insn) {
    static const char* names[] = {
        "NOP","BREAK","LOADNIL","LOADB","LOADN","LOADK","MOVE","GETGLOBAL","SETGLOBAL",
        "GETUPVAL","SETUPVAL","CLOSEUPVALS","GETIMPORT","GETTABLE","SETTABLE","GETTABLEKS",
        "SETTABLEKS","GETTABLEN","SETTABLEN","NEWCLOSURE","NAMECALL","CALL","RETURN",
        "JUMP","JUMPBACK","JUMPIF","JUMPIFNOT","JUMPIFEQ","JUMPIFLE","JUMPIFLT",
        "JUMPIFNOTEQ","JUMPIFNOTLE","JUMPIFNOTLT","ADD","SUB","MUL","DIV","MOD","POW",
        "ADDK","SUBK","MULK","DIVK","MODK","POWK","AND","OR","ANDK","ORK","CONCAT",
        "NOT","MINUS","LENGTH","NEWTABLE","DUPTABLE","SETLIST","FORNPREP","FORNLOOP",
        "FORGLOOP","FORGPREP_INEXT","FASTCALL3","FORGPREP_NEXT","NATIVECALL","GETVARARGS",
        "DUPCLOSURE","PREPVARARGS","LOADKX","JUMPX","FASTCALL","COVERAGE","CAPTURE",
        "SUBRK","DIVRK","FASTCALL1","FASTCALL2","FASTCALL2K","FORGPREP",
        "JUMPXEQKNIL","JUMPXEQKB","JUMPXEQKN","JUMPXEQKS","IDIV","IDIVK"
    };
    int op = opcode(insn);
    if (op >= 0 && op <= 82) return names[op];
    return "OP_" + std::to_string(op);
}

CFG build_cfg(const std::vector<uint32_t>& code) {
    CFG cfg;
    const int n = static_cast<int>(code.size());
    if (n == 0) return cfg;

    std::unordered_set<int> leaders{0};
    for (int i = 0; i < n; ) {
        uint32_t insn = code[i];
        if (is_terminator(insn)) {
            if (auto t = jump_target(code, i)) leaders.insert(*t);
            if (!is_unconditional_jump(insn) && !is_return(insn)) {
                if (i + 1 < n) leaders.insert(i + 1);
            }
            i += has_aux(insn) ? 2 : 1;
            continue;
        }
        i += 1;
    }

    std::vector<int> starts(leaders.begin(), leaders.end());
    std::sort(starts.begin(), starts.end());

    cfg.pc_to_block.assign(n, -1);
    for (int bid = 0; bid < static_cast<int>(starts.size()); ++bid) {
        int start = starts[bid];
        int end = (bid + 1 < static_cast<int>(starts.size()))
                      ? starts[bid + 1] - 1
                      : n - 1;
        cfg.blocks.push_back({bid, start, end, {}, {}});
        for (int pc = start; pc <= end; ++pc)
            cfg.pc_to_block[pc] = bid;
    }

    for (auto& b : cfg.blocks) {
        int last = b.end;
        uint32_t insn = code[last];

        if (auto t = jump_target(code, last)) {
            int succ = cfg.pc_to_block[*t];
            if (succ >= 0) {
                b.succs.push_back(succ);
                cfg.blocks[succ].preds.push_back(b.id);
            }
        }

        if (!is_unconditional_jump(insn) && !is_return(insn)) {
            int fall = last + (has_aux(insn) ? 2 : 1);
            if (fall < n) {
                int succ = cfg.pc_to_block[fall];
                if (succ >= 0 &&
                    std::find(b.succs.begin(), b.succs.end(), succ) == b.succs.end()) {
                    b.succs.push_back(succ);
                    cfg.blocks[succ].preds.push_back(b.id);
                }
            }
        }
    }

    cfg.entry = 0;
    return cfg;
}

}  // namespace xynx
