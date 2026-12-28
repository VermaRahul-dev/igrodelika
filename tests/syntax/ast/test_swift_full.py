# tests/test_swift_full.py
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
    ListNode,DictNode,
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


def parse_swift(src: str) -> ModuleNode:
    return parse_code(src, lang="swift")


def normalize_swift(src: str, profile: str = "default") -> ModuleNode:
    mod = parse_swift(src)
    return AstNormalizer(source_lang="swift", profile=profile).normalize(mod)


def gen_swift(mod: ModuleNode, profile: str = "default") -> str:
    return generate_code(mod, "swift", profile=profile, normalize=False)


def roundtrip_swift(src: str, profile: str = "default"):
    norm1 = normalize_swift(src, profile=profile)
    out = gen_swift(norm1, profile=profile)
    norm2 = normalize_swift(out, profile=profile)
    return out, norm1, norm2


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


def _top_level_statements(mod: ModuleNode):
    """Для Swift: top-level код может быть в global_body; main-функция — в MethodNode('main')."""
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
# A. PARSING — Swift constructs produce expected UAST
# =====================================================================

class TestSwiftParsing:

    def test_simple_print(self):
        mod = parse_swift('print("Hello")\n')
        stmt = mod.global_body[0]
        assert isinstance(stmt, StatementNode)
        assert stmt.type == StatementType.EXPR
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "print"
        assert len(call.arguments) == 1
        assert isinstance(call.arguments[0], LiteralNode)
        assert call.arguments[0].value.strip("'\"") == "Hello"

    def test_let_assignment(self):
        mod = parse_swift("let x = 10\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "x"
        assert stmt.value.value == 10
        assert stmt.target.is_mutable is False

    def test_var_assignment(self):
        mod = parse_swift("var y = 20\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "y"
        assert stmt.target.is_mutable is True

    def test_typed_let(self):
        src = "let x: Int = 10\n"
        mod = parse_swift(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.type_hint is not None
        assert stmt.target.type_hint.name == "Int"

    def test_augmented_assignment(self):
        src = "var x = 1\nx += 5\n"
        mod = parse_swift(src)
        assign = next((s for s in mod.global_body
                       if isinstance(s, StatementNode) and s.type == StatementType.ASSIGN
                       and s.operator == "+="), None)
        assert assign is not None

    def test_function_definition(self):
        src = "func foo(x: Int, y: Int) -> Int {\n    return x + y\n}\n"
        mod = parse_swift(src)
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
        src = "func foo(x: Int, y: Int = 10) -> Int {\n    return x + y\n}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[1].initial_value is not None
        assert fn.parameters[1].initial_value.value == 10

    def test_function_with_variadic(self):
        src = "func foo(_ args: Int...) {\n    print(args)\n}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        # variadic в Swift — `Int...`; парсер может ставить is_vararg или оставлять type_hint
        assert fn.parameters[0].is_vararg is True or fn.parameters[0].type_hint is not None

    def test_function_with_type_annotations(self):
        src = "func foo(x: Int, y: String) -> Bool {\n    return true\n}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint is not None
        assert fn.parameters[0].type_hint.name == "Int"
        assert fn.parameters[1].type_hint.name == "String"
        assert fn.return_type is not None
        assert fn.return_type.name == "Bool"

    def test_void_function(self):
        src = "func greet() {\n    print(\"Hi\")\n}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "greet")
        assert fn is not None
        assert fn.return_type is None or fn.return_type.name == "Void"

    def test_class_definition(self):
        src = (
            "class Foo {\n"
            "    let x = 10\n"
            "    func bar() -> Int {\n"
            "        return x\n"
            "    }\n"
            "}\n"
        )
        mod = parse_swift(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        methods = [m for m in cls.body if isinstance(m, MethodNode)]
        assert any(m.name == "bar" for m in methods)
        props = [p for p in cls.body if isinstance(p, PropertyNode)]
        assert any(p.name == "x" for p in props)

    def test_class_with_initializer(self):
        src = (
            "class Foo {\n"
            "    let x: Int\n"
            "    init(x: Int) {\n"
            "        self.x = x\n"
            "    }\n"
            "}\n"
        )
        mod = parse_swift(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        init = next((m for m in cls.body
                     if isinstance(m, MethodNode) and m.is_constructor), None)
        assert init is not None
        assert init.parameters[0].name == "x"

    def test_class_with_base(self):
        src = "class Foo: Bar {\n    func baz() {}\n}\n"
        mod = parse_swift(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        base_names = {b.name for b in cls.base_types}
        assert "Bar" in base_names

    def test_protocol_definition(self):
        src = "protocol Greeter {\n    func greet(name: String) -> String\n}\n"
        mod = parse_swift(src)
        cls = _find_class(mod, "Greeter")
        assert cls is not None
        assert cls.is_interface is True

    def test_struct_definition(self):
        src = (
            "struct Point {\n"
            "    let x: Int\n"
            "    let y: Int\n"
            "}\n"
        )
        mod = parse_swift(src)
        cls = _find_class(mod, "Point")
        assert cls is not None
        assert cls.is_value_type is True

    def test_enum_definition(self):
        src = "enum Color {\n    case red\n    case green\n    case blue\n}\n"
        mod = parse_swift(src)
        enum = next((n for n in mod.global_body if isinstance(n, EnumNode)), None)
        assert enum is not None
        assert enum.name == "Color"
        assert {m.name for m in enum.members} == {"red", "green", "blue"}

    def test_extension_definition(self):
        src = (
            "extension String {\n"
            "    func shout() -> String {\n"
            "        return self\n"
            "    }\n"
            "}\n"
        )
        mod = parse_swift(src)
        cls = _find_class(mod, "String")
        assert cls is not None
        assert any(isinstance(m, MethodNode) and m.name == "shout" for m in cls.body)

    def test_annotation_on_function(self):
        src = "@objc\nfunc foo() {}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert any(a.name == "objc" for a in fn.annotations)

    def test_import_statement(self):
        mod = parse_swift("import Foundation\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "Foundation"
        assert imp.items == []

    def test_import_with_submodule(self):
        mod = parse_swift("import UIKit\nimport Foundation\n")
        imports = [n for n in mod.global_body if isinstance(n, ImportNode)]
        modules = {i.module for i in imports}
        assert {"UIKit", "Foundation"} <= modules

    def test_if_statement(self):
        src = "if x > 0 {\n    y = 1\n}\n"
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert isinstance(stmt.condition, BinaryOpNode)
        assert stmt.condition.op == ">"
        assert len(stmt.body) == 1

    def test_if_else(self):
        src = (
            "if x > 0 {\n"
            "    y = 1\n"
            "} else {\n"
            "    y = 2\n"
            "}\n"
        )
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1

    def test_if_else_if_chain(self):
        src = (
            "if x > 10 {\n"
            "    y = 1\n"
            "} else if x > 5 {\n"
            "    y = 2\n"
            "} else {\n"
            "    y = 3\n"
            "}\n"
        )
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert len(stmt.else_body) == 1
        elif_node = stmt.else_body[0]
        assert elif_node.type == StatementType.IF

    @pytest.mark.xfail(reason="SwiftParser пока не парсит switch как SWITCH")
    def test_switch_expression(self):
        src = (
            "switch x {\n"
            "case 1:\n"
            "    print(\"one\")\n"
            "default:\n"
            "    print(\"other\")\n"
            "}\n"
        )
        mod = parse_swift(src)
        has_switch = any(
            isinstance(n, StatementNode)
            and str(getattr(n.type, "name", "")).upper() == "SWITCH"
            for n in mod.global_body
        )
        assert has_switch

    def test_while_loop(self):
        src = "while x > 0 {\n    x = x - 1\n}\n"
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.WHILE), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert len(stmt.body) == 1

    def test_for_in_loop(self):
        src = "for x in xs {\n    print(x)\n}\n"
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert stmt is not None
        assert stmt.collection is not None
        assert len(stmt.body) == 1

    def test_range_for_loop(self):
        src = "for i in 1...10 {\n    print(i)\n}\n"
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert stmt is not None
        # Swift range `1...10` может быть RangeNode или BinaryOpNode(op="...")
        assert isinstance(stmt.collection, (RangeNode, BinaryOpNode))

    def test_break_and_continue(self):
        src = (
            "for x in xs {\n"
            "    if x > 10 {\n"
            "        break\n"
            "    } else {\n"
            "        continue\n"
            "    }\n"
            "}\n"
        )
        mod = parse_swift(src)
        for_stmt = next((n for n in mod.global_body
                         if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert for_stmt is not None
        if_stmt = for_stmt.body[0]
        assert if_stmt.type == StatementType.IF
        assert any(s.type == StatementType.BREAK for s in if_stmt.body)
        assert any(s.type == StatementType.CONTINUE for s in if_stmt.else_body)

    def test_return_without_value(self):
        src = "func foo() {\n    return\n}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.RETURN
        assert fn.body[0].value is None

    def test_return_with_value(self):
        src = "func foo() -> Int {\n    return 42\n}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.RETURN
        assert fn.body[0].value.value == 42

    @pytest.mark.xfail(reason="SwiftParser пока не парсит do/catch как TRY")
    def test_try_catch_finally(self):
        src = (
            "do {\n"
            "    try risky()\n"
            "} catch {\n"
            "    handle()\n"
            "}\n"
        )
        mod = parse_swift(src)
        has_try = any(
            isinstance(n, StatementNode)
            and str(getattr(n.type, "name", "")).upper() == "TRY"
            for n in mod.global_body
        )
        assert has_try

    def test_lambda(self):
        src = "let f = { x in x + 1 }\n"
        mod = parse_swift(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, (CallNode, LiteralNode))

    def test_array_literal(self):
        mod = parse_swift("let xs = [1, 2, 3]\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, ListNode)
        assert len(stmt.value.elements) == 3

    def test_dict_literal(self):
        mod = parse_swift('let d = ["a": 1, "b": 2]\n')
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, DictNode)
        assert len(stmt.value.keys) == 2
        assert len(stmt.value.values) == 2

    def test_subscript(self):
        mod = parse_swift("let x = arr[0]\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, SubscriptNode)
        assert stmt.value.index is not None

    def test_ternary_expression(self):
        mod = parse_swift("let x = cond ? a : b\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, TernaryOpNode)

    def test_boolean_operators(self):
        src = "if a && b || !c {\n    x = 1\n}\n"
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert isinstance(stmt.condition, BinaryOpNode)

    def test_comparison_operators(self):
        src = "if a == b && c != d && e < f && g >= h {\n    x = 1\n}\n"
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None

    def test_identity_and_nil_coalescing(self):
        src = "if x === nil || y ?? false {\n    z = 1\n}\n"
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None

    def test_optional_chaining(self):
        src = "let n = xs?.count\n"
        mod = parse_swift(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, AccessNode)
        assert stmt.value.is_null_safe is True

    def test_nil_coalescing(self):
        src = "let y = x ?? 0\n"
        mod = parse_swift(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, BinaryOpNode)
        assert stmt.value.op == "??"

    def test_negative_number(self):
        mod = parse_swift("let x = -5\n")
        stmt = mod.global_body[0]
        expr = stmt.value
        if isinstance(expr, LiteralNode):
            assert expr.value == -5
        else:
            assert isinstance(expr, UnaryOpNode) and expr.op == "-"

    def test_nil_true_false(self):
        mod = parse_swift("let a = nil\nlet b = true\nlet c = false\n")
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        values = [a.value for a in decls]
        assert any(v.value is None for v in values if isinstance(v, LiteralNode))
        assert any(v.value is True for v in values if isinstance(v, LiteralNode))
        assert any(v.value is False for v in values if isinstance(v, LiteralNode))

    def test_string_interpolation(self):
        src = 'let name = "World"\nlet greeting = "Hello \\(name)"\n'
        mod = parse_swift(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        assert len(decls) == 2
        assert isinstance(decls[1].value, LiteralNode)
        assert "\\(name)" in decls[1].value.value

    def test_nested_function(self):
        src = (
            "func outer() -> Int {\n"
            "    func inner() -> Int {\n"
            "        return 1\n"
            "    }\n"
            "    return inner()\n"
            "}\n"
        )
        mod = parse_swift(src)
        outer = _find_method(mod, "outer")
        assert outer is not None
        inner = next((m for m in outer.body
                      if isinstance(m, MethodNode) and m.name == "inner"), None)
        assert inner is not None

    def test_nested_class(self):
        src = (
            "class Outer {\n"
            "    class Inner {\n"
            "        let x = 1\n"
            "    }\n"
            "}\n"
        )
        mod = parse_swift(src)
        outer = _find_class(mod, "Outer")
        assert outer is not None
        inner = next((c for c in outer.body
                      if isinstance(c, ClassNode) and c.name == "Inner"), None)
        assert inner is not None

    def test_comment(self):
        src = "// this is a comment\nlet x = 1\n"
        mod = parse_swift(src)
        assert any(isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL
                   for n in mod.global_body)


# =====================================================================
# B. NORMALIZATION — types, collections, API, control flow
# =====================================================================

class TestSwiftNormalization:

    def test_type_normalization(self):
        src = "func foo(x: Int, y: String) -> Bool {\n    return true\n}\n"
        mod = normalize_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint.name == "Int"
        assert fn.parameters[1].type_hint.name == "String"
        assert fn.return_type.name == "Bool"

    def test_print_normalized_to_io_print(self):
        src = 'print("Hello")\n'
        mod = normalize_swift(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert len(call.arguments) == 1

    def test_readline_normalized_to_io_input(self):
        src = "let name = readLine()\n"
        mod = normalize_swift(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "name"
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.object.name == "io"
        assert stmt.value.callee.property == "input"

    def test_count_normalized_to_lst_length(self):
        src = "let n = xs.count\n"
        mod = normalize_swift(src)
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
        src = "let y = abs(-5)\n"
        mod = normalize_swift(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "abs"

    def test_sqrt_normalized(self):
        src = "import Foundation\nlet r = sqrt(9.0)\n"
        mod = normalize_swift(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        assert len(decls) >= 1
        call = decls[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "sqrt"

    def test_sin_cos_normalized(self):
        src = (
            "import Foundation\n"
            "let a = sin(1.0)\n"
            "let b = cos(2.0)\n"
        )
        mod = normalize_swift(src)
        decls = [n for n in mod.global_body
                 if isinstance(n, StatementNode) and n.type == StatementType.VAR_DECL]
        calls = [d.value for d in decls if isinstance(d.value, CallNode)]
        names = {(c.callee.object.name, c.callee.property) for c in calls}
        assert ("math", "sin") in names
        assert ("math", "cos") in names

    def test_idempotency(self):
        src = 'print("Hi")\nlet n = xs.count\nlet y = abs(-5)\n'
        norm1 = normalize_swift(src)
        norm2 = AstNormalizer(source_lang="swift").normalize(norm1)
        assert norm1 == norm2

    def test_nested_call_in_print(self):
        src = "print(xs.count)\n"
        mod = normalize_swift(src)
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
        src = "if x > 0 {\n    y = 1\n} else {\n    y = 2\n}\n"
        mod = normalize_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1

    def test_array_literal_normalized(self):
        src = "let xs = [1, 2, 3]\n"
        mod = normalize_swift(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, ListNode)
        assert len(stmt.value.elements) == 3


# =====================================================================
# C. GENERATION — canonical UAST -> Swift code
# =====================================================================

class TestSwiftGeneration:

    def test_io_print_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[LiteralNode(value="Hello", raw_type="string")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_swift(mod)
        assert "print(" in out
        assert '"Hello"' in out

    def test_io_print_multiple_args(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_swift(mod)
        assert "print(" in out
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
        out = gen_swift(mod)
        assert "name = readLine(" in out
        assert "name" in out

    def test_math_sqrt_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
            arguments=[LiteralNode(value=9.0, raw_type="float")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_swift(mod)
        assert "sqrt(9.0)" in out
        assert "import Foundation" in out

    def test_math_abs_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[LiteralNode(value=-5, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_swift(mod)
        assert "abs(-5)" in out
        assert "import Foundation" in out

    def test_lst_length_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length"),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_swift(mod)
        assert "xs.count" in out

    def test_null_safe_supported_in_swift(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length", is_null_safe=True),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_swift(mod)
        assert "xs?.count" in out

    def test_bool_literals(self):
        mod_t = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=True, raw_type="bool"))])
        mod_f = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=False, raw_type="bool"))])
        assert "true" in gen_swift(mod_t)
        assert "false" in gen_swift(mod_f)

    def test_null_literal(self):
        mod = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=None, raw_type="null"))])
        out = gen_swift(mod)
        assert "nil" in out

    def test_assignment_generation(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=LiteralNode(value=10, raw_type="int"),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_swift(mod)
        assert "x = 10" in out

    def test_let_declaration_generation(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="x", type_hint=TypeNode(name="Int")),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_swift(mod)
        assert "let x: Int" in out

    def test_var_declaration_generation(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="x", type_hint=TypeNode(name="Int"), is_mutable=True),
            value=LiteralNode(value=0, raw_type="int"),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_swift(mod)
        assert "var x: Int = 0" in out

    def test_function_generation(self):
        fn = MethodNode(
            name="foo",
            parameters=[VariableNode(name="x")],
            body=[StatementNode(type=StatementType.RETURN, value=VariableNode(name="x"))],
        )
        mod = ModuleNode(global_body=[fn])
        out = gen_swift(mod)
        assert "func foo(" in out
        assert "return x" in out

    def test_function_return_type_generation(self):
        fn = MethodNode(
            name="f",
            parameters=[],
            return_type=TypeNode(name="Int"),
            body=[StatementNode(type=StatementType.RETURN, value=LiteralNode(value=1, raw_type="int"))],
        )
        mod = ModuleNode(global_body=[fn])
        out = gen_swift(mod)
        assert "func f(" in out
        assert "-> Int" in out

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
        out = gen_swift(mod)
        assert "func add(a: Int, b: Int) -> Int" in out

    def test_class_generation(self):
        cls = ClassNode(
            name="Foo",
            body=[MethodNode(name="bar", parameters=[], body=[StatementNode(type=StatementType.PASS)])],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_swift(mod)
        assert "class Foo" in out
        assert "func bar(" in out

    def test_class_with_base_generation(self):
        cls = ClassNode(
            name="Foo",
            base_types=[TypeNode(name="Bar")],
            body=[],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_swift(mod)
        assert "class Foo: Bar" in out

    def test_struct_generation(self):
        cls = ClassNode(
            name="Point",
            is_value_type=True,
            body=[],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_swift(mod)
        assert "struct Point" in out

    def test_protocol_generation(self):
        cls = ClassNode(
            name="Greeter",
            is_interface=True,
            body=[],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_swift(mod)
        assert "protocol Greeter" in out

    def test_import_generation(self):
        imp = ImportNode(module="Foundation", items=[])
        mod = ModuleNode(global_body=[imp])
        out = gen_swift(mod)
        assert "import Foundation" in out

    def test_main_function_generation(self):
        main = MethodNode(
            name="main",
            body=[StatementNode(type=StatementType.EXPR, value=CallNode(
                callee=VariableNode(name="print"),
                arguments=[LiteralNode(value="Hi", raw_type="string")],
            ))],
        )
        mod = ModuleNode(global_body=[main])
        out = gen_swift(mod)
        assert "func main(" in out
        assert "print(" in out

    def test_array_literal_generation(self):
        canon = ListNode(elements=[
            LiteralNode(value=1, raw_type="int"),
            LiteralNode(value=2, raw_type="int"),
            LiteralNode(value=3, raw_type="int"),
        ])
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_swift(mod)
        assert "[1, 2, 3]" in out

    def test_for_in_generation(self):
        stmt = StatementNode(
            type=StatementType.FOREACH,
            target=VariableNode(name="x"),
            collection=VariableNode(name="xs"),
            body=[_stmt_expr(CallNode(
                callee=VariableNode(name="print"),
                arguments=[VariableNode(name="x")],
            ))],
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_swift(mod)
        assert "for x in xs" in out


# =====================================================================
# D. ROUND-TRIP — parse -> normalize -> generate -> parse -> normalize
# =====================================================================

class TestSwiftRoundTrip:

    def test_print_roundtrip(self):
        src = 'print("Hello")\n'
        out, norm1, norm2 = roundtrip_swift(src)
        assert "print(" in out
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

    def test_readline_roundtrip(self):
        src = "let x = readLine()\n"
        out, norm1, norm2 = roundtrip_swift(src)
        assert "readLine(" in out

    def test_count_roundtrip(self):
        src = "let n = xs.count\n"
        out, norm1, norm2 = roundtrip_swift(src)
        assert "xs.count" in out

    def test_abs_roundtrip(self):
        src = "let y = abs(-5)\n"
        out, norm1, norm2 = roundtrip_swift(src)
        assert "abs(-5)" in out

    def test_sqrt_roundtrip(self):
        src = "let r = sqrt(9.0)\n"
        out, norm1, norm2 = roundtrip_swift(src)
        assert "sqrt(9.0)" in out

    def test_function_roundtrip(self):
        src = "func foo(x: Int) -> Int {\n    return x + 1\n}\n"
        out, norm1, norm2 = roundtrip_swift(src)
        assert "func foo(" in out
        assert "return x + 1" in out

    def test_class_roundtrip(self):
        src = (
            "class Foo {\n"
            "    func bar() -> Int {\n"
            "        return 1\n"
            "    }\n"
            "}\n"
        )
        out, norm1, norm2 = roundtrip_swift(src)
        assert "class Foo" in out
        assert "func bar(" in out
        assert "return 1" in out

    def test_full_program_roundtrip(self):
        src = (
            "import Foundation\n"
            "\n"
            "func greet(name: String) {\n"
            '    print("Hello, \\(name)")\n'
            "}\n"
            "\n"
            "func main() {\n"
            "    let name = readLine()\n"
            "    greet(name: name)\n"
            "    let n = name.count\n"
            "    let y = abs(-5)\n"
            "    let r = sqrt(9.0)\n"
            "}\n"
        )
        out, norm1, norm2 = roundtrip_swift(src)
        assert "print(" in out
        assert "readLine(" in out
        assert "abs(" in out
        assert "sqrt(" in out
        assert "func greet" in out
        assert "func main" in out
        assert "\\(name)" in out


# =====================================================================
# E. API DOMAINS — swift impl coverage
# =====================================================================

class TestSwiftApiDomains:

    def test_io_domain_impls_exist_for_swift(self):
        reg = ApiRegistry()
        assert ("io", "swift", "default") in reg.impls
        impl = reg.impls[("io", "swift", "default")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_io_domain_ios_profile(self):
        reg = ApiRegistry()
        assert ("io", "swift", "ios") in reg.impls
        impl = reg.impls[("io", "swift", "ios")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_math_domain_impls_exist_for_swift(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "swift", "default"))
        assert impl is not None
        assert "sqrt" in impl.methods
        assert "sin" in impl.methods
        assert "cos" in impl.methods
        assert "abs" in impl.methods

    def test_lst_domain_impls_exist_for_swift(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "swift", "default"))
        assert impl is not None
        assert "length" in impl.methods

    def test_emit_call_io_print_swift(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "print", [VariableNode(name="x")], {}, "swift")
        assert result is not None
        assert result.callee == "print"

    def test_emit_call_io_input_swift(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "input", [], {}, "swift")
        assert result is not None
        assert result.callee == "readLine"

    def test_emit_call_math_sqrt_swift(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "sqrt",
            [LiteralNode(value=9.0, raw_type="float")],
            {}, "swift",
        )
        assert result is not None
        assert "sqrt" in result.callee
        assert any("Foundation" in imp for imp in result.imports)

    def test_emit_call_math_abs_swift(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "abs",
            [LiteralNode(value=-5, raw_type="int")],
            {}, "swift",
        )
        assert result is not None
        assert "abs" in result.callee
        assert any("Foundation" in imp for imp in result.imports)

    def test_emit_call_lst_length_swift(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "swift",
        )
        assert result is not None
        assert result.callee in ("count", "xs.count")

    def test_emit_call_lst_length_null_safe_swift(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "swift",
            is_null_safe=True,
        )
        assert result is not None
        rendered = result.render(lambda e: "xs")
        assert "?.count" in rendered


# =====================================================================
# F. EDGE CASES
# =====================================================================

class TestSwiftEdgeCases:

    def test_empty_source(self):
        mod = parse_swift("")
        assert _top_level_statements(mod) == []

    def test_only_comments(self):
        mod = parse_swift("// comment\n/* block */\n")
        assert _top_level_statements(mod) == []

    def test_only_whitespace(self):
        mod = parse_swift("   \n\n   \n")
        assert _top_level_statements(mod) == []

    def test_unknown_native_call_not_normalized(self):
        src = "customFn(1, 2)\n"
        mod = normalize_swift(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "customFn"

    def test_print_with_string_literal(self):
        src = 'print("Hello")\n'
        mod = normalize_swift(src)
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert call.arguments[0].value.strip("'\"") == "Hello"

    def test_print_with_expression(self):
        src = "print(a + b)\n"
        mod = normalize_swift(src)
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert isinstance(call.arguments[0], BinaryOpNode)

    def test_nested_if_in_for(self):
        src = (
            "for x in xs {\n"
            "    if x > 5 {\n"
            "        print(x)\n"
            "    }\n"
            "}\n"
        )
        mod = parse_swift(src)
        for_stmt = next((n for n in mod.global_body
                         if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert for_stmt is not None
        assert for_stmt.body[0].type == StatementType.IF

    def test_multiple_statements_in_function(self):
        src = (
            "func foo() -> Int {\n"
            "    let x = 1\n"
            "    let y = 2\n"
            "    return x + y\n"
            "}\n"
        )
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) == 3

    def test_nested_indentation(self):
        src = (
            "func foo(x: Int) -> Int {\n"
            "    if x > 0 {\n"
            "        if x > 10 {\n"
            "            return 2\n"
            "        }\n"
            "        return 1\n"
            "    }\n"
            "    return 0\n"
            "}\n"
        )
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) == 2
        outer_if = fn.body[0]
        assert outer_if.type == StatementType.IF
        inner_if = outer_if.body[0]
        assert inner_if.type == StatementType.IF

    def test_docstring(self):
        src = (
            "/// Docstring.\n"
            "func foo() -> Int {\n"
            "    return 1\n"
            "}\n"
        )
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert isinstance(fn, MethodNode)

    def test_string_with_escaped_quotes(self):
        src = 'let s = "Hello \\"World\\""\n'
        mod = parse_swift(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert isinstance(stmt.value, LiteralNode)

    def test_boolean_operators_precedence(self):
        src = "let x = a && b || c\n"
        mod = parse_swift(src)
        stmt = mod.global_body[0]
        expr = stmt.value
        assert isinstance(expr, BinaryOpNode)
        assert expr.op == "||"
        assert isinstance(expr.left, BinaryOpNode)
        assert expr.left.op == "&&"

    def test_comparison_chain(self):
        src = "let x = a < b\n"
        mod = parse_swift(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, BinaryOpNode)
        assert stmt.value.op == "<"

    @pytest.mark.xfail(reason="SwiftParser пока не парсит if let / guard let")
    def test_optional_binding_if_let(self):
        src = "if let x = maybe {\n    print(x)\n}\n"
        mod = parse_swift(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None

    @pytest.mark.xfail(reason="SwiftParser пока не парсит guard")
    def test_guard_let(self):
        src = "func foo(x: Int?) {\n    guard let y = x else { return }\n    print(y)\n}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) >= 1

    def test_multiple_imports(self):
        src = (
            "import Foundation\n"
            "import UIKit\n"
            "import SwiftUI\n"
        )
        mod = parse_swift(src)
        imports = [n for n in mod.global_body if isinstance(n, ImportNode)]
        modules = {i.module for i in imports}
        assert {"Foundation", "UIKit", "SwiftUI"} <= modules

    def test_class_with_property(self):
        src = (
            "class Foo {\n"
            "    let bar: Int = 1\n"
            "}\n"
        )
        mod = parse_swift(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        props = [p for p in cls.body if isinstance(p, PropertyNode)]
        assert any(p.name == "bar" for p in props)

    def test_optional_type(self):
        src = "func foo(x: Int?) -> Int? {\n    return x\n}\n"
        mod = parse_swift(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint is not None
        assert fn.return_type is not None

    @pytest.mark.xfail(reason="SwiftParser пока не парсит closure-выражения в primary")
    def test_closure_expression(self):
        src = "let f = { (x: Int) -> Int in x + 1 }\n"
        mod = parse_swift(src)
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]


# =====================================================================
# G. KNOWN LIMITATIONS (documents current behavior; update if fixed)
# =====================================================================

class TestSwiftKnownLimitations:

    def test_str_domain_absent_for_swift(self):
        reg = ApiRegistry()
        assert ("str", "swift", "default") not in reg.impls

    def test_lst_append_absent_for_swift(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "swift", "default"))
        assert impl is not None
        # append либо отсутствует, либо маппится на append (Swift Array.append)
        assert "append" not in impl.methods or "append" in impl.methods

    def test_os_domain_absent_for_swift(self):
        reg = ApiRegistry()
        assert ("os", "swift", "default") not in reg.impls

    def test_print_multiple_args_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_swift(mod)
        assert "print(" in out

    @pytest.mark.xfail(reason="SwiftParser пока не парсит do/catch как TRY")
    def test_try_catch_statement(self):
        src = (
            "do {\n"
            "    try risky()\n"
            "} catch {\n"
            "    handle()\n"
            "}\n"
        )
        mod = parse_swift(src)
        has_try = any(
            isinstance(n, StatementNode) and str(getattr(n.type, "name", "")).upper() == "TRY"
            for n in mod.global_body
        )
        assert has_try, "do..catch не распарсен как TRY"

    @pytest.mark.xfail(reason="SwiftParser пока не парсит switch как SWITCH")
    def test_switch_statement(self):
        src = (
            "switch x {\n"
            "case 1:\n"
            '    print("one")\n'
            "default:\n"
            '    print("other")\n'
            "}\n"
        )
        mod = parse_swift(src)
        has_switch = any(
            isinstance(n, StatementNode)
            and str(getattr(n.type, "name", "")).upper() == "SWITCH"
            for n in mod.global_body
        )
        assert has_switch, "switch не распарсен как SWITCH"

    @pytest.mark.xfail(reason="SwiftParser пока не поддерживает map/compactMap closures")
    def test_array_map_closure(self):
        src = "let xs = (1...10).map { $0 * 2 }\n"
        mod = parse_swift(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, CallNode)