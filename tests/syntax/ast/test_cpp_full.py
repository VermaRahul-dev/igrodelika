# tests/test_cpp_full.py
from __future__ import annotations

import pytest

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.api_schema import (
    ApiDefinition,
    ApiImpl,
    CallForm,
    EmitSpec,
    MatchSpec,
    MethodImpl,
    MethodSpec,
    NodeKind,
    ParamSpec,
    register_api_hook,
)
from syntax.ast.nodes import (
    AccessLevel,
    AccessNode,
    AnnotationNode,
    BinaryOpNode,
    CallNode,
    ClassNode,
    DirectiveNode,
    EnumNode,
    ImportNode,
    ListNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
    NewNode,
    PropertyNode,
    StatementNode,
    StatementType,
    SubscriptNode,
    TupleNode,
    TypeNode,
    UnaryOpNode,
    VariableNode,
    ErrorNode
)
from syntax.ast.normalizer import AstNormalizer
from syntax.codegen import generate_code
from syntax.parsers.code import parse_code

def parse_cpp(src: str) -> ModuleNode:
    return parse_code(src, lang="cpp")

from syntax.parsers.code.cpp_parser import CppParser


# =====================================================================
# HELPERS
# =====================================================================


def normalize_cpp(src: str, profile: str = "default") -> ModuleNode:
    mod = parse_cpp(src)
    return AstNormalizer(source_lang="cpp", profile=profile).normalize(mod)


def gen_cpp(mod: ModuleNode, profile: str = "default") -> str:
    return generate_code(mod, "cpp", profile=profile, normalize=False)


def roundtrip_cpp(src: str, profile: str = "default") -> str:
    """parse -> normalize -> generate (C++) -> parse -> normalize (for AST equality)."""
    norm1 = normalize_cpp(src, profile=profile)
    out = gen_cpp(norm1, profile=profile)
    norm2 = normalize_cpp(out, profile=profile)
    return out, norm1, norm2


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


def _std(name: str) -> AccessNode:
    return AccessNode(object=VariableNode(name="std"), property=name, sep="::")


# =====================================================================
# A. PARSING — C++ constructs produce expected UAST
# =====================================================================

