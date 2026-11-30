// Minimal demo: build CFG + dominators on a tiny hand-written instruction stream.
#include "xynx/cfg.hpp"
#include "xynx/dominators.hpp"
#include "xynx/ssa.hpp"
#include "xynx/expr.hpp"
#include "xynx/structurer.hpp"

#include <iostream>

int main() {
    std::vector<uint32_t> code = {
        (0u << 24) | (0u << 16) | (0u << 8) | 4,
        (0u << 24) | (0u << 16) | (1u << 8) | 4,
        (1u << 24) | (0u << 16) | (2u << 8) | 33,
        (0u << 24) | (1u << 16) | (0u << 8) | 22,
    };

    xynx::CFG cfg = xynx::build_cfg(code);
    std::cout << "blocks: " << cfg.blocks.size() << "\n";
    for (const auto& b : cfg.blocks) {
        std::cout << "  block " << b.id << " pc " << b.start << ".." << b.end
                  << " succs=" << b.succs.size() << "\n";
    }

    xynx::DominanceInfo dom = xynx::compute_dominance(cfg);
    std::cout << "idom entry: "
              << (dom.idom.empty() || !dom.idom[0] ? "none" : std::to_string(*dom.idom[0]))
              << "\n";

    xynx::ExpressionFolder folder;
    auto a = folder.make_const_number(10);
    auto b = folder.make_const_number(20);
    auto sum = folder.fold_binary("+", a, b);
    std::cout << "fold: " << xynx::ExpressionFolder::to_string(sum) << "\n";

    std::cout << "xynx_ssa demo OK\n";
    return 0;
}
