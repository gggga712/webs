#include "xynx/expr.hpp"

namespace xynx {

ExprPtr ExpressionFolder::make_const_nil() {
    auto e = std::make_shared<Expr>();
    e->kind = Expr::Kind::ConstNil;
    e->pure = true;
    return e;
}

ExprPtr ExpressionFolder::make_const_bool(bool v) {
    auto e = std::make_shared<Expr>();
    e->kind = Expr::Kind::ConstBool;
    e->boolean = v;
    e->pure = true;
    return e;
}

ExprPtr ExpressionFolder::make_const_number(double v) {
    auto e = std::make_shared<Expr>();
    e->kind = Expr::Kind::ConstNumber;
    e->number = v;
    e->pure = true;
    return e;
}

ExprPtr ExpressionFolder::make_const_string(std::string s) {
    auto e = std::make_shared<Expr>();
    e->kind = Expr::Kind::ConstString;
    e->str = std::move(s);
    e->pure = true;
    return e;
}

ExprPtr ExpressionFolder::make_local(std::string n) {
    auto e = std::make_shared<Expr>();
    e->kind = Expr::Kind::Local;
    e->name = std::move(n);
    e->pure = true;
    return e;
}

ExprPtr ExpressionFolder::make_import(std::string n) {
    auto e = std::make_shared<Expr>();
    e->kind = Expr::Kind::Import;
    e->name = std::move(n);
    e->pure = true;
    return e;
}

ExprPtr ExpressionFolder::make_binary(std::string op, ExprPtr a, ExprPtr b) {
    auto e = std::make_shared<Expr>();
    e->kind = Expr::Kind::Binary;
    e->op = std::move(op);
    e->lhs = std::move(a);
    e->rhs = std::move(b);
    e->pure = e->lhs->pure && e->rhs->pure;
    return e;
}

ExprPtr ExpressionFolder::make_unary(std::string op, ExprPtr a) {
    auto e = std::make_shared<Expr>();
    e->kind = Expr::Kind::Unary;
    e->op = std::move(op);
    e->child = std::move(a);
    e->pure = e->child->pure;
    return e;
}

ExprPtr ExpressionFolder::make_call(ExprPtr f, std::vector<ExprPtr> args, bool method) {
    auto e = std::make_shared<Expr>();
    e->kind = method ? Expr::Kind::NameCall : Expr::Kind::Call;
    e->func = std::move(f);
    e->args = std::move(args);
    e->is_method = method;
    e->pure = false;
    return e;
}

ExprPtr ExpressionFolder::fold_binary(const std::string& op, ExprPtr a, ExprPtr b) {
    if (a->kind == Expr::Kind::ConstNumber && b->kind == Expr::Kind::ConstNumber) {
        double x = a->number, y = b->number;
        if (op == "+") return make_const_number(x + y);
        if (op == "-") return make_const_number(x - y);
        if (op == "*") return make_const_number(x * y);
        if (op == "/" && y != 0.0) return make_const_number(x / y);
    }
    if (op == "+" && b->kind == Expr::Kind::ConstNumber && b->number == 0.0) return a;
    if (op == "*" && b->kind == Expr::Kind::ConstNumber && b->number == 1.0) return a;
    if (op == "*" && b->kind == Expr::Kind::ConstNumber && b->number == 0.0)
        return make_const_number(0.0);
    return make_binary(op, a, b);
}

void ExpressionFolder::add_use(const std::string& ssa_name) {
    auto it = values.find(ssa_name);
    if (it != values.end())
        it->second->use_count++;
}

void ExpressionFolder::define(const std::string& ssa_name, ExprPtr e) {
    values[ssa_name] = std::move(e);
}

void ExpressionFolder::finalize() {
    for (auto& [name, expr] : values) {
        if (expr->use_count >= 2 || !expr->pure)
            forced_locals.emplace_back(name, expr);
    }
}

std::string ExpressionFolder::to_string(const ExprPtr& e, int /*prec*/) {
    if (!e) return "<null>";
    switch (e->kind) {
        case Expr::Kind::ConstNil:    return "nil";
        case Expr::Kind::ConstBool:   return e->boolean ? "true" : "false";
        case Expr::Kind::ConstNumber: return std::to_string(e->number);
        case Expr::Kind::ConstString: return "\"" + e->str + "\"";
        case Expr::Kind::Local:
        case Expr::Kind::Import:      return e->name;
        case Expr::Kind::Binary:
            return "(" + to_string(e->lhs) + " " + e->op + " " + to_string(e->rhs) + ")";
        case Expr::Kind::Unary:
            return e->op + to_string(e->child);
        case Expr::Kind::Call:
        case Expr::Kind::NameCall: {
            std::string s = to_string(e->func) + (e->is_method ? ":" : "") + "(";
            for (size_t i = 0; i < e->args.size(); ++i) {
                if (i) s += ", ";
                s += to_string(e->args[i]);
            }
            return s + ")";
        }
        default:
            return "<expr>";
    }
}

}  // namespace xynx
