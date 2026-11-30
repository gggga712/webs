#pragma once
#include <cstdint>
#include <optional>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace xynx {

struct BasicBlock {
    int id = 0;
    int start = 0;
    int end = 0;
    std::vector<int> succs;
    std::vector<int> preds;
};

struct CFG {
    std::vector<BasicBlock> blocks;
    int entry = 0;
    std::vector<int> pc_to_block;
};

bool is_terminator(uint32_t insn);
bool is_unconditional_jump(uint32_t insn);
bool is_return(uint32_t insn);
bool has_aux(uint32_t insn);
std::optional<int> jump_target(const std::vector<uint32_t>& code, int pc);
std::string opcode_name(uint32_t insn);
CFG build_cfg(const std::vector<uint32_t>& code);

}  // namespace xynx
