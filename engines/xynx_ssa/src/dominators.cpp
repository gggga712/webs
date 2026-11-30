#include "xynx/dominators.hpp"
#include <functional>

namespace xynx {

std::vector<std::optional<int>> LengauerTarjan::compute(const CFG& cfg) {
    const int n = static_cast<int>(cfg.blocks.size());
    if (n == 0) return {};

    std::vector<int> parent(n, -1);
    std::vector<int> semi(n, -1);
    std::vector<int> vertex(n, -1);
    std::vector<int> dom(n, -1);
    std::vector<std::vector<int>> bucket(n);
    std::vector<int> ancestor(n, -1);
    std::vector<int> label(n);
    std::vector<int> dfs_num(n, -1);
    int dfnum = 0;

    std::function<void(int)> dfs = [&](int v) {
        dfs_num[v] = dfnum;
        semi[v] = dfnum;
        vertex[dfnum] = v;
        label[v] = v;
        ++dfnum;
        for (int w : cfg.blocks[v].succs) {
            if (dfs_num[w] == -1) {
                parent[w] = v;
                dfs(w);
            }
        }
    };
    dfs(cfg.entry);

    std::function<void(int)> compress = [&](int v) {
        if (ancestor[ancestor[v]] != -1) {
            compress(ancestor[v]);
            if (semi[label[ancestor[v]]] < semi[label[v]])
                label[v] = label[ancestor[v]];
            ancestor[v] = ancestor[ancestor[v]];
        }
    };

    auto eval = [&](int v) -> int {
        if (ancestor[v] == -1) return v;
        compress(v);
        return label[v];
    };

    auto link = [&](int v, int w) { ancestor[w] = v; };

    for (int i = dfnum - 1; i >= 1; --i) {
        int w = vertex[i];
        for (int v : cfg.blocks[w].preds) {
            if (dfs_num[v] == -1) continue;
            int u = eval(v);
            if (semi[u] < semi[w]) semi[w] = semi[u];
        }
        bucket[vertex[semi[w]]].push_back(w);
        link(parent[w], w);
        for (int v : bucket[parent[w]]) {
            int u = eval(v);
            dom[v] = (semi[u] < semi[v]) ? u : parent[w];
        }
        bucket[parent[w]].clear();
    }

    std::vector<std::optional<int>> idom(n, std::nullopt);
    for (int i = 1; i < dfnum; ++i) {
        int w = vertex[i];
        if (dom[w] != vertex[semi[w]])
            dom[w] = dom[dom[w]];
        idom[w] = dom[w];
    }
    return idom;
}

std::vector<std::optional<int>> compute_idom_iterative(const CFG& cfg) {
    const int n = static_cast<int>(cfg.blocks.size());
    std::vector<std::optional<int>> idom(n, std::nullopt);
    if (n == 0) return idom;

    idom[cfg.entry] = cfg.entry;
    bool changed = true;
    while (changed) {
        changed = false;
        for (int b = 0; b < n; ++b) {
            if (b == cfg.entry) continue;
            std::optional<int> new_idom;
            for (int p : cfg.blocks[b].preds) {
                if (idom[p]) {
                    new_idom = p;
                    break;
                }
            }
            if (!new_idom) continue;
            for (int p : cfg.blocks[b].preds) {
                if (p == *new_idom || !idom[p]) continue;
                int a = p, bb = *new_idom;
                while (a != bb) {
                    while (a > bb) a = *idom[a];
                    while (bb > a) bb = *idom[bb];
                }
                new_idom = a;
            }
            if (idom[b] != new_idom) {
                idom[b] = new_idom;
                changed = true;
            }
        }
    }
    idom[cfg.entry] = std::nullopt;
    return idom;
}

DominanceInfo compute_dominance(const CFG& cfg) {
    DominanceInfo info;
    LengauerTarjan lt;
    info.idom = lt.compute(cfg);
    const int n = static_cast<int>(cfg.blocks.size());
    info.children.resize(n);
    for (int b = 0; b < n; ++b) {
        if (info.idom[b])
            info.children[*info.idom[b]].push_back(b);
    }
    info.df.resize(n);
    for (int b = 0; b < n; ++b) {
        if (cfg.blocks[b].preds.size() < 2) continue;
        for (int p : cfg.blocks[b].preds) {
            int runner = p;
            while (true) {
                if (info.idom[b] && runner == *info.idom[b]) break;
                info.df[runner].insert(b);
                if (!info.idom[runner]) break;
                runner = *info.idom[runner];
            }
        }
    }
    return info;
}

std::unordered_map<int, std::unordered_set<int>>
place_phi_nodes(const CFG& cfg, const DominanceInfo& dom, const RegDefs& defs) {
    std::unordered_map<int, std::unordered_set<int>> phis;
    for (const auto& [reg, def_blocks] : defs) {
        std::vector<int> work(def_blocks.begin(), def_blocks.end());
        std::unordered_set<int> ever = def_blocks;
        while (!work.empty()) {
            int b = work.back();
            work.pop_back();
            for (int f : dom.df[b]) {
                if (phis[reg].insert(f).second) {
                    if (ever.insert(f).second)
                        work.push_back(f);
                }
            }
        }
    }
    return phis;
}

}  // namespace xynx