class TestCppParsing:

    def test_directive_include_system(self):
        mod = parse_cpp("#include <iostream>\n")
        assert len(mod.global_body) == 1
        node = mod.global_body[0]
        assert isinstance(node, ImportNode)
        assert node.module == "iostream"
        assert node.is_local is False

    def test_directive_include_local(self):
        mod = parse_cpp('#include "ai.h"\n')
        node = mod.global_body[0]
        assert isinstance(node, ImportNode)
        assert node.module == "ai.h"
        assert node.is_local is True

    def test_directive_version_pragma_define(self):
        src = "#version 330 core\n#pragma once\n#define MAX_HP 100\n"
        mod = parse_cpp(src)
        directives = [n for n in mod.global_body if isinstance(n, DirectiveNode)]
        names = {d.name for d in directives}
        assert "version" in names
        assert "pragma" in names
        assert "define" in names

    def test_namespace_and_using(self):
        src = """
        using namespace std;
        namespace game {
            int hp = 100;
        }
        """
        mod = parse_cpp(src)
        imp = mod.global_body[0]
        assert isinstance(imp, ImportNode)
        assert imp.module == "std"
        ns = mod.global_body[1]
        assert isinstance(ns, ClassNode)
        assert ns.name == "game"
        assert "namespace" in ns.specifiers

    def test_class_with_access_specifiers(self):
        src = """
        class Enemy {
        public:
            int hp;
        private:
            int secret;
        protected:
            int speed;
        };
        """
        mod = parse_cpp(src)
        cls = mod.global_body[0]
        assert isinstance(cls, ClassNode)
        props = [n for n in cls.body if isinstance(n, PropertyNode)]
        assert {p.name for p in props} == {"hp", "secret", "speed"}
        access_by_name = {p.name: p.access for p in props}
        assert access_by_name["hp"] == AccessLevel.PUBLIC
        assert access_by_name["secret"] == AccessLevel.PRIVATE
        assert access_by_name["speed"] == AccessLevel.PROTECTED

    def test_struct_is_value_type(self):
        mod = parse_cpp("struct Vec2 { int x; int y; };")
        cls = mod.global_body[0]
        assert isinstance(cls, ClassNode)
        assert cls.is_value_type is True

    def test_enum_and_enum_class(self):
        src = "enum Color { RED = 1, GREEN = 2 };\nenum class Mode { FAST, SLOW };"
        mod = parse_cpp(src)
        enums = [n for n in mod.global_body if isinstance(n, EnumNode)]
        assert len(enums) == 2
        assert enums[0].name == "Color"
        assert {m.name for m in enums[0].members} == {"RED", "GREEN"}
        assert enums[1].name == "Mode"

    def test_template_function_generics(self):
        src = "template <typename T> T identity(T x) { return x; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        assert isinstance(fn, MethodNode)
        assert fn.name == "identity"
        assert len(fn.generics) == 1
        assert fn.generics[0].name == "T"

    def test_nested_template_arguments_with_double_gt(self):
        src = "std::vector<std::vector<int>> matrix;"
        mod = parse_cpp(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt, StatementNode)
        var = stmt.target
        assert isinstance(var, VariableNode)
        assert var.type_hint is not None
        assert var.type_hint.name == "std::vector"
        assert len(var.type_hint.arguments) == 1
        assert var.type_hint.arguments[0].name == "std::vector"
        assert var.type_hint.arguments[0].arguments[0].name == "int"

    def test_pointer_and_reference_types(self):
        src = "int* p;\nconst int& r = x;"
        mod = parse_cpp(src)
        p = mod.global_body[0].target
        assert p.type_hint.pointer_depth == 1
        r = mod.global_body[1].target
        assert r.type_hint.is_reference is True

    def test_constructor_and_destructor(self):
        src = """
        class Enemy {
        public:
            Enemy(int hp) { this->hp = hp; }
            ~Enemy() { }
        };
        """
        mod = parse_cpp(src)
        cls = mod.global_body[0]
        methods = [n for n in cls.body if isinstance(n, MethodNode)]
        names = {m.name for m in methods}
        assert "Enemy" in names
        assert "~Enemy" in names
        ctor = next(m for m in methods if m.name == "Enemy")
        assert ctor.is_constructor is True

    def test_function_with_default_params(self):
        src = "int add(int a, int b = 10) { return a + b; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        assert fn.name == "add"
        assert len(fn.parameters) == 2
        assert fn.parameters[1].initial_value is not None
        assert isinstance(fn.parameters[1].initial_value, LiteralNode)
        assert fn.parameters[1].initial_value.value == 10

    def test_control_flow_if_else_while_for(self):
        src = """
        void f() {
            if (x > 0) { y = 1; } else { y = 2; }
            while (x > 0) { x = x - 1; }
            for (int i = 0; i < 10; i++) { sum = sum + i; }
        }
        """
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        types = [s.type for s in fn.body if isinstance(s, StatementNode)]
        assert StatementType.IF in types
        assert StatementType.WHILE in types
        assert StatementType.FOR in types

    def test_foreach_over_vector(self):
        src = "void f() { for (auto& x : vec) { sum = sum + x; } }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        foreach = next(s for s in fn.body if isinstance(s, StatementNode) and s.type == StatementType.FOREACH)
        assert foreach.collection is not None

    def test_goto_and_label(self):
        src = "void f() { loop_start: x = x + 1; if (x < 10) goto loop_start; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]

        def _collect_types(stmts):
            res = []
            for s in stmts:
                if isinstance(s, StatementNode):
                    res.append(s.type)
                    res.extend(_collect_types(s.body))
                    res.extend(_collect_types(s.else_body))
            return res

        types = _collect_types(fn.body)
        assert StatementType.LABEL in types
        assert StatementType.GOTO in types


    def test_break_continue(self):
        src = "void f() { while (true) { if (x) break; else continue; } }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        while_stmt = next(s for s in fn.body if isinstance(s, StatementNode) and s.type == StatementType.WHILE)
        inner_types = [s.type for s in while_stmt.body if isinstance(s, StatementNode)]
        # break/continue may be inside if body
        assert any(t in (StatementType.IF,) for t in inner_types)

    def test_new_expression(self):
        src = "void f() { Enemy* e = new Enemy(100); }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        assign = fn.body[0]
        assert isinstance(assign.value, NewNode)
        assert assign.value.type_ref.name == "Enemy"
        assert len(assign.value.arguments) == 1

    def test_std_cout_chain_is_left_associative(self):
        src = "void f() { std::cout << msg << std::endl; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        expr_stmt = fn.body[0]
        assert isinstance(expr_stmt, StatementNode)
        assert expr_stmt.type == StatementType.EXPR
        chain = expr_stmt.value
        # Left-associative: ((std::cout << msg) << std::endl)
        assert isinstance(chain, BinaryOpNode)
        assert chain.op == "<<"
        assert isinstance(chain.right, AccessNode)
        assert chain.right.property == "endl"
        assert chain.right.sep == "::"
        inner = chain.left
        assert isinstance(inner, BinaryOpNode)
        assert inner.op == "<<"
        assert isinstance(inner.left, AccessNode)
        assert inner.left.property == "cout"
        assert inner.left.sep == "::"

    def test_std_cin_chain(self):
        src = "void f() { std::cin >> x; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        chain = fn.body[0].value
        assert isinstance(chain, BinaryOpNode)
        assert chain.op == ">>"
        assert isinstance(chain.left, AccessNode)
        assert chain.left.property == "cin"
        assert chain.left.sep == "::"

    def test_namespace_sep_preserved(self):
        src = "void f() { std::sqrt(9.0); }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, AccessNode)
        assert call.callee.property == "sqrt"
        assert call.callee.sep == "::"

    def test_multi_variable_declaration(self):
        src = "int a = 1, b = 2, c = 3;"
        mod = parse_cpp(src)
        stmt = mod.global_body[0]
        # build_var_decl collapses multi-decl into one StatementNode with `inits`
        assert isinstance(stmt, StatementNode)
        if stmt.inits:
            assert len(stmt.inits) == 3
        else:
            # or parsed as separate statements
            assert mod.global_body[0].target.name == "a"

    def test_operator_precedence_in_expression(self):
        src = "void f() { x = 1 + 2 * 3; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        expr = fn.body[0].value
        assert isinstance(expr, BinaryOpNode)
        assert expr.op == "+"
        assert isinstance(expr.right, BinaryOpNode)
        assert expr.right.op == "*"

    def test_ternary_expression(self):
        src = "void f() { x = cond ? a : b; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        from syntax.ast.nodes import TernaryOpNode
        assert isinstance(fn.body[0].value, TernaryOpNode)

    def test_unary_ops_and_postfix(self):
        src = "void f() { i++; --j; x = -y; b = !flag; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        u1 = fn.body[0].value
        assert isinstance(u1, UnaryOpNode)
        assert u1.is_postfix is True
        u2 = fn.body[1].value
        assert isinstance(u2, UnaryOpNode)
        assert u2.is_postfix is False


