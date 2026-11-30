#pragma once
#include "cfg.hpp"
#include "expr.hpp"
#include <memory>
#include <optional>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace xynx {

struct ASTNode;
using ASTPtr = std::shared_ptr<ASTNode>;

struct ASTNode {
    enum class Kind {
        Block, If, While, Repeat, ForNumeric, ForGeneric,
        Return, Break, Continue, ExprStmt, LocalDecl, Label, Goto
    } kind = Kind::Block;

    ExprPtr cond;
    ASTPtr then_body, else_body, body;
    std::string var;
    ExprPtr start, limit, step;
    std::vector<ASTPtr> stmts;
    ExprPtr expr;
    std::vector<ExprPtr> exprs;
    std::string label;
};

ASTPtr make_block(std::vector<ASTPtr> stmts);

class RegionStructurer {
public:
    const CFG& cfg;
    const std::vector<std::optional<int>>& idom;
    std::unordered_set<int> loop_headers;
    std::unordered_map<int, int> back_edges;

    explicit RegionStructurer(const CFG& c,
                              const std::vector<std::optional<int>>& d);

    ASTPtr structure();

    bool is_diamond_if(int b) const;
    bool is_single_branch_if(int b) const;
    bool is_while_shape(int b) const;
    bool is_forn_header(int b) const;

    int then_successor(int b) const;
    int else_successor(int b) const;
    int fallthrough_of(int b) const;
    int unique_successor(int b) const;
    int find_join(int a, int b) const;
    int find_latch(int header) const;
    int exit_of_loop(int header) const;
    int forn_exit(int header) const;

    ExprPtr condition_of(int b) const;
    ASTPtr emit_straight_line(int b);
    ASTPtr build_numeric_for(int header);

private:
    void detect_loops();
    ASTPtr structure_region(int start, int stop);
};

}  // namespace xynx
