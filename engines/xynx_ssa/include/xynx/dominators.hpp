#pragma once
#include "cfg.hpp"
#include <optional>
#include <unordered_set>
#include <vector>

namespace xynx {

struct DominanceInfo {
    std::vector<std::optional<int>> idom;
    std::vector<std::vector<int>> children;
    std::vector<std::unordered_set<int>> df;
};

class LengauerTarjan {
public:
    std::vector<std::optional<int>> compute(const CFG& cfg);
};

std::vector<std::optional<int>> compute_idom_iterative(const CFG& cfg);
DominanceInfo compute_dominance(const CFG& cfg);

using RegDefs = std::unordered_map<int, std::unordered_set<int>>;

std::unordered_map<int, std::unordered_set<int>>
place_phi_nodes(const CFG& cfg, const DominanceInfo& dom, const RegDefs& defs);

}  // namespace xynx