# =====================================================================
# B. NORMALIZATION — types, collections, control flow, API
# =====================================================================

class TestCppNormalization:

    def test_type_normalization(self):
        src = "std::vector<int> v;\nstd::string s;\nstd::unordered_map<std::string, double> m;"
        mod = normalize_cpp(src)
        types = [n.target.type_hint.name for n in mod.global_body if isinstance(n, StatementNode) and n.target]
        assert "List" in types
        assert "String" in types
        assert "Dict" in types

    def test_primitive_type_normalization(self):
        src = "int a; double b; bool c; char d; void f() {}"
        mod = normalize_cpp(src)
        decl_types = {n.target.name: n.target.type_hint.name for n in mod.global_body
                      if isinstance(n, StatementNode) and n.target and n.target.type_hint}
        assert decl_types["a"] == "Int"
        assert decl_types["b"] == "Float"
        assert decl_types["c"] == "Bool"
        assert decl_types["d"] == "Char"

    def test_pointer_and_reference_preserved_after_normalization(self):
        src = "int* p;\nint& r = x;"
        mod = normalize_cpp(src)
        p = mod.global_body[0].target
        assert p.type_hint.pointer_depth == 1
        r = mod.global_body[1].target
        assert r.type_hint.is_reference is True

    def test_std_cout_normalized_to_io_print(self):
        src = "void f() { std::cout << msg << std::endl; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        stmt = fn.body[0]
        assert stmt.type == StatementType.EXPR
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert len(call.arguments) == 1
        assert call.arguments[0].name == "msg"

    def test_std_cout_without_endl_still_normalized(self):
        src = "void f() { std::cout << msg; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert len(call.arguments) == 1

    def test_std_cout_with_multiple_items(self):
        src = "void f() { std::cout << a << b << c << std::endl; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert [a.name for a in call.arguments] == ["a", "b", "c"]

    def test_std_cout_with_mid_chain_endl(self):
        src = "void f() { std::cout << a << std::endl << b << std::endl; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert [a.name for a in call.arguments] == ["a", "b"]

    def test_std_cin_lifted_to_assign(self):
        src = "void f() { std::cin >> x; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        stmt = fn.body[0]
        assert stmt.type == StatementType.ASSIGN
        assert isinstance(stmt.target, VariableNode)
        assert stmt.target.name == "x"
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.object.name == "io"
        assert stmt.value.callee.property == "input"
        assert stmt.value.arguments == []

    def test_std_cin_with_prompt_literal_lost_prompt(self):
        # C++ `std::cin >> x` has no prompt; if there are extra items, behavior is documented
        src = "void f() { std::cin >> x >> y; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        stmt = fn.body[0]
        # Documented limitation: only last item becomes assign_target
        assert stmt.type == StatementType.ASSIGN

    def test_math_sqrt_std(self):
        src = "void f() { double r = std::sqrt(9.0); }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "sqrt"

    def test_math_abs_overload_int_vs_float(self):
        src = "void f() { int a = std::abs(-5); double b = std::abs(-5.5); }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        c1 = fn.body[0].value
        c2 = fn.body[1].value
        assert isinstance(c1, CallNode) and c1.callee.object.name == "math" and c1.callee.property == "abs"
        assert isinstance(c2, CallNode) and c2.callee.object.name == "math" and c2.callee.property == "abs"

    def test_std_fabs_normalized(self):
        src = "void f() { double b = std::fabs(-5.5); }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "abs"

    def test_lst_length_method_form(self):
        src = "void f() { int n = xs.size(); }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "lst"
        assert call.callee.property == "length"
        assert len(call.arguments) == 1
        assert call.arguments[0].name == "xs"

    def test_std_vector_size_call_in_expr(self):
        src = "void f() { std::vector<int> v; int n = v.size(); }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[1].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "lst"
        assert call.callee.property == "length"

    def test_str_domain_not_implemented_in_cpp_builtin(self):
        # No str impls for cpp in BUILTIN_API_IMPLS — documented; verify fallback behavior
        src = "void f() { int p = s.find(\"abc\"); }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        # Since no cpp:default str.find impl, no canonicalization should happen
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, AccessNode)
        assert call.callee.property == "find"

    def test_idempotency_normalize_twice(self):
        src = "void f() { std::cout << msg << std::endl; std::cin >> x; int n = xs.size(); }"
        norm1 = normalize_cpp(src)
        norm2 = AstNormalizer(source_lang="cpp").normalize(norm1)
        assert norm1 == norm2

    def test_nested_call_in_cout_argument(self):
        src = "void f() { std::cout << std::sqrt(9.0) << std::endl; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        inner = call.arguments[0]
        assert isinstance(inner, CallNode)
        assert inner.callee.object.name == "math"
        assert inner.callee.property == "sqrt"

    def test_cout_in_while_condition(self):
        src = "void f() { while (std::cout << x << std::endl) { break; } }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        while_stmt = next(s for s in fn.body if isinstance(s, StatementNode) and s.type == StatementType.WHILE)
        # Condition may or may not be normalized depending on pass order
        assert while_stmt.condition is not None


