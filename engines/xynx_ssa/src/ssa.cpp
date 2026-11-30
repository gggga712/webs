#include "xynx/ssa.hpp"

namespace xynx {

SSARenameResult SSARename::run(
    const CFG& cfg,
    const std::vector<std::optional<int>>& idom,
    const std::vector<std::unordered_set<int>>& df,
    const RegDefs& defs,
    const std::function<std::optional<int>(int pc)>& written_reg,
    const std::function<std::vector<int>(int pc)>& read_regs)
{
    const int n = static_cast<int>(cfg.blocks.size());
    SSARenameResult result;
    result.block_phis.resize(n);

    // Phi placement
    std::unordered_map<int, std::unordered_set<int>> phi_blocks;
    for (const auto& [reg, defsites] : defs) {
        std::vector<int> work(defsites.begin(), defsites.end());
        std::unordered_set<int> ever = defsites;
        while (!work.empty()) {
            int b = work.back();
            work.pop_back();
            for (int f : df[b]) {
                if (phi_blocks[reg].insert(f).second) {
                    if (ever.insert(f).second)
                        work.push_back(f);
                }
            }
        }
    }
    for (const auto& [reg, blocks] : phi_blocks) {
        for (int b : blocks)
            result.block_phis[b].push_back({reg, -1, {}});
    }

    std::unordered_map<int, int> counter;
    std::unordered_map<int, std::stack<int>> stacks;

    auto new_name = [&](int reg) -> int {
        int v = counter[reg]++;
        stacks[reg].push(v);
        return v;
    };
    auto current = [&](int reg) -> int {
        if (stacks[reg].empty()) return 0;
        return stacks[reg].top();
    };

    std::vector<std::vector<int>> children(n);
    for (int b = 0; b < n; ++b) {
        if (idom[b])
            children[*idom[b]].push_back(b);
    }

    std::function<void(int)> rename = [&](int b) {
        std::unordered_map<int, int> pushed;

        for (Phi& phi : result.block_phis[b]) {
            int ver = new_name(phi.reg);
            phi.version = ver;
            pushed[phi.reg]++;
        }

        const BasicBlock& block = cfg.blocks[b];
        for (int pc = block.start; pc <= block.end; ++pc) {
            std::vector<SSAValue> uses;
            for (int r : read_regs(pc))
                uses.push_back({r, current(r)});
            result.uses_at_pc[pc] = uses;

            if (auto r = written_reg(pc)) {
                int ver = new_name(*r);
                result.def_at_pc[pc] = {*r, ver};
                pushed[*r]++;
            }
        }

        for (int succ : block.succs) {
            for (Phi& phi : result.block_phis[succ])
                phi.incoming[b] = current(phi.reg);
        }

        for (int child : children[b])
            rename(child);

        for (auto& [reg, cnt] : pushed) {
            for (int i = 0; i < cnt; ++i)
                stacks[reg].pop();
        }
    };

    rename(cfg.entry);
    return result;
}

}  // namespace xynx
