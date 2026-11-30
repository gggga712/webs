#pragma once
#include "cfg.hpp"
#include "dominators.hpp"
#include <functional>
#include <stack>
#include <string>
#include <unordered_map>
#include <vector>

namespace xynx {

struct SSAValue {
    int reg = 0;
    int version = 0;
    std::string name() const {
        return "r" + std::to_string(reg) + "_" + std::to_string(version);
    }
};

struct Phi {
    int reg = 0;
    int version = -1;
    std::unordered_map<int, int> incoming;
};

struct SSARenameResult {
    std::vector<std::vector<Phi>> block_phis;
    std::unordered_map<int, SSAValue> def_at_pc;
    std::unordered_map<int, std::vector<SSAValue>> uses_at_pc;
};

class SSARename {
public:
    SSARenameResult run(
        const CFG& cfg,
        const std::vector<std::optional<int>>& idom,
        const std::vector<std::unordered_set<int>>& df,
        const RegDefs& defs,
        const std::function<std::optional<int>(int pc)>& written_reg,
        const std::function<std::vector<int>(int pc)>& read_regs);
};

}  // namespace xynx