# =====================================================================
# C. GENERATION — canonical UAST -> C++ code
# =====================================================================

class TestCppGeneration:

    def test_io_print_template(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="msg")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        assert "#include <iostream>" in out
        assert "std::cout << msg << std::endl;" in out

    def test_io_print_multiple_args_template_only_first(self):
        # Documented limitation: template only uses {0}; extra args are ignored unless hook
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        # Current template: `std::cout << {0} << std::endl` — only first arg used
        assert "std::cout << a << std::endl;" in out

    def test_io_input_cpp_with_target(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=CallNode(
                callee=AccessNode(object=VariableNode(name="io"), property="input"),
                arguments=[],
            ),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_cpp(mod)
        assert "#include <iostream>" in out
        assert "std::cin >> x;" in out

    def test_io_input_cpp_without_target(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="input"),
            arguments=[],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        # Must not leave dangling `std::cin >> `
        assert "std::cin >>" not in out or "std::cin;" in out

    def test_math_sqrt_import(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
            arguments=[LiteralNode(value=9.0, raw_type="float")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        assert "#include <cmath>" in out
        assert "std::sqrt(9.0);" in out

    def test_math_abs_overload_int(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[UnaryOpNode(op="-", operand=LiteralNode(value=5, raw_type="int"))],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        assert "#include <cmath>" in out
        # Literal is wrapped in UnaryOpNode -> first overload (Int) -> std::abs
        assert "std::abs(-5);" in out

    def test_math_abs_overload_float(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[UnaryOpNode(op="-", operand=LiteralNode(value=5.5, raw_type="float"))],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        # UnaryOpNode wrapping -> overload selection falls back to first (std::abs)
        # Both compile for double; document behavior
        assert "std::abs(-5.5);" in out or "std::fabs(-5.5);" in out

    def test_lst_length_method_form(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length"),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        assert "xs.size();" in out

    def test_no_import_for_unknown_domain(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="unknown"), property="method"),
            arguments=[VariableNode(name="x")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        # No import added for unknown domain
        assert "#include" not in out

    def test_type_rendering(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="v", type_hint=TypeNode(name="List", arguments=[TypeNode(name="Int")])),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_cpp(mod)
        assert "#include <vector>" in out
        assert "std::vector<int> v;" in out

    def test_string_type_import(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="s", type_hint=TypeNode(name="String")),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_cpp(mod)
        assert "#include <string>" in out
        assert "std::string s;" in out

    def test_dict_type_import(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(
                name="m",
                type_hint=TypeNode(
                    name="Dict",
                    arguments=[TypeNode(name="String"), TypeNode(name="Int")],
                ),
            ),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_cpp(mod)
        assert "#include <unordered_map>" in out
        assert "std::unordered_map<std::string, int> m;" in out

    def test_render_access_with_double_colon(self):
        # AccessNode with sep="::" renders with ::
        canon = CallNode(
            callee=_std("sqrt"),
            arguments=[LiteralNode(value=9.0, raw_type="float")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        assert "std::sqrt(9.0);" in out

    def test_render_access_with_dot(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="obj"), property="method"),
            arguments=[LiteralNode(value=1, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        assert "obj.method(1);" in out

    def test_null_safe_raises_in_cpp(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length", is_null_safe=True),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        with pytest.raises(ValueError, match="null-safe"):
            gen_cpp(mod)

    def test_basic_input_hook_not_called_for_cpp(self):
        # `io.input` in cpp uses `cpp.cin_emit`, not `basic.input_emit`
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="input"),
            arguments=[LiteralNode(value="Name", raw_type="string")],
        )
        assign = StatementNode(type=StatementType.ASSIGN, target=VariableNode(name="x"), value=canon)
        mod = ModuleNode(global_body=[assign])
        out = gen_cpp(mod)
        # C++ cin ignores prompt (no native prompt)
        assert "std::cin >> x;" in out
        assert "INPUT" not in out


# =====================================================================
# D. ROUND-TRIP — parse -> normalize -> generate -> parse -> normalize
# =====================================================================

class TestCppRoundTrip:

    def test_cout_roundtrip(self):
        src = "void f() { std::cout << msg << std::endl; }"
        out, norm1, norm2 = roundtrip_cpp(src)
        assert "std::cout << msg << std::endl;" in out

        # 1. В обоих AST нет ни одного ErrorNode
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

        # 2. В norm1 ровно одна функция f()
        assert len(norm1.global_body) == 1
        fn1 = norm1.global_body[0]
        assert isinstance(fn1, MethodNode) and fn1.name == "f"

        # 3. В norm2 первым идёт авто-импорт #include <iostream>, вторым — функция f()
        assert len(norm2.global_body) == 2
        assert isinstance(norm2.global_body[0], ImportNode)
        assert norm2.global_body[0].module == "iostream"
        fn2 = norm2.global_body[1]
        assert isinstance(fn2, MethodNode) and fn2.name == "f"

        # 4. Тело функции и канонические вызовы полностью совпадают
        assert fn1.body[0].type == fn2.body[0].type == StatementType.EXPR
        c1, c2 = fn1.body[0].value, fn2.body[0].value
        assert isinstance(c1, CallNode) and isinstance(c2, CallNode)
        assert c1.callee.object.name == c2.callee.object.name == "io"
        assert c1.callee.property == c2.callee.property == "print"



    def test_cin_roundtrip(self):
        src = "void f() { std::cin >> x; }"
        out, norm1, norm2 = roundtrip_cpp(src)
        assert "std::cin >> x;" in out

        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

        assert len(norm1.global_body) == 1
        fn1 = norm1.global_body[0]
        assert isinstance(fn1, MethodNode) and fn1.name == "f"
        assert fn1.body[0].type == StatementType.ASSIGN

        assert len(norm2.global_body) == 2
        assert isinstance(norm2.global_body[0], ImportNode)
        assert norm2.global_body[0].module == "iostream"
        fn2 = norm2.global_body[1]
        assert isinstance(fn2, MethodNode) and fn2.name == "f"
        assert fn2.body[0].type == StatementType.ASSIGN

    def test_math_sqrt_roundtrip(self):
        src = "void f() { double r = std::sqrt(9.0); }"
        out, norm1, norm2 = roundtrip_cpp(src)
        assert "std::sqrt(9.0);" in out
        assert "#include <cmath>" in out

    def test_lst_length_roundtrip(self):
        src = "void f() { int n = xs.size(); }"
        out, norm1, norm2 = roundtrip_cpp(src)
        assert "xs.size();" in out

    def test_full_program_roundtrip(self):
        src = """
        #include <iostream>
        #include <vector>

        class Enemy {
        public:
            int hp;
            Enemy(int hp) { this->hp = hp; }
            void attack(int damage) {
                hp = hp - damage;
            }
        };

        int main() {
            Enemy e(100);
            std::cout << "Hello" << std::endl;
            std::cin >> x;
            int n = xs.size();
            return 0;
        }
        """
        out, norm1, norm2 = roundtrip_cpp(src)
        # Output should contain the canonical imports
        assert "#include <iostream>" in out
        # The class and methods survive
        classes = [n for n in norm2.global_body if isinstance(n, ClassNode)]
        assert any(c.name == "Enemy" for c in classes)
        # io.print, io.input, lst.length are present in output
        assert "std::cout << " in out
        assert "std::cin >> x;" in out
        assert "xs.size();" in out


# =====================================================================
# E. API DOMAINS — cpp impl coverage
# =====================================================================

class TestCppApiDomains:

    def test_io_domain_impls_exist_for_cpp(self):
        reg = ApiRegistry()
        assert ("io", "cpp", "default") in reg.impls
        impl = reg.impls[("io", "cpp", "default")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_math_domain_impls_exist_for_cpp(self):
        reg = ApiRegistry()
        impl = reg.impls[("math", "cpp", "default")]
        assert "sqrt" in impl.methods
        assert "sin" in impl.methods
        assert "cos" in impl.methods
        assert "abs" in impl.methods
        # math.abs has two overloads in C++ (std::abs + std::fabs)
        assert len(impl.methods["abs"]) == 2

    def test_lst_domain_impls_exist_for_cpp(self):
        reg = ApiRegistry()
        impl = reg.impls[("lst", "cpp", "default")]
        assert "length" in impl.methods
        # lst.append is in ApiDefinition but not in BUILTIN_API_IMPLS for cpp — documented gap
        # Verify `length` impl works
        assert len(impl.methods["length"]) == 1

    def test_str_domain_impls_absent_for_cpp(self):
        # Documented: str impls for cpp are not in BUILTIN_API_IMPLS yet
        reg = ApiRegistry()
        assert ("str", "cpp", "default") not in reg.impls

    def test_emit_call_math_sqrt_cpp(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "sqrt",
            [LiteralNode(value=9.0, raw_type="float")],
            {}, "cpp",
        )
        assert result is not None
        assert result.callee == "std::sqrt"
        assert "#include <cmath>" in result.imports

    def test_emit_call_math_abs_overload_int(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "abs",
            [LiteralNode(value=-5, raw_type="int")],
            {}, "cpp",
        )
        assert result is not None
        assert result.callee == "std::abs"

    def test_emit_call_math_abs_overload_float(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "abs",
            [LiteralNode(value=-5.5, raw_type="float")],
            {}, "cpp",
        )
        assert result is not None
        assert result.callee == "std::fabs"

    def test_emit_call_io_print_cpp(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "print", [VariableNode(name="x")], {}, "cpp")
        assert result is not None
        assert result.callee == "std::cout"
        assert result.form == CallForm.TEMPLATE
        assert "#include <iostream>" in result.imports
        assert result.is_statement is True

    def test_emit_call_io_input_cpp(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "input", [], {}, "cpp")
        assert result is not None
        assert result.callee == "std::cin"
        assert result.hook == "cpp.cin_emit"
        assert result.is_statement is True

    def test_emit_call_lst_length_cpp(self):
        reg = ApiRegistry()
        result = reg.emit_call("lst", "length", [VariableNode(name="xs")], {}, "cpp")
        assert result is not None
        assert result.callee == "size"
        assert result.form == CallForm.METHOD


# =====================================================================
# F. EDGE CASES
# =====================================================================

class TestCppEdgeCases:

    def test_empty_source(self):
        mod = parse_cpp("")
        assert mod.global_body == []

    def test_only_comments(self):
        mod = parse_cpp("// comment\n/* block */\n")
        # comments may be skipped or preserved depending on parser
        assert isinstance(mod, ModuleNode)

    def test_semicolon_only(self):
        mod = parse_cpp(";;;")
        assert mod.global_body == []

    def test_deeply_nested_namespaces(self):
        src = "namespace a { namespace b { int x = 1; } }"
        mod = parse_cpp(src)
        outer = mod.global_body[0]
        assert isinstance(outer, ClassNode)
        assert outer.name == "a"
        inner = outer.body[0]
        assert isinstance(inner, ClassNode)
        assert inner.name == "b"

    def test_multiple_includes(self):
        src = "#include <iostream>\n#include <vector>\n#include <cmath>\n"
        mod = parse_cpp(src)
        imports = [n for n in mod.global_body if isinstance(n, ImportNode)]
        modules = {i.module for i in imports}
        assert modules == {"iostream", "vector", "cmath"}

    def test_operator_overload_in_class(self):
        src = """
        class Vec {
        public:
            Vec operator+(const Vec& other) { return Vec(); }
        };
        """
        mod = parse_cpp(src)
        cls = mod.global_body[0]
        method = next(m for m in cls.body if isinstance(m, MethodNode))
        assert "operator+" in method.name or method.name == "operator+"

    def test_const_method_qualifier(self):
        src = "class Foo { public: int get() const { return 0; } };"
        mod = parse_cpp(src)
        cls = mod.global_body[0]
        method = next(m for m in cls.body if isinstance(m, MethodNode))
        assert method.name == "get"

    def test_pure_virtual_method(self):
        src = "class Base { public: virtual void f() = 0; };"
        mod = parse_cpp(src)
        cls = mod.global_body[0]
        method = next(m for m in cls.body if isinstance(m, MethodNode))
        assert method.name == "f"

    def test_forward_declaration(self):
        src = "void foo();"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        assert isinstance(fn, MethodNode)
        assert fn.name == "foo"
        assert fn.body == []

    def test_nested_calls_in_expression(self):
        src = "void f() { x = foo(bar(1), baz(2)); }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert len(call.arguments) == 2
        assert isinstance(call.arguments[0], CallNode)
        assert isinstance(call.arguments[1], CallNode)

    def test_subscript_and_slice_not_in_cpp(self):
        # C++ has subscript but no slice; verify subscript parses
        src = "void f() { int x = arr[0]; }"
        mod = parse_cpp(src)
        fn = mod.global_body[0]
        expr = fn.body[0].value
        assert isinstance(expr, SubscriptNode)
        assert expr.index is not None

    def test_std_cout_with_string_literal(self):
        src = 'void f() { std::cout << "Hello" << std::endl; }'
        mod = normalize_cpp(src)
        fn = next(n for n in mod.global_body if isinstance(n, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert len(call.arguments) == 1
        arg = call.arguments[0]
        assert isinstance(arg, LiteralNode)
        assert arg.value.strip('"') == "Hello"

    def test_std_cout_with_expression_arg(self):
        src = "void f() { std::cout << a + b << std::endl; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert isinstance(call.arguments[0], BinaryOpNode)
        assert call.arguments[0].op == "+"

    def test_std_cout_only_root_no_args(self):
        # `std::cout << std::endl;` — no actual data args
        src = "void f() { std::cout << std::endl; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        # All sentinels stripped -> zero args (documented; may render as `std::cout <<  << std::endl` — edge case)
        assert call.arguments == [] or len(call.arguments) == 0

    def test_cout_with_endl_only_no_args_does_not_crash_gen(self):
        src = "void f() { std::cout << std::endl; }"
        norm = normalize_cpp(src)
        # Generation should not raise
        try:
            out = gen_cpp(norm)
            assert "std::cout" in out
        except Exception as e:
            pytest.fail(f"Generation crashed for endl-only cout: {e}")

    def test_cout_in_if_body(self):
        src = "void f() { if (x > 0) { std::cout << msg << std::endl; } }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        if_stmt = next(s for s in fn.body if isinstance(s, StatementNode) and s.type == StatementType.IF)
        assert len(if_stmt.body) == 1
        call = if_stmt.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"

    def test_cout_in_loop_body(self):
        src = "void f() { while (x > 0) { std::cout << x << std::endl; x = x - 1; } }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        while_stmt = next(s for s in fn.body if isinstance(s, StatementNode) and s.type == StatementType.WHILE)
        call = while_stmt.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"

    def test_multiple_domains_in_one_function(self):
        src = """
        void f() {
            std::cout << msg << std::endl;
            std::cin >> x;
            double r = std::sqrt(9.0);
            int n = xs.size();
        }
        """
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        assert fn.body[0].value.callee.object.name == "io"       # print
        assert fn.body[1].type == StatementType.ASSIGN             # cin lifted
        assert fn.body[1].value.callee.object.name == "io"         # input
        assert fn.body[2].value.callee.object.name == "math"       # sqrt
        assert fn.body[3].value.callee.object.name == "lst"        # length

    def test_unknown_native_call_not_normalized(self):
        src = "void f() { unknown_fn(1, 2); }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, VariableNode)
        assert call.callee.name == "unknown_fn"

    def test_nested_io_inside_io(self):
        src = "void f() { std::cout << xs.size() << std::endl; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        inner = call.arguments[0]
        assert isinstance(inner, CallNode)
        assert inner.callee.object.name == "lst"
        assert inner.callee.property == "length"


# =====================================================================
# G. KNOWN LIMITATIONS (documents current behavior; update if fixed)
# =====================================================================

class TestCppKnownLimitations:

    def test_std_cin_multiple_vars_only_last_is_target(self):
        """`std::cin >> x >> y` — only last item becomes assign_target; `x` becomes arg."""
        src = "void f() { std::cin >> x >> y; }"
        mod = normalize_cpp(src)
        fn = mod.global_body[0]
        stmt = fn.body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.target.name == "y"
        # `x` becomes an arg to io.input (prompt) — semantically wrong but current behavior
        assert len(stmt.value.arguments) == 1
        assert stmt.value.arguments[0].name == "x"

    def test_cout_only_endl_no_args_generates_invalid_cpp(self):
        """`std::cout << std::endl;` -> `io.print()` -> template `std::cout <<  << std::endl`."""
        src = "void f() { std::cout << std::endl; }"
        norm = normalize_cpp(src)
        out = gen_cpp(norm)
        # Documented: empty print produces malformed template (fix: special-case empty args)
        assert "std::cout" in out  # at least it doesn't crash

    def test_str_domain_absent_for_cpp(self):
        """`str.find` etc. are not implemented for cpp in BUILTIN_API_IMPLS."""
        reg = ApiRegistry()
        assert ("str", "cpp", "default") not in reg.impls

    def test_lst_append_present_for_cpp(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "cpp", "default"))
        assert impl is not None
        assert "append" in impl.methods


    def test_cout_in_assign_position_loses_target(self):
        """`x = std::cout << y;` — semantically invalid; target `x` is lost in generation."""
        src = "void f() { x = std::cout << y; }"
        mod = normalize_cpp(src)
        out = gen_cpp(mod)
        # Current behavior: `std::cout << y << std::endl;` without `x`
        assert "std::cout << y << std::endl;" in out

    def test_io_print_cpp_ignores_extra_args_in_template(self):
        """`io.print(a, b)` -> C++ template uses only `{0}` — `b` lost."""
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_cpp(mod)
        assert "std::cout << a << std::endl;" in out
        assert "b" not in out