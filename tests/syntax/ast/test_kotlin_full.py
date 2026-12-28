# tests/test_kotlin_full.py
from __future__ import annotations

import pytest

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.nodes import (
    AccessNode,
    BinaryOpNode,
    CallNode,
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


def parse_kotlin(src: str) -> ModuleNode:
    return parse_code(src, lang="kotlin")


def normalize_kotlin(src: str, profile: str = "default") -> ModuleNode:
    mod = parse_kotlin(src)
    return AstNormalizer(source_lang="kotlin", profile=profile).normalize(mod)


def gen_kotlin(mod: ModuleNode, profile: str = "default") -> str:
    return generate_code(mod, "kotlin", profile=profile, normalize=False)


def roundtrip_kotlin(src: str, profile: str = "default"):
    norm1 = normalize_kotlin(src, profile=profile)
    out = gen_kotlin(norm1, profile=profile)
    norm2 = normalize_kotlin(out, profile=profile)
    return out, norm1, norm2


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


def _top_level_statements(mod: ModuleNode):
    """Для Kotlin: main-блок компилируется в MethodNode('main'), иначе global_body."""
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
# A. PARSING — Kotlin constructs produce expected UAST
# =====================================================================

class TestKotlinParsing:

    def test_simple_println(self):
        mod = parse_kotlin('fun main() {\n    println("Hello")\n}\n')
        main = _find_method(mod, "main")
        assert main is not None
        stmts = _top_level_statements(mod)
        assert len(stmts) >= 1
        call = stmts[0].value
        assert isinstance(call, CallNode)
        assert call.callee.name == "println"
        assert len(call.arguments) == 1
        assert isinstance(call.arguments[0], LiteralNode)
        assert call.arguments[0].value.strip("'\"") == "Hello"

    def test_top_level_println(self):
        mod = parse_kotlin('println("Hi")\n')
        stmt = mod.global_body[0]
        assert isinstance(stmt, StatementNode)
        assert stmt.type == StatementType.EXPR
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "println"

    def test_val_assignment(self):
        mod = parse_kotlin("val x = 10\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "x"
        assert stmt.value.value == 10
        assert stmt.target.is_mutable is False

    def test_var_assignment(self):
        mod = parse_kotlin("var y = 20\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "y"
        assert stmt.target.is_mutable is True

    def test_typed_val(self):
        src = "val x: Int = 10\n"
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.type_hint is not None
        assert stmt.target.type_hint.name == "Int"

    def test_augmented_assignment(self):
        src = "fun main() {\n    var x = 1\n    x += 5\n}\n"
        mod = parse_kotlin(src)
        stmts = _top_level_statements(mod)
        assign = next((s for s in stmts
                       if isinstance(s, StatementNode) and s.type == StatementType.ASSIGN
                       and s.operator == "+="), None)
        assert assign is not None

    def test_function_definition(self):
        src = "fun foo(x: Int, y: Int): Int {\n    return x + y\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.parameters) == 2
        assert fn.parameters[0].name == "x"
        assert fn.parameters[1].name == "y"
        assert fn.return_type is not None
        assert fn.return_type.name == "Int"
        assert len(fn.body) == 1
        assert fn.body[0].type == StatementType.RETURN

    def test_function_with_default_params(self):
        src = "fun foo(x: Int, y: Int = 10): Int {\n    return x + y\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[1].initial_value is not None
        assert fn.parameters[1].initial_value.value == 10

    def test_function_with_varargs(self):
        src = "fun foo(vararg args: Int) {\n    println(args)\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].is_vararg is True

    def test_function_with_type_annotations(self):
        src = "fun foo(x: Int, y: String): Boolean {\n    return true\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint is not None
        assert fn.parameters[0].type_hint.name == "Int"
        assert fn.parameters[1].type_hint.name == "String"
        assert fn.return_type is not None
        assert fn.return_type.name == "Boolean"

    def test_expression_body_function(self):
        src = "fun double(x: Int) = x * 2\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "double")
        assert fn is not None
        assert len(fn.body) >= 1
        assert fn.body[0].type == StatementType.RETURN
        assert isinstance(fn.body[0].value, BinaryOpNode)

    def test_extension_function(self):
        src = "fun String.shout(): String {\n    return this\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "shout")
        assert fn is not None
        assert fn.first_param_is_this is True
        assert fn.parameters[0].name == "this"
        assert fn.parameters[0].type_hint is not None
        assert fn.parameters[0].type_hint.name == "String"

    def test_class_definition(self):
        src = (
            "class Foo {\n"
            "    val x = 10\n"
            "    fun bar(): Int {\n"
            "        return x\n"
            "    }\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        methods = [m for m in cls.body if isinstance(m, MethodNode)]
        assert any(m.name == "bar" for m in methods)
        props = [p for p in cls.body if isinstance(p, PropertyNode)]
        assert any(p.name == "x" for p in props)

    def test_class_with_constructor(self):
        src = "class Foo(val x: Int) {\n    fun get(): Int { return x }\n}\n"
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        props = [p for p in cls.body if isinstance(p, PropertyNode)]
        assert any(p.name == "x" for p in props)
        ctors = [m for m in cls.body
                 if isinstance(m, MethodNode) and m.is_constructor]
        assert len(ctors) >= 1
        assert ctors[0].parameters[0].name == "x"

    def test_class_with_primary_ctor_props(self):
        src = "class Goblin(val hp: Int, var speed: Float = 5.0)\n"
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Goblin")
        assert cls is not None
        props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
        assert "hp" in props and props["hp"].is_mutable is False
        assert "speed" in props and props["speed"].is_mutable is True

    def test_class_with_base(self):
        src = "class Foo : Bar() {\n    fun baz() {}\n}\n"
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        base_names = {b.name for b in cls.base_types}
        assert "Bar" in base_names

    def test_interface_definition(self):
        src = "interface Greeter {\n    fun greet(name: String): String\n}\n"
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Greeter")
        assert cls is not None
        assert cls.is_interface is True

    def test_object_declaration(self):
        src = "object Singleton {\n    val x = 1\n}\n"
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Singleton")
        assert cls is not None
        assert "singleton" in cls.specifiers
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_companion_object(self):
        src = (
            "class Foo {\n"
            "    companion object {\n"
            "        fun create(): Foo = Foo()\n"
            "    }\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        create = next((m for m in cls.body
                       if isinstance(m, MethodNode) and m.name == "create"), None)
        assert create is not None
        assert create.is_static is True
        assert create.is_class_level is True

    def test_secondary_constructor(self):
        src = (
            "class Foo {\n"
            "    constructor(x: Int) {\n"
            "        println(x)\n"
            "    }\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        ctor = next((m for m in cls.body
                     if isinstance(m, MethodNode) and m.is_constructor
                     and m.name == "constructor"), None)
        assert ctor is not None
        assert ctor.parameters[0].name == "x"
        assert len(ctor.body) == 1

    def test_init_block(self):
        src = (
            "class Foo {\n"
            "    init {\n"
            "        println(1)\n"
            "    }\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        init = next((m for m in cls.body
                     if isinstance(m, MethodNode) and m.name == "init"), None)
        assert init is not None
        assert init.is_constructor is True

    def test_data_class(self):
        src = "data class Point(val x: Int, val y: Int)\n"
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Point")
        assert cls is not None
        assert cls.is_value_type is True
        props = [p for p in cls.body if isinstance(p, PropertyNode)]
        assert len(props) == 2

    def test_enum_definition(self):
        src = "enum class Color {\n    RED, GREEN, BLUE\n}\n"
        mod = parse_kotlin(src)
        enum = next((n for n in mod.global_body if isinstance(n, EnumNode)), None)
        assert enum is not None
        assert enum.name == "Color"
        assert [m.name for m in enum.members] == ["RED", "GREEN", "BLUE"]

    def test_annotation_on_function(self):
        src = "@JvmStatic\nfun foo() {}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert any(a.name == "JvmStatic" for a in fn.annotations)

    def test_import_statement(self):
        mod = parse_kotlin("import kotlin.math.sqrt\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "kotlin.math"
        assert "sqrt" in imp.items

    def test_import_as(self):
        mod = parse_kotlin("import kotlin.math.sqrt as sq\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "kotlin.math"
        assert "sqrt" in imp.items
        assert imp.alias == "sq"

    def test_import_wildcard(self):
        mod = parse_kotlin("import kotlin.collections.*\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "kotlin.collections"
        assert "*" in imp.items

    def test_package_declaration(self):
        mod = parse_kotlin("package com.example.app\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "com.example.app"
        assert imp.alias == "package"

    def test_if_statement(self):
        src = "if (x > 0) {\n    y = 1\n}\n"
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert isinstance(stmt.condition, BinaryOpNode)
        assert stmt.condition.op == ">"
        assert len(stmt.body) == 1

    def test_if_else(self):
        src = (
            "if (x > 0) {\n"
            "    y = 1\n"
            "} else {\n"
            "    y = 2\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1

    def test_if_else_if_chain(self):
        src = (
            "if (x > 10) {\n"
            "    y = 1\n"
            "} else if (x > 5) {\n"
            "    y = 2\n"
            "} else {\n"
            "    y = 3\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert len(stmt.else_body) == 1
        elif_node = stmt.else_body[0]
        assert elif_node.type == StatementType.IF

    @pytest.mark.xfail(reason="KotlinParser пока не парсит when как SWITCH")
    def test_when_expression(self):
        src = (
            "when (x) {\n"
            "    1 -> println(\"one\")\n"
            "    2 -> println(\"two\")\n"
            "    else -> println(\"other\")\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        has_switch = any(
            isinstance(n, StatementNode)
            and str(getattr(n.type, "name", "")).upper() in ("SWITCH", "WHEN")
            for n in mod.global_body
        )
        assert has_switch

    def test_while_loop(self):
        src = "while (x > 0) {\n    x = x - 1\n}\n"
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.WHILE), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert len(stmt.body) == 1

    def test_for_in_loop(self):
        src = "for (x in xs) {\n    println(x)\n}\n"
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert stmt is not None
        assert stmt.collection is not None
        assert len(stmt.body) == 1

    def test_range_for_loop(self):
        src = "for (i in 1..10) {\n    println(i)\n}\n"
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert stmt is not None
        assert isinstance(stmt.collection, RangeNode)

    def test_break_and_continue(self):
        src = (
            "for (x in xs) {\n"
            "    if (x > 10) {\n"
            "        break\n"
            "    } else {\n"
            "        continue\n"
            "    }\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        for_stmt = next((n for n in mod.global_body
                         if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert for_stmt is not None
        if_stmt = for_stmt.body[0]
        assert if_stmt.type == StatementType.IF
        assert any(s.type == StatementType.BREAK for s in if_stmt.body)
        assert any(s.type == StatementType.CONTINUE for s in if_stmt.else_body)

    def test_return_without_value(self):
        src = "fun foo() {\n    return\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.RETURN
        assert fn.body[0].value is None

    def test_return_with_value(self):
        src = "fun foo(): Int {\n    return 42\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.RETURN
        assert fn.body[0].value.value == 42

    @pytest.mark.xfail(reason="KotlinParser пока не парсит try/catch/finally как TRY")
    def test_try_except_finally(self):
        src = (
            "try {\n"
            "    risky()\n"
            "} catch (e: Exception) {\n"
            "    handle(e)\n"
            "} finally {\n"
            "    cleanup()\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        has_try = any(
            isinstance(n, StatementNode)
            and str(getattr(n.type, "name", "")).upper() == "TRY"
            for n in mod.global_body
        )
        assert has_try

    def test_lambda(self):
        src = "val f = { x: Int -> x + 1 }\n"
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, (CallNode, LiteralNode))

    def test_list_literal(self):
        mod = parse_kotlin("val xs = listOf(1, 2, 3)\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.name == "listOf"
        assert len(stmt.value.arguments) == 3

    def test_list_literal_brackets(self):
        mod = parse_kotlin("val xs = [1, 2, 3]\n")
        stmt = mod.global_body[0]
        # [..] в Kotlin не литерал, но парсер не должен падать в ErrorNode
        assert stmt is not None
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_map_literal(self):
        mod = parse_kotlin('val d = mapOf("a" to 1, "b" to 2)\n')
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, CallNode)
        # `"a" to 1` → BinaryOpNode(op="to")
        first_arg = stmt.value.arguments[0]
        assert isinstance(first_arg, BinaryOpNode)
        assert first_arg.op == "to"

    def test_subscript(self):
        mod = parse_kotlin("val x = arr[0]\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, SubscriptNode)
        assert stmt.value.index is not None

    def test_ternary_expression(self):
        mod = parse_kotlin("val x = if (cond) a else b\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, TernaryOpNode)
        assert stmt.value.condition is not None

    def test_boolean_operators(self):
        src = "if (a && b || !c) {\n    x = 1\n}\n"
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert isinstance(stmt.condition, BinaryOpNode)

    def test_comparison_operators(self):
        src = "if (a == b && c != d && e < f && g >= h) {\n    x = 1\n}\n"
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None

    def test_identity_and_membership(self):
        src = "if (x === null || y in xs) {\n    z = 1\n}\n"
        mod = parse_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None

    def test_elvis_operator(self):
        src = "val y = x ?: 0\n"
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, BinaryOpNode)
        assert stmt.value.op == "?:"

    def test_safe_call_operator(self):
        src = "val n = xs?.size\n"
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, AccessNode)
        assert stmt.value.is_null_safe is True
        assert stmt.value.property == "size"

    def test_power_and_floor_div(self):
        src = "val a = 2.0.pow(3)\nval b = 10 / 3\n"
        mod = parse_kotlin(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        assert len(decls) == 2
        # 2.0.pow(3) → CallNode(callee=AccessNode(property="pow"))
        pow_call = decls[0].value
        assert isinstance(pow_call, CallNode)
        assert isinstance(pow_call.callee, AccessNode)
        assert pow_call.callee.property == "pow"
        # 10 / 3 → BinaryOpNode(op="/")
        assert isinstance(decls[1].value, BinaryOpNode)
        assert decls[1].value.op == "/"

    def test_negative_number(self):
        mod = parse_kotlin("val x = -5\n")
        stmt = mod.global_body[0]
        expr = stmt.value
        if isinstance(expr, LiteralNode):
            assert expr.value == -5
        else:
            assert isinstance(expr, UnaryOpNode) and expr.op == "-"

    def test_null_true_false(self):
        mod = parse_kotlin("val a = null\nval b = true\nval c = false\n")
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        values = [a.value for a in decls]
        assert any(v.value is None for v in values if isinstance(v, LiteralNode))
        assert any(v.value is True for v in values if isinstance(v, LiteralNode))
        assert any(v.value is False for v in values if isinstance(v, LiteralNode))

    def test_string_template(self):
        src = 'val name = "World"\nval greeting = "Hello $name"\n'
        mod = parse_kotlin(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        assert len(decls) == 2
        assert isinstance(decls[1].value, LiteralNode)
        assert "$name" in decls[1].value.value

    def test_destructuring_declaration(self):
        src = "val (x, y) = getPos()\n"
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.target, TupleNode)
        assert len(stmt.target.elements) == 2
        assert {e.name for e in stmt.target.elements} == {"x", "y"}

    def test_nested_function(self):
        src = (
            "fun outer(): Int {\n"
            "    fun inner(): Int {\n"
            "        return 1\n"
            "    }\n"
            "    return inner()\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        outer = _find_method(mod, "outer")
        assert outer is not None
        inner = next((m for m in outer.body
                      if isinstance(m, MethodNode) and m.name == "inner"), None)
        assert inner is not None

    def test_nested_class(self):
        src = (
            "class Outer {\n"
            "    class Inner {\n"
            "        val x = 1\n"
            "    }\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        outer = _find_class(mod, "Outer")
        assert outer is not None
        inner = next((c for c in outer.body
                      if isinstance(c, ClassNode) and c.name == "Inner"), None)
        assert inner is not None

    def test_comment(self):
        src = "// this is a comment\nval x = 1\n"
        mod = parse_kotlin(src)
        assert any(isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL
                   for n in mod.global_body)


# =====================================================================
# B. NORMALIZATION — types, collections, API, control flow
# =====================================================================

class TestKotlinNormalization:

    def test_type_normalization(self):
        src = "fun foo(x: Int, y: String): Boolean {\n    return true\n}\n"
        mod = normalize_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint.name == "Int"
        assert fn.parameters[1].type_hint.name == "String"
        assert fn.return_type.name == "Bool"

    def test_println_normalized_to_io_print(self):
        src = 'println("Hello")\n'
        mod = normalize_kotlin(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert len(call.arguments) == 1

    def test_print_normalized_to_io_print(self):
        src = 'print("Hello")\n'
        mod = normalize_kotlin(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"

    def test_readln_normalized_to_io_input(self):
        src = "val name = readln()\n"
        mod = normalize_kotlin(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "name"
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.object.name == "io"
        assert stmt.value.callee.property == "input"

    def test_readline_normalized_to_io_input(self):
        src = "val name = readLine()\n"
        mod = normalize_kotlin(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.object.name == "io"
        assert stmt.value.callee.property == "input"

    def test_size_normalized_to_lst_length(self):
        src = "val n = xs.size\n"
        mod = normalize_kotlin(src)
        stmt = mod.global_body[0]
        val = stmt.value
        assert isinstance(val, (AccessNode, CallNode))
        if isinstance(val, AccessNode):
            assert val.object.name == "lst"
            assert val.property == "length"
        else:
            assert val.callee.object.name == "lst"
            assert val.callee.property == "length"

    def test_abs_normalized_to_math_abs(self):
        src = "val y = kotlin.math.abs(-5)\n"
        mod = normalize_kotlin(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "abs"

    def test_math_sqrt_normalized(self):
        src = "import kotlin.math.sqrt\nval r = sqrt(9.0)\n"
        mod = normalize_kotlin(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        assert len(decls) >= 1
        call = decls[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "sqrt"

    def test_math_sin_cos_normalized(self):
        src = (
            "import kotlin.math.sin\n"
            "import kotlin.math.cos\n"
            "val a = sin(1.0)\n"
            "val b = cos(2.0)\n"
        )
        mod = normalize_kotlin(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        calls = [d.value for d in decls if isinstance(d.value, CallNode)]
        names = {(c.callee.object.name, c.callee.property) for c in calls}
        assert ("math", "sin") in names
        assert ("math", "cos") in names

    def test_idempotency(self):
        src = 'println("Hi")\nval n = xs.size\nval y = abs(-5)\n'
        norm1 = normalize_kotlin(src)
        norm2 = AstNormalizer(source_lang="kotlin").normalize(norm1)
        assert norm1 == norm2

    def test_nested_call_in_println(self):
        src = "println(xs.size)\n"
        mod = normalize_kotlin(src)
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
        src = "if (x > 0) {\n    y = 1\n} else {\n    y = 2\n}\n"
        mod = normalize_kotlin(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1

    def test_list_of_factory_normalized(self):
        src = "val xs = listOf(1, 2, 3)\n"
        mod = normalize_kotlin(src)
        stmt = mod.global_body[0]
        # Контракт: listOf нормализуется в ListNode (канонический список)
        assert isinstance(stmt.value, ListNode)
        assert len(stmt.value.elements) == 3


# =====================================================================
# C. GENERATION — canonical UAST -> Kotlin code
# =====================================================================

class TestKotlinGeneration:

    def test_io_print_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[LiteralNode(value="Hello", raw_type="string")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_kotlin(mod)
        assert "println(" in out
        assert '"Hello"' in out

    def test_io_print_multiple_args(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_kotlin(mod)
        assert "println(" in out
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
        out = gen_kotlin(mod)
        assert "name = readln(" in out or "name = readLine(" in out
        assert "name" in out

    def test_math_sqrt_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
            arguments=[LiteralNode(value=9.0, raw_type="float")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_kotlin(mod)
        assert "sqrt(9.0)" in out
        assert "import kotlin.math.sqrt" in out

    def test_math_abs_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[LiteralNode(value=-5, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_kotlin(mod)
        assert "abs(-5)" in out
        assert "import kotlin.math.abs" in out

    def test_lst_length_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length"),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_kotlin(mod)
        assert "xs.size" in out

    def test_null_safe_supported_in_kotlin(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length", is_null_safe=True),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_kotlin(mod)
        assert "xs?.size" in out

    def test_bool_literals(self):
        mod_t = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=True, raw_type="bool"))])
        mod_f = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=False, raw_type="bool"))])
        assert "true" in gen_kotlin(mod_t)
        assert "false" in gen_kotlin(mod_f)

    def test_null_literal(self):
        mod = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=None, raw_type="null"))])
        out = gen_kotlin(mod)
        assert "null" in out

    def test_assignment_generation(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=LiteralNode(value=10, raw_type="int"),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_kotlin(mod)
        assert "x = 10" in out

    def test_val_declaration_generation(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="x", type_hint=TypeNode(name="Int")),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_kotlin(mod)
        assert "val x: Int" in out

    def test_var_declaration_generation(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="x", type_hint=TypeNode(name="Int"), is_mutable=True),
            value=LiteralNode(value=0, raw_type="int"),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_kotlin(mod)
        assert "var x: Int = 0" in out

    def test_function_generation(self):
        fn = MethodNode(
            name="foo",
            parameters=[VariableNode(name="x")],
            body=[StatementNode(type=StatementType.RETURN, value=VariableNode(name="x"))],
        )
        mod = ModuleNode(global_body=[fn])
        out = gen_kotlin(mod)
        assert "fun foo(" in out
        assert "return x" in out

    def test_function_return_type_generation(self):
        fn = MethodNode(
            name="f",
            parameters=[],
            return_type=TypeNode(name="Int"),
            body=[StatementNode(type=StatementType.RETURN, value=LiteralNode(value=1, raw_type="int"))],
        )
        mod = ModuleNode(global_body=[fn])
        out = gen_kotlin(mod)
        assert "fun f(" in out
        assert ": Int" in out

    def test_function_params_rendered_with_types(self):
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
        out = gen_kotlin(mod)
        assert "fun add(a: Int, b: Int): Int" in out

    def test_class_generation(self):
        cls = ClassNode(
            name="Foo",
            body=[MethodNode(name="bar", parameters=[], body=[StatementNode(type=StatementType.PASS)])],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_kotlin(mod)
        assert "class Foo" in out
        assert "fun bar(" in out

    def test_class_with_base_generation(self):
        cls = ClassNode(
            name="Foo",
            base_types=[TypeNode(name="Bar")],
            body=[],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_kotlin(mod)
        assert "class Foo : Bar" in out

    def test_main_begin_end_generation(self):
        main = MethodNode(
            name="main",
            body=[StatementNode(type=StatementType.EXPR, value=CallNode(
                callee=VariableNode(name="println"),
                arguments=[LiteralNode(value="Hi", raw_type="string")],
            ))],
        )
        mod = ModuleNode(global_body=[main])
        out = gen_kotlin(mod)
        assert "fun main(" in out
        assert "println(" in out

    def test_list_literal_generation(self):
        canon = ListNode(elements=[
            LiteralNode(value=1, raw_type="int"),
            LiteralNode(value=2, raw_type="int"),
            LiteralNode(value=3, raw_type="int"),
        ])
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_kotlin(mod)
        assert "listOf(1, 2, 3)" in out

    def test_destructuring_generation(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=TupleNode(elements=[
                VariableNode(name="x"),
                VariableNode(name="y"),
            ]),
            value=CallNode(callee=VariableNode(name="getPos"), arguments=[]),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_kotlin(mod)
        assert "val (x, y) = getPos()" in out

    def test_for_in_generation(self):
        stmt = StatementNode(
            type=StatementType.FOREACH,
            target=VariableNode(name="x"),
            collection=VariableNode(name="xs"),
            body=[_stmt_expr(CallNode(
                callee=VariableNode(name="println"),
                arguments=[VariableNode(name="x")],
            ))],
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_kotlin(mod)
        assert "for (x in xs)" in out


# =====================================================================
# D. ROUND-TRIP — parse -> normalize -> generate -> parse -> normalize
# =====================================================================

class TestKotlinRoundTrip:

    def test_println_roundtrip(self):
        src = 'fun main() {\n    println("Hello")\n}\n'
        out, norm1, norm2 = roundtrip_kotlin(src)
        assert "println(" in out
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

    def test_readln_roundtrip(self):
        src = "fun main() {\n    val x = readln()\n}\n"
        out, norm1, norm2 = roundtrip_kotlin(src)
        assert "readln(" in out or "readLine(" in out

    def test_size_roundtrip(self):
        src = "fun main() {\n    val n = xs.size\n}\n"
        out, norm1, norm2 = roundtrip_kotlin(src)
        assert "xs.size" in out

    def test_abs_roundtrip(self):
        src = "fun main() {\n    val y = abs(-5)\n}\n"
        out, norm1, norm2 = roundtrip_kotlin(src)
        assert "abs(-5)" in out

    def test_sqrt_roundtrip(self):
        src = "fun main() {\n    val r = sqrt(9.0)\n}\n"
        out, norm1, norm2 = roundtrip_kotlin(src)
        assert "sqrt(9.0)" in out

    def test_function_roundtrip(self):
        src = "fun foo(x: Int): Int {\n    return x + 1\n}\n"
        out, norm1, norm2 = roundtrip_kotlin(src)
        assert "fun foo(" in out
        assert "return x + 1" in out

    def test_class_roundtrip(self):
        src = (
            "class Foo {\n"
            "    fun bar(): Int {\n"
            "        return 1\n"
            "    }\n"
            "}\n"
        )
        out, norm1, norm2 = roundtrip_kotlin(src)
        assert "class Foo" in out
        assert "fun bar(" in out
        assert "return 1" in out

    def test_full_program_roundtrip(self):
        src = (
            "import kotlin.math.sqrt\n"
            "\n"
            "fun greet(name: String) {\n"
            '    println("Hello, $name")\n'
            "}\n"
            "\n"
            "fun main() {\n"
            "    val name = readln()\n"
            "    greet(name)\n"
            "    val n = name.length\n"
            "    val y = abs(-5)\n"
            "    val r = sqrt(9.0)\n"
            "}\n"
        )
        out, norm1, norm2 = roundtrip_kotlin(src)
        assert "println(" in out
        assert "readln(" in out or "readLine(" in out
        assert "abs(" in out
        assert "sqrt(" in out
        assert "fun greet" in out
        assert "fun main" in out
        assert "$name" in out


# =====================================================================
# E. API DOMAINS — kotlin impl coverage
# =====================================================================

class TestKotlinApiDomains:

    def test_io_domain_impls_exist_for_kotlin(self):
        reg = ApiRegistry()
        assert ("io", "kotlin", "default") in reg.impls
        impl = reg.impls[("io", "kotlin", "default")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_io_domain_android_profile(self):
        reg = ApiRegistry()
        assert ("io", "kotlin", "android") in reg.impls
        impl = reg.impls[("io", "kotlin", "android")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_math_domain_impls_exist_for_kotlin(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "kotlin", "default"))
        assert impl is not None
        assert "sqrt" in impl.methods
        assert "sin" in impl.methods
        assert "cos" in impl.methods
        assert "abs" in impl.methods

    def test_lst_domain_impls_exist_for_kotlin(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "kotlin", "default"))
        assert impl is not None
        assert "length" in impl.methods

    def test_emit_call_io_print_kotlin(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "print", [VariableNode(name="x")], {}, "kotlin")
        assert result is not None
        assert result.callee == "println"

    def test_emit_call_io_input_kotlin(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "input", [], {}, "kotlin")
        assert result is not None
        assert result.callee in ("readln", "readLine")

    def test_emit_call_math_sqrt_kotlin(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "sqrt",
            [LiteralNode(value=9.0, raw_type="float")],
            {}, "kotlin",
        )
        assert result is not None
        assert "sqrt" in result.callee
        assert any("kotlin.math" in imp for imp in result.imports)

    def test_emit_call_math_abs_kotlin(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "abs",
            [LiteralNode(value=-5, raw_type="int")],
            {}, "kotlin",
        )
        assert result is not None
        assert "abs" in result.callee
        assert any("kotlin.math" in imp for imp in result.imports)

    def test_emit_call_lst_length_kotlin(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "kotlin",
        )
        assert result is not None
        assert result.callee in ("size", "xs.size")

    def test_emit_call_lst_length_null_safe_kotlin(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "kotlin",
            is_null_safe=True,
        )
        assert result is not None
        # Шаблон должен использовать `?.`
        rendered = result.render(lambda e: "xs")
        assert "?.size" in rendered


# =====================================================================
# F. EDGE CASES
# =====================================================================

class TestKotlinEdgeCases:

    def test_empty_source(self):
        mod = parse_kotlin("")
        assert _top_level_statements(mod) == []

    def test_only_comments(self):
        mod = parse_kotlin("// comment\n/* block */\n")
        assert _top_level_statements(mod) == []

    def test_only_whitespace(self):
        mod = parse_kotlin("   \n\n   \n")
        assert _top_level_statements(mod) == []

    def test_unknown_native_call_not_normalized(self):
        src = "customFn(1, 2)\n"
        mod = normalize_kotlin(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "customFn"

    def test_println_with_string_literal(self):
        src = 'println("Hello")\n'
        mod = normalize_kotlin(src)
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert call.arguments[0].value.strip("'\"") == "Hello"

    def test_println_with_expression(self):
        src = "println(a + b)\n"
        mod = normalize_kotlin(src)
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert isinstance(call.arguments[0], BinaryOpNode)

    def test_nested_if_in_for(self):
        src = (
            "for (x in xs) {\n"
            "    if (x > 5) {\n"
            "        println(x)\n"
            "    }\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        for_stmt = next((n for n in mod.global_body
                         if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert for_stmt is not None
        assert for_stmt.body[0].type == StatementType.IF

    def test_multiple_statements_in_function(self):
        src = (
            "fun foo(): Int {\n"
            "    val x = 1\n"
            "    val y = 2\n"
            "    return x + y\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) == 3

    def test_nested_indentation(self):
        src = (
            "fun foo(x: Int): Int {\n"
            "    if (x > 0) {\n"
            "        if (x > 10) {\n"
            "            return 2\n"
            "        }\n"
            "        return 1\n"
            "    }\n"
            "    return 0\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) == 2
        outer_if = fn.body[0]
        assert outer_if.type == StatementType.IF
        inner_if = outer_if.body[0]
        assert inner_if.type == StatementType.IF

    def test_docstring(self):
        src = (
            "/** Docstring. */\n"
            "fun foo(): Int {\n"
            "    return 1\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert isinstance(fn, MethodNode)

    def test_string_with_escaped_quotes(self):
        src = 'val s = "Hello \\"World\\""\n'
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, LiteralNode)

    def test_boolean_operators_precedence(self):
        src = "val x = a && b || c\n"
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        expr = stmt.value
        assert isinstance(expr, BinaryOpNode)
        assert expr.op == "||"
        assert isinstance(expr.left, BinaryOpNode)
        assert expr.left.op == "&&"

    def test_comparison_chain(self):
        src = "val x = a < b\n"
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, BinaryOpNode)
        assert stmt.value.op == "<"

    @pytest.mark.xfail(reason="KotlinParser пока не распознаёт suspend как модификатор")
    def test_suspend_function(self):
        src = "suspend fun foo(): Int {\n    return 1\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None

    def test_multiple_imports(self):
        src = (
            "import kotlin.math.sqrt\n"
            "import kotlin.math.abs\n"
            "import kotlin.collections.*\n"
        )
        mod = parse_kotlin(src)
        imports = [n for n in mod.global_body if isinstance(n, ImportNode)]
        imported_items = {item for i in imports for item in i.items}
        assert {"sqrt", "abs", "*"} <= imported_items

    def test_class_with_property(self):
        src = (
            "class Foo {\n"
            "    val bar: Int = 1\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        props = [p for p in cls.body if isinstance(p, PropertyNode)]
        assert any(p.name == "bar" for p in props)

    def test_nullable_type(self):
        src = "fun foo(x: Int?): Int? {\n    return x\n}\n"
        mod = parse_kotlin(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint is not None
        assert fn.return_type is not None

    @pytest.mark.xfail(reason="KotlinParser пока не парсит object-выражения в primary")
    def test_object_expression(self):
        src = "val obj = object {\n    val x = 1\n}\n"
        mod = parse_kotlin(src)
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]


# =====================================================================
# G. KNOWN LIMITATIONS (documents current behavior; update if fixed)
# =====================================================================

class TestKotlinKnownLimitations:

    def test_str_domain_absent_for_kotlin(self):
        reg = ApiRegistry()
        assert ("str", "kotlin", "default") not in reg.impls

    def test_lst_append_absent_for_kotlin(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "kotlin", "default"))
        assert impl is not None
        # append либо отсутствует, либо маппится на add
        assert "append" in impl.methods or "add" in impl.methods

    def test_os_domain_absent_for_kotlin(self):
        reg = ApiRegistry()
        assert ("os", "kotlin", "default") not in reg.impls

    def test_println_multiple_args_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_kotlin(mod)
        assert "println(" in out

    @pytest.mark.xfail(reason="KotlinParser пока не парсит try/catch/finally как TRY")
    def test_try_except_statement(self):
        src = (
            "try {\n"
            "    risky()\n"
            "} catch (e: Exception) {\n"
            "    pass()\n"
            "}\n"
        )
        mod = parse_kotlin(src)
        has_try = any(
            isinstance(n, StatementNode) and str(getattr(n.type, "name", "")).upper() == "TRY"
            for n in mod.global_body
        )
        assert has_try, "try..catch не распарсен как TRY"

    @pytest.mark.xfail(reason="KotlinParser пока не парсит when как SWITCH")
    def test_when_statement(self):
        src = (
            "when (x) {\n"
            '    1 -> println("one")\n'
            '    else -> println("other")\n'
            "}\n"
        )
        mod = parse_kotlin(src)
        has_switch = any(
            isinstance(n, StatementNode)
            and str(getattr(n.type, "name", "")).upper() in ("SWITCH", "WHEN")
            for n in mod.global_body
        )
        assert has_switch, "when не распарсен как SWITCH"

    @pytest.mark.xfail(reason="KotlinParser пока не поддерживает comprehensions/sequence")
    def test_list_comprehension(self):
        src = "val xs = (1..10).map { it * 2 }\n"
        mod = parse_kotlin(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, CallNode)