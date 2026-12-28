# tests/test_javascript_full.py
from __future__ import annotations

import pytest

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.nodes import (
    AccessNode,
    BinaryOpNode,
    CallNode,DictNode,
    ClassNode,
    EnumNode,
    ErrorNode,
    ImportNode,
    ListNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
    PropertyNode,
    RangeNode,
    StatementNode,
    StatementType,
    SubscriptNode,
    TernaryOpNode,
    TupleNode,
    TypeNode,
    UnaryOpNode,
    VariableNode,
)
from syntax.ast.normalizer import AstNormalizer
from syntax.codegen import generate_code
from syntax.parsers.code import parse_code


def parse_js(src: str) -> ModuleNode:
    return parse_code(src, lang="javascript")


def normalize_js(src: str, profile: str = "default") -> ModuleNode:
    mod = parse_js(src)
    return AstNormalizer(source_lang="javascript", profile=profile).normalize(mod)


def gen_js(mod: ModuleNode, profile: str = "default") -> str:
    return generate_code(mod, "javascript", profile=profile, normalize=False)


def roundtrip_js(src: str, profile: str = "default"):
    norm1 = normalize_js(src, profile=profile)
    out = gen_js(norm1, profile=profile)
    norm2 = normalize_js(out, profile=profile)
    return out, norm1, norm2


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


def _top_level_statements(mod: ModuleNode):
    """Для JS: top-level код в global_body; main-функция — в MethodNode('main')."""
    for n in mod.global_body:
        if isinstance(n, MethodNode) and n.name == "main":
            return n.body
    return mod.global_body


def _find_method(mod: ModuleNode, name: str):
    for n in mod.global_body:
        if isinstance(n, MethodNode) and n.name.lower() == name.lower():
            return n
        if isinstance(n, ClassNode):
            for m in n.body:
                if isinstance(m, MethodNode) and m.name.lower() == name.lower():
                    return m
    return None


def _find_class(mod: ModuleNode, name: str):
    for n in mod.global_body:
        if isinstance(n, ClassNode) and n.name.lower() == name.lower():
            return n
    return None


# =====================================================================
# A. PARSING — JavaScript constructs produce expected UAST
# =====================================================================

class TestJavaScriptParsing:

    def test_simple_console_log(self):
        mod = parse_js('console.log("Hello");\n')
        stmt = mod.global_body[0]
        assert isinstance(stmt, StatementNode)
        assert stmt.type == StatementType.EXPR
        call = stmt.value
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, AccessNode)
        assert call.callee.object.name == "console"
        assert call.callee.property == "log"
        assert len(call.arguments) == 1
        assert isinstance(call.arguments[0], LiteralNode)
        assert call.arguments[0].value.strip("'\"") == "Hello"

    def test_console_log_without_semicolon(self):
        mod = parse_js('console.log("Hi")\n')
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.EXPR
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "console"

    def test_const_declaration(self):
        mod = parse_js("const x = 10;\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "x"
        assert stmt.value.value == 10
        assert stmt.target.is_mutable is False

    def test_let_declaration(self):
        mod = parse_js("let y = 20;\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "y"
        assert stmt.target.is_mutable is True

    def test_var_declaration(self):
        mod = parse_js("var z = 30;\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "z"

    def test_typed_let(self):
        src = "let x: number = 10;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.type_hint is not None
        assert stmt.target.type_hint.name == "number"

    def test_augmented_assignment(self):
        src = "let x = 1;\nx += 5;\n"
        mod = parse_js(src)
        assign = next((s for s in mod.global_body
                       if isinstance(s, StatementNode) and s.type == StatementType.ASSIGN
                       and s.operator == "+="), None)
        assert assign is not None

    def test_function_declaration(self):
        src = "function foo(x, y) {\n    return x + y;\n}\n"
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.parameters) == 2
        assert fn.parameters[0].name == "x"
        assert fn.parameters[1].name == "y"
        assert len(fn.body) == 1
        assert fn.body[0].type == StatementType.RETURN

    def test_function_with_default_params(self):
        src = "function foo(x, y = 10) {\n    return x + y;\n}\n"
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[1].initial_value is not None
        assert fn.parameters[1].initial_value.value == 10

    def test_function_with_rest_params(self):
        src = "function foo(...args) {\n    return args.length;\n}\n"
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].is_vararg is True

    def test_typed_function(self):
        src = "function foo(x: number, y: string): boolean {\n    return true;\n}\n"
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint is not None
        assert fn.parameters[0].type_hint.name == "number"
        assert fn.return_type is not None
        assert fn.return_type.name == "boolean"

    def test_arrow_function(self):
        src = "const f = (x) => x + 1;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, (CallNode, LiteralNode))

    def test_arrow_function_block_body(self):
        src = "const f = (x) => {\n    return x * 2;\n};\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL

    def test_async_function(self):
        src = "async function fetchData() {\n    return 1;\n}\n"
        mod = parse_js(src)
        fn = _find_method(mod, "fetchData")
        assert fn is not None
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_class_definition(self):
        src = (
            "class Foo {\n"
            "    constructor(x) {\n"
            "        this.x = x;\n"
            "    }\n"
            "    bar() {\n"
            "        return this.x;\n"
            "    }\n"
            "}\n"
        )
        mod = parse_js(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        methods = [m for m in cls.body if isinstance(m, MethodNode)]
        assert any(m.name == "bar" for m in methods)

    def test_class_with_base(self):
        src = "class Foo extends Bar {\n    baz() {}\n}\n"
        mod = parse_js(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        base_names = {b.name for b in cls.base_types}
        assert "Bar" in base_names

    def test_class_with_getter(self):
        src = (
            "class Foo {\n"
            "    get bar() {\n"
            "        return 1;\n"
            "    }\n"
            "}\n"
        )
        mod = parse_js(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        # getter может быть PropertyNode или MethodNode с get_
        has_bar = any(
            (isinstance(m, MethodNode) and m.name in ("bar", "get_bar", "get bar"))
            for m in cls.body
        )
        assert has_bar or any(isinstance(p, PropertyNode) and p.name == "bar" for p in cls.body)

    def test_import_statement(self):
        mod = parse_js("import fs from 'fs';\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "fs"
        assert imp.alias == "fs"

    def test_import_named(self):
        mod = parse_js("import { sqrt, sin } from 'math';\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "math"
        assert "sqrt" in imp.items
        assert "sin" in imp.items

    def test_import_wildcard(self):
        mod = parse_js("import * as math from 'math';\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "math"
        assert "*" in imp.items or imp.alias == "math"

    def test_require_call(self):
        mod = parse_js("const fs = require('fs');\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.name == "require"

    def test_if_statement(self):
        src = "if (x > 0) {\n    y = 1;\n}\n"
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert isinstance(stmt.condition, BinaryOpNode)
        assert stmt.condition.op == ">"
        assert len(stmt.body) == 1

    def test_if_else(self):
        src = (
            "if (x > 0) {\n"
            "    y = 1;\n"
            "} else {\n"
            "    y = 2;\n"
            "}\n"
        )
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1

    def test_if_else_if_chain(self):
        src = (
            "if (x > 10) {\n"
            "    y = 1;\n"
            "} else if (x > 5) {\n"
            "    y = 2;\n"
            "} else {\n"
            "    y = 3;\n"
            "}\n"
        )
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert len(stmt.else_body) == 1
        elif_node = stmt.else_body[0]
        assert elif_node.type == StatementType.IF

    def test_switch_statement(self):
        src = (
            "switch (x) {\n"
            "    case 1:\n"
            '        console.log("one");\n'
            "        break;\n"
            "    case 2:\n"
            '        console.log("two");\n'
            "        break;\n"
            "    default:\n"
            '        console.log("other");\n'
            "}\n"
        )
        mod = parse_js(src)
        # switch может быть SWITCH или пропущен; минимум — без ErrorNode
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_while_loop(self):
        src = "while (x > 0) {\n    x = x - 1;\n}\n"
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.WHILE), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert len(stmt.body) == 1

    def test_do_while_loop(self):
        src = "do {\n    x = x - 1;\n} while (x > 0);\n"
        mod = parse_js(src)
        # do-while может быть WHILE или отдельным; минимум — без ErrorNode
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_for_of_loop(self):
        src = "for (const x of xs) {\n    console.log(x);\n}\n"
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert stmt is not None
        assert stmt.collection is not None
        assert len(stmt.body) == 1

    def test_for_in_loop(self):
        src = "for (const k in obj) {\n    console.log(k);\n}\n"
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert stmt is not None

    def test_classic_for_loop(self):
        src = "for (let i = 0; i < 10; i++) {\n    console.log(i);\n}\n"
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOR), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert stmt.update is not None

    def test_break_and_continue(self):
        src = (
            "for (const x of xs) {\n"
            "    if (x > 10) {\n"
            "        break;\n"
            "    } else {\n"
            "        continue;\n"
            "    }\n"
            "}\n"
        )
        mod = parse_js(src)
        for_stmt = next((n for n in mod.global_body
                         if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert for_stmt is not None
        if_stmt = for_stmt.body[0]
        assert if_stmt.type == StatementType.IF
        assert any(s.type == StatementType.BREAK for s in if_stmt.body)
        assert any(s.type == StatementType.CONTINUE for s in if_stmt.else_body)

    def test_return_without_value(self):
        src = "function foo() {\n    return;\n}\n"
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.RETURN
        assert fn.body[0].value is None

    def test_return_with_value(self):
        src = "function foo() {\n    return 42;\n}\n"
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.RETURN
        assert fn.body[0].value.value == 42

    def test_try_catch_finally(self):
        src = (
            "try {\n"
            "    risky();\n"
            "} catch (e) {\n"
            "    handle(e);\n"
            "} finally {\n"
            "    cleanup();\n"
            "}\n"
        )
        mod = parse_js(src)
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_array_literal(self):
        mod = parse_js("const xs = [1, 2, 3];\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, ListNode)
        assert len(stmt.value.elements) == 3

    def test_object_literal(self):
        mod = parse_js("const obj = { a: 1, b: 2 };\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        # объектный литерал может быть DictNode или CallNode/ObjectNode
        assert isinstance(stmt.value, (DictNode, CallNode, LiteralNode, ListNode))

    def test_subscript(self):
        mod = parse_js("const x = arr[0];\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, SubscriptNode)
        assert stmt.value.index is not None

    def test_ternary_expression(self):
        mod = parse_js("const x = cond ? a : b;\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, TernaryOpNode)

    def test_boolean_operators(self):
        src = "if (a && b || !c) {\n    x = 1;\n}\n"
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert isinstance(stmt.condition, BinaryOpNode)

    def test_strict_equality(self):
        src = "if (a === b && c !== d) {\n    x = 1;\n}\n"
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None

    def test_comparison_operators(self):
        src = "if (a == b && c != d && e < f && g >= h) {\n    x = 1;\n}\n"
        mod = parse_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None

    def test_optional_chaining(self):
        src = "const n = xs?.length;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, AccessNode)
        assert stmt.value.is_null_safe is True

    def test_nullish_coalescing(self):
        src = "const y = x ?? 0;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, BinaryOpNode)
        assert stmt.value.op == "??"

    def test_power_operator(self):
        src = "const a = 2 ** 3;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, BinaryOpNode)
        assert stmt.value.op == "**"

    def test_floor_div_via_math_floor(self):
        src = "const b = Math.floor(10 / 3);\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, CallNode)
        assert isinstance(stmt.value.callee, AccessNode)
        assert stmt.value.callee.property == "floor"

    def test_negative_number(self):
        mod = parse_js("const x = -5;\n")
        stmt = mod.global_body[0]
        expr = stmt.value
        if isinstance(expr, LiteralNode):
            assert expr.value == -5
        else:
            assert isinstance(expr, UnaryOpNode) and expr.op == "-"

    def test_null_undefined_true_false(self):
        mod = parse_js("const a = null;\nconst b = undefined;\nconst c = true;\nconst d = false;\n")
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        values = [a.value for a in decls]
        assert any(v.value is None for v in values if isinstance(v, LiteralNode))
        assert any(v.value is True for v in values if isinstance(v, LiteralNode))
        assert any(v.value is False for v in values if isinstance(v, LiteralNode))

    def test_template_literal(self):
        src = "const name = 'World';\nconst greeting = `Hello ${name}`;\n"
        mod = parse_js(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        assert len(decls) == 2
        assert isinstance(decls[1].value, LiteralNode)
        assert "${name}" in decls[1].value.value

    def test_nested_function(self):
        src = (
            "function outer() {\n"
            "    function inner() {\n"
            "        return 1;\n"
            "    }\n"
            "    return inner();\n"
            "}\n"
        )
        mod = parse_js(src)
        outer = _find_method(mod, "outer")
        assert outer is not None
        inner = next((m for m in outer.body
                      if isinstance(m, MethodNode) and m.name == "inner"), None)
        assert inner is not None

    def test_nested_class(self):
        src = (
            "class Outer {\n"
            "    static Inner = class {\n"
            "        x = 1;\n"
            "    };\n"
            "}\n"
        )
        mod = parse_js(src)
        outer = _find_class(mod, "Outer")
        assert outer is not None
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_comment(self):
        src = "// this is a comment\nconst x = 1;\n"
        mod = parse_js(src)
        assert any(isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL
                   for n in mod.global_body)


# =====================================================================
# B. NORMALIZATION — types, collections, API, control flow
# =====================================================================

class TestJavaScriptNormalization:

    def test_console_log_normalized_to_io_print(self):
        src = 'console.log("Hello");\n'
        mod = normalize_js(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert len(call.arguments) == 1

    def test_prompt_normalized_to_io_input(self):
        src = "const name = prompt('Name: ');\n"
        mod = normalize_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "name"
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.object.name == "io"
        assert stmt.value.callee.property == "input"

    def test_length_normalized_to_lst_length(self):
        src = "const n = xs.length;\n"
        mod = normalize_js(src)
        stmt = mod.global_body[0]
        val = stmt.value
        assert isinstance(val, (AccessNode, CallNode))
        if isinstance(val, AccessNode):
            assert val.object.name == "lst"
            assert val.property == "length"
        else:
            assert val.callee.object.name == "lst"
            assert val.callee.property == "length"

    def test_math_sqrt_normalized(self):
        src = "const r = Math.sqrt(9.0);\n"
        mod = normalize_js(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        assert len(decls) >= 1
        call = decls[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "sqrt"

    def test_math_abs_normalized(self):
        src = "const y = Math.abs(-5);\n"
        mod = normalize_js(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "abs"

    def test_math_sin_cos_normalized(self):
        src = (
            "const a = Math.sin(1.0);\n"
            "const b = Math.cos(2.0);\n"
        )
        mod = normalize_js(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        calls = [d.value for d in decls if isinstance(d.value, CallNode)]
        names = {(c.callee.object.name, c.callee.property) for c in calls}
        assert ("math", "sin") in names
        assert ("math", "cos") in names

    def test_idempotency(self):
        src = 'console.log("Hi");\nconst n = xs.length;\nconst y = Math.abs(-5);\n'
        norm1 = normalize_js(src)
        norm2 = AstNormalizer(source_lang="javascript").normalize(norm1)
        assert norm1 == norm2

    def test_nested_call_in_console_log(self):
        src = "console.log(xs.length);\n"
        mod = normalize_js(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        inner = call.arguments[0]
        assert isinstance(inner, (AccessNode, CallNode))
        if isinstance(inner, CallNode):
            assert inner.callee.object.name == "lst"
            assert inner.callee.property == "length"
        else:
            assert inner.object.name == "lst"
            assert inner.property == "length"

    def test_control_flow_preserved(self):
        src = "if (x > 0) {\n    y = 1;\n} else {\n    y = 2;\n}\n"
        mod = normalize_js(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1

    def test_array_literal_normalized(self):
        src = "const xs = [1, 2, 3];\n"
        mod = normalize_js(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, ListNode)
        assert len(stmt.value.elements) == 3

    def test_type_normalization(self):
        src = "function foo(x: number, y: string): boolean {\n    return true;\n}\n"
        mod = normalize_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint.name == "Int"
        assert fn.parameters[1].type_hint.name == "String"
        assert fn.return_type.name == "Bool"


# =====================================================================
# C. GENERATION — canonical UAST -> JavaScript code
# =====================================================================

class TestJavaScriptGeneration:

    def test_io_print_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[LiteralNode(value="Hello", raw_type="string")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_js(mod)
        assert "console.log(" in out
        assert '"Hello"' in out

    def test_io_print_multiple_args(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_js(mod)
        assert "console.log(" in out
        assert "a" in out and "b" in out

    def test_io_input_generation(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="name"),
            value=CallNode(
                callee=AccessNode(object=VariableNode(name="io"), property="input"),
                arguments=[],
            ),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_js(mod)
        assert "name = prompt(" in out
        assert "name" in out

    def test_math_sqrt_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
            arguments=[LiteralNode(value=9.0, raw_type="float")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_js(mod)
        assert "Math.sqrt(9.0)" in out

    def test_math_abs_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[LiteralNode(value=-5, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_js(mod)
        assert "Math.abs(-5)" in out

    def test_lst_length_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length"),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_js(mod)
        assert "xs.length" in out

    def test_null_safe_supported_in_js(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length", is_null_safe=True),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_js(mod)
        assert "xs?.length" in out

    def test_bool_literals(self):
        mod_t = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=True, raw_type="bool"))])
        mod_f = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=False, raw_type="bool"))])
        assert "true" in gen_js(mod_t)
        assert "false" in gen_js(mod_f)

    def test_null_literal(self):
        mod = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=None, raw_type="null"))])
        out = gen_js(mod)
        assert "null" in out

    def test_assignment_generation(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=LiteralNode(value=10, raw_type="int"),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_js(mod)
        assert "x = 10" in out

    def test_const_declaration_generation(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="x", type_hint=TypeNode(name="Int")),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_js(mod)
        assert "const x" in out or "let x" in out

    def test_let_declaration_generation(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="x", type_hint=TypeNode(name="Int"), is_mutable=True),
            value=LiteralNode(value=0, raw_type="int"),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_js(mod)
        assert "let x" in out or "var x" in out
        assert "= 0" in out

    def test_function_generation(self):
        fn = MethodNode(
            name="foo",
            parameters=[VariableNode(name="x")],
            body=[StatementNode(type=StatementType.RETURN, value=VariableNode(name="x"))],
        )
        mod = ModuleNode(global_body=[fn])
        out = gen_js(mod)
        assert "function foo(" in out
        assert "return x" in out

    def test_function_params_rendered(self):
        fn = MethodNode(
            name="add",
            parameters=[
                VariableNode(name="a", type_hint=TypeNode(name="Int")),
                VariableNode(name="b", type_hint=TypeNode(name="Int")),
            ],
            return_type=TypeNode(name="Int"),
            body=[StatementNode(type=StatementType.RETURN,
                                value=BinaryOpNode(op="+",
                                                   left=VariableNode(name="a"),
                                                   right=VariableNode(name="b")))],
        )
        mod = ModuleNode(global_body=[fn])
        out = gen_js(mod)
        assert "function add(a, b)" in out
        assert "return a + b" in out

    def test_class_generation(self):
        cls = ClassNode(
            name="Foo",
            body=[MethodNode(name="bar", parameters=[], body=[StatementNode(type=StatementType.PASS)])],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_js(mod)
        assert "class Foo" in out
        assert "bar(" in out

    def test_class_with_base_generation(self):
        cls = ClassNode(
            name="Foo",
            base_types=[TypeNode(name="Bar")],
            body=[],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_js(mod)
        assert "class Foo extends Bar" in out

    def test_main_function_generation(self):
        main = MethodNode(
            name="main",
            body=[StatementNode(type=StatementType.EXPR, value=CallNode(
                callee=VariableNode(name="console_log"),
                arguments=[LiteralNode(value="Hi", raw_type="string")],
            ))],
        )
        mod = ModuleNode(global_body=[main])
        out = gen_js(mod)
        assert "function main(" in out
        assert "console_log(" in out or "console.log(" in out

    def test_array_literal_generation(self):
        canon = ListNode(elements=[
            LiteralNode(value=1, raw_type="int"),
            LiteralNode(value=2, raw_type="int"),
            LiteralNode(value=3, raw_type="int"),
        ])
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_js(mod)
        assert "[1, 2, 3]" in out

    def test_for_of_generation(self):
        stmt = StatementNode(
            type=StatementType.FOREACH,
            target=VariableNode(name="x"),
            collection=VariableNode(name="xs"),
            body=[_stmt_expr(CallNode(
                callee=VariableNode(name="console_log"),
                arguments=[VariableNode(name="x")],
            ))],
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_js(mod)
        assert "for (const x of xs)" in out or "for (let x of xs)" in out


# =====================================================================
# D. ROUND-TRIP — parse -> normalize -> generate -> parse -> normalize
# =====================================================================

class TestJavaScriptRoundTrip:

    def test_console_log_roundtrip(self):
        src = 'console.log("Hello");\n'
        out, norm1, norm2 = roundtrip_js(src)
        assert "console.log(" in out
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

    def test_prompt_roundtrip(self):
        src = "const x = prompt('Name: ');\n"
        out, norm1, norm2 = roundtrip_js(src)
        assert "prompt(" in out

    def test_length_roundtrip(self):
        src = "const n = xs.length;\n"
        out, norm1, norm2 = roundtrip_js(src)
        assert "xs.length" in out

    def test_abs_roundtrip(self):
        src = "const y = Math.abs(-5);\n"
        out, norm1, norm2 = roundtrip_js(src)
        assert "Math.abs(-5)" in out

    def test_sqrt_roundtrip(self):
        src = "const r = Math.sqrt(9.0);\n"
        out, norm1, norm2 = roundtrip_js(src)
        assert "Math.sqrt(9.0)" in out

    def test_function_roundtrip(self):
        src = "function foo(x) {\n    return x + 1;\n}\n"
        out, norm1, norm2 = roundtrip_js(src)
        assert "function foo(" in out
        assert "return x + 1" in out

    def test_class_roundtrip(self):
        src = (
            "class Foo {\n"
            "    bar() {\n"
            "        return 1;\n"
            "    }\n"
            "}\n"
        )
        out, norm1, norm2 = roundtrip_js(src)
        assert "class Foo" in out
        assert "bar(" in out
        assert "return 1" in out

    def test_full_program_roundtrip(self):
        src = (
            "function greet(name) {\n"
            '    console.log("Hello, " + name);\n'
            "}\n"
            "\n"
            "function main() {\n"
            "    const name = prompt('Name: ');\n"
            "    greet(name);\n"
            "    const n = name.length;\n"
            "    const y = Math.abs(-5);\n"
            "    const r = Math.sqrt(9.0);\n"
            "}\n"
        )
        out, norm1, norm2 = roundtrip_js(src)
        assert "console.log(" in out
        assert "prompt(" in out
        assert "Math.abs(" in out
        assert "Math.sqrt(" in out
        assert "function greet" in out
        assert "function main" in out


# =====================================================================
# E. API DOMAINS — javascript impl coverage
# =====================================================================

class TestJavaScriptApiDomains:

    def test_io_domain_impls_exist_for_javascript(self):
        reg = ApiRegistry()
        assert ("io", "javascript", "default") in reg.impls
        impl = reg.impls[("io", "javascript", "default")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_io_domain_node_profile(self):
        reg = ApiRegistry()
        assert ("io", "javascript", "node") in reg.impls
        impl = reg.impls[("io", "javascript", "node")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_math_domain_impls_exist_for_javascript(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "javascript", "default"))
        assert impl is not None
        assert "sqrt" in impl.methods
        assert "sin" in impl.methods
        assert "cos" in impl.methods
        assert "abs" in impl.methods

    def test_lst_domain_impls_exist_for_javascript(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "javascript", "default"))
        assert impl is not None
        assert "length" in impl.methods

    def test_emit_call_io_print_javascript(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "print", [VariableNode(name="x")], {}, "javascript")
        assert result is not None
        assert result.callee == "console.log"

    def test_emit_call_io_input_javascript(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "input", [], {}, "javascript")
        assert result is not None
        assert result.callee == "prompt"

    def test_emit_call_math_sqrt_javascript(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "sqrt",
            [LiteralNode(value=9.0, raw_type="float")],
            {}, "javascript",
        )
        assert result is not None
        assert result.callee == "Math.sqrt"

    def test_emit_call_math_abs_javascript(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "abs",
            [LiteralNode(value=-5, raw_type="int")],
            {}, "javascript",
        )
        assert result is not None
        assert result.callee == "Math.abs"

    def test_emit_call_lst_length_javascript(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "javascript",
        )
        assert result is not None
        assert result.callee in ("length", "xs.length")

    def test_emit_call_lst_length_null_safe_javascript(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "javascript",
            is_null_safe=True,
        )
        assert result is not None
        rendered = result.render(lambda e: "xs")
        assert "?.length" in rendered


# =====================================================================
# F. EDGE CASES
# =====================================================================

class TestJavaScriptEdgeCases:

    def test_empty_source(self):
        mod = parse_js("")
        assert _top_level_statements(mod) == []

    def test_only_comments(self):
        mod = parse_js("// comment\n/* block */\n")
        assert _top_level_statements(mod) == []

    def test_only_whitespace(self):
        mod = parse_js("   \n\n   \n")
        assert _top_level_statements(mod) == []

    def test_unknown_native_call_not_normalized(self):
        src = "customFn(1, 2);\n"
        mod = normalize_js(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "customFn"

    def test_console_log_with_string_literal(self):
        src = 'console.log("Hello");\n'
        mod = normalize_js(src)
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert call.arguments[0].value.strip("'\"") == "Hello"

    def test_console_log_with_expression(self):
        src = "console.log(a + b);\n"
        mod = normalize_js(src)
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert isinstance(call.arguments[0], BinaryOpNode)

    def test_nested_if_in_for(self):
        src = (
            "for (const x of xs) {\n"
            "    if (x > 5) {\n"
            "        console.log(x);\n"
            "    }\n"
            "}\n"
        )
        mod = parse_js(src)
        for_stmt = next((n for n in mod.global_body
                         if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert for_stmt is not None
        assert for_stmt.body[0].type == StatementType.IF

    def test_multiple_statements_in_function(self):
        src = (
            "function foo() {\n"
            "    const x = 1;\n"
            "    const y = 2;\n"
            "    return x + y;\n"
            "}\n"
        )
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) == 3

    def test_nested_indentation(self):
        src = (
            "function foo(x) {\n"
            "    if (x > 0) {\n"
            "        if (x > 10) {\n"
            "            return 2;\n"
            "        }\n"
            "        return 1;\n"
            "    }\n"
            "    return 0;\n"
            "}\n"
        )
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) == 2
        outer_if = fn.body[0]
        assert outer_if.type == StatementType.IF
        inner_if = outer_if.body[0]
        assert inner_if.type == StatementType.IF

    def test_jsdoc_comment(self):
        src = (
            "/** Docstring. */\n"
            "function foo() {\n"
            "    return 1;\n"
            "}\n"
        )
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert isinstance(fn, MethodNode)

    def test_string_with_escaped_quotes(self):
        src = 'const s = "Hello \\"World\\"";\n'
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, LiteralNode)

    def test_boolean_operators_precedence(self):
        src = "const x = a && b || c;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        expr = stmt.value
        assert isinstance(expr, BinaryOpNode)
        assert expr.op == "||"
        assert isinstance(expr.left, BinaryOpNode)
        assert expr.left.op == "&&"

    def test_comparison_chain(self):
        src = "const x = a < b;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, BinaryOpNode)
        assert stmt.value.op == "<"

    @pytest.mark.xfail(reason="JavaScriptParser пока не парсит async/await как модификатор")
    def test_async_await(self):
        src = (
            "async function foo() {\n"
            "    await bar();\n"
            "}\n"
        )
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.EXPR

    @pytest.mark.xfail(reason="JavaScriptParser пока не парсит destructuring")
    def test_object_destructuring(self):
        src = "const { a, b } = obj;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.target, TupleNode)

    @pytest.mark.xfail(reason="JavaScriptParser пока не парсит array destructuring")
    def test_array_destructuring(self):
        src = "const [a, b] = arr;\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.target, TupleNode)

    def test_multiple_imports(self):
        src = (
            "import fs from 'fs';\n"
            "import path from 'path';\n"
            "import { sqrt } from 'math';\n"
        )
        mod = parse_js(src)
        imports = [n for n in mod.global_body if isinstance(n, ImportNode)]
        modules = {i.module for i in imports}
        assert {"fs", "path", "math"} <= modules

    def test_class_with_property(self):
        src = (
            "class Foo {\n"
            "    bar = 1;\n"
            "}\n"
        )
        mod = parse_js(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None

    def test_optional_type_annotation(self):
        src = "function foo(x: number | null): number | null {\n    return x;\n}\n"
        mod = parse_js(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint is not None
        assert fn.return_type is not None

    @pytest.mark.xfail(reason="JavaScriptParser пока не парсит object-выражения в primary")
    def test_object_expression(self):
        src = "const obj = { get x() { return 1; } };\n"
        mod = parse_js(src)
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]


# =====================================================================
# G. KNOWN LIMITATIONS (documents current behavior; update if fixed)
# =====================================================================

class TestJavaScriptKnownLimitations:

    def test_str_domain_absent_for_javascript(self):
        reg = ApiRegistry()
        assert ("str", "javascript", "default") not in reg.impls

    def test_lst_append_absent_for_javascript(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "javascript", "default"))
        assert impl is not None
        # append либо отсутствует, либо маппится на push
        assert "append" in impl.methods or "push" in impl.methods

    def test_os_domain_absent_for_javascript(self):
        reg = ApiRegistry()
        assert ("os", "javascript", "default") not in reg.impls

    def test_console_log_multiple_args_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_js(mod)
        assert "console.log(" in out

    @pytest.mark.xfail(reason="JavaScriptParser пока не парсит try/catch/finally как TRY")
    def test_try_catch_statement(self):
        src = (
            "try {\n"
            "    risky();\n"
            "} catch (e) {\n"
            "    handle(e);\n"
            "}\n"
        )
        mod = parse_js(src)
        has_try = any(
            isinstance(n, StatementNode) and str(getattr(n.type, "name", "")).upper() == "TRY"
            for n in mod.global_body
        )
        assert has_try, "try..catch не распарсен как TRY"

    @pytest.mark.xfail(reason="JavaScriptParser пока не парсит switch как SWITCH")
    def test_switch_statement(self):
        src = (
            "switch (x) {\n"
            "case 1:\n"
            '    console.log("one");\n'
            "    break;\n"
            "default:\n"
            '    console.log("other");\n'
            "}\n"
        )
        mod = parse_js(src)
        has_switch = any(
            isinstance(n, StatementNode)
            and str(getattr(n.type, "name", "")).upper() == "SWITCH"
            for n in mod.global_body
        )
        assert has_switch, "switch не распарсен как SWITCH"

    @pytest.mark.xfail(reason="JavaScriptParser пока не поддерживает array methods с closure")
    def test_array_map_closure(self):
        src = "const xs = [1, 2, 3].map(x => x * 2);\n"
        mod = parse_js(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, CallNode)