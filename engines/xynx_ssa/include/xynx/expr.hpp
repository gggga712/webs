#pragma once
#include <memory>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace xynx {

struct Expr;
using ExprPtr = std::shared_ptr<Expr>;

struct Expr {
    enum class Kind {
        ConstNil, ConstBool, ConstNumber, ConstString,
        Local, Import, Unary, Binary, Call, NameCall,
        Index, IndexK, Vararg, Table, Phi
    } kind = Kind::ConstNil;

    std::string name;
    double number = 0;
    bool boolean = false;
    std::string str;
    ExprPtr child;
    ExprPtr lhs, rhs;
    std::string op;
    ExprPtr func;
    std::vector<ExprPtr> args;
    bool is_method = false;
    std::vector<std::pair<ExprPtr, ExprPtr>> fields;
    int use_count = 0;
    bool pure = true;
    int source_pc = -1;
};

class ExpressionFolder {
public:
    std::unordered_map<std::string, ExprPtr> values;
    std::vector<std::pair<std::string, ExprPtr>> forced_locals;

    ExprPtr make_const_nil();
    ExprPtr make_const_bool(bool v);
    ExprPtr make_const_number(double v);
    ExprPtr make_const_string(std::string s);
    ExprPtr make_local(std::string n);
    ExprPtr make_import(std::string n);
    ExprPtr make_binary(std::string op, ExprPtr a, ExprPtr b);
    ExprPtr make_unary(std::string op, ExprPtr a);
    ExprPtr make_call(ExprPtr f, std::vector<ExprPtr> args, bool method = false);
    ExprPtr fold_binary(const std::string& op, ExprPtr a, ExprPtr b);

    void add_use(const std::string& ssa_name);
    void define(const std::string& ssa_name, ExprPtr e);
    void finalize();

    static std::string to_string(const ExprPtr& e, int prec = 0);
};

}  // namespace xynx
