#include "xynx/structurer.hpp"
#include <algorithm>
#include <functional>

namespace xynx {

ASTPtr make_block(std::vector<ASTPtr> stmts) {
    auto n = std::make_shared<ASTNode>();
    n->kind = ASTNode::Kind::Block;
    n->stmts = std::move(stmts);
    return n;
}

RegionStructurer::RegionStructurer(const CFG& c,
                                   const std::vector<std::optional<int>>& d)
    : cfg(c), idom(d) {}

void RegionStructurer::detect_loops() {
    std::vector<int> color(cfg.blocks.size(), 0);
    std::function<void(int)> dfs = [&](int u) {
        color[u] = 1;
        for (int v : cfg.blocks[u].succs) {
            if (color[v] == 1) {
                back_edges[u] = v;
                loop_headers.insert(v);
            } else if (color[v] == 0) {
                dfs(v);
            }
        }
        color[u] = 2;
    };
    if (!cfg.blocks.empty())
        dfs(cfg.entry);
}

ASTPtr RegionStructurer::structure() {
    detect_loops();
    return structure_region(cfg.entry, -1);
}

bool RegionStructurer::is_diamond_if(int b) const {
    const BasicBlock& bb = cfg.blocks[b];
    if (bb.succs.size() != 2) return false;
    int t = bb.succs[0];
    int e = bb.succs[1];
    if (t == e) return false;
    int join = find_join(t, e);
    if (join < 0) return false;
    if (t == join || e == join) return false;

    auto simple_arm = [&](int arm) {
        const BasicBlock& a = cfg.blocks[arm];
        return a.succs.size() == 1 && a.succs[0] == join;
    };
    return simple_arm(t) && simple_arm(e);
}

bool RegionStructurer::is_single_branch_if(int b) const {
    const BasicBlock& bb = cfg.blocks[b];
    if (bb.succs.size() != 2) return false;
    int taken = bb.succs[0];
    int fall = bb.succs[1];
    if (cfg.blocks[taken].succs.size() == 1 && cfg.blocks[taken].succs[0] == fall)
        return true;
    if (cfg.blocks[fall].succs.size() == 1 && cfg.blocks[fall].succs[0] == taken)
        return true;
    return false;
}

bool RegionStructurer::is_while_shape(int b) const {
    return loop_headers.count(b) != 0;
}

bool RegionStructurer::is_forn_header(int) const { return false; }

int RegionStructurer::then_successor(int b) const {
    return cfg.blocks[b].succs.empty() ? -1 : cfg.blocks[b].succs[0];
}

int RegionStructurer::else_successor(int b) const {
    return cfg.blocks[b].succs.size() < 2 ? -1 : cfg.blocks[b].succs[1];
}

int RegionStructurer::fallthrough_of(int b) const { return else_successor(b); }

int RegionStructurer::unique_successor(int b) const {
    const auto& s = cfg.blocks[b].succs;
    return s.size() == 1 ? s[0] : -1;
}

int RegionStructurer::find_join(int a, int b) const {
    if (cfg.blocks[a].succs.size() == 1 && cfg.blocks[b].succs.size() == 1 &&
        cfg.blocks[a].succs[0] == cfg.blocks[b].succs[0])
        return cfg.blocks[a].succs[0];
    return -1;
}

int RegionStructurer::find_latch(int header) const {
    for (const auto& [latch, h] : back_edges)
        if (h == header) return latch;
    return -1;
}

int RegionStructurer::exit_of_loop(int header) const {
    for (int s : cfg.blocks[header].succs)
        if (s != header && !loop_headers.count(s))
            return s;
    return -1;
}

int RegionStructurer::forn_exit(int header) const { return exit_of_loop(header); }

ExprPtr RegionStructurer::condition_of(int) const { return nullptr; }

ASTPtr RegionStructurer::emit_straight_line(int) { return make_block({}); }

ASTPtr RegionStructurer::build_numeric_for(int) {
    auto n = std::make_shared<ASTNode>();
    n->kind = ASTNode::Kind::ForNumeric;
    return n;
}

ASTPtr RegionStructurer::structure_region(int start, int stop) {
    std::vector<ASTPtr> stmts;
    int b = start;
    while (b != -1 && b != stop) {
        if (is_forn_header(b)) {
            stmts.push_back(build_numeric_for(b));
            b = forn_exit(b);
            continue;
        }
        if (loop_headers.count(b) && is_while_shape(b)) {
            auto w = std::make_shared<ASTNode>();
            w->kind = ASTNode::Kind::While;
            w->cond = condition_of(b);
            w->body = structure_region(then_successor(b), b);
            stmts.push_back(w);
            b = exit_of_loop(b);
            continue;
        }
        if (is_diamond_if(b)) {
            auto iff = std::make_shared<ASTNode>();
            iff->kind = ASTNode::Kind::If;
            iff->cond = condition_of(b);
            int t = then_successor(b);
            int e = else_successor(b);
            int join = find_join(t, e);
            iff->then_body = structure_region(t, join);
            iff->else_body = structure_region(e, join);
            stmts.push_back(iff);
            b = join;
            continue;
        }
        if (is_single_branch_if(b)) {
            auto iff = std::make_shared<ASTNode>();
            iff->kind = ASTNode::Kind::If;
            iff->cond = condition_of(b);
            int t = then_successor(b);
            int join = fallthrough_of(b);
            iff->then_body = structure_region(t, join);
            stmts.push_back(iff);
            b = join;
            continue;
        }
        stmts.push_back(emit_straight_line(b));
        b = unique_successor(b);
    }
    return make_block(std::move(stmts));
}

}  // namespace xynx
