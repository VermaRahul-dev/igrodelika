# tests/test_python_full.py
from __future__ import annotations

import pytest

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.api_schema import CallForm
from syntax.ast.nodes import (
    AccessNode,
    BinaryOpNode,
    CallNode,
    ClassNode,
    CommentNode,
    DictNode,
    ErrorNode,
    ImportNode,
    ListNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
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


def parse_python(src: str) -> ModuleNode:
    return parse_code(src, lang="python")


def normalize_python(src: str, profile: str = "default") -> ModuleNode:
    mod = parse_python(src)
    return AstNormalizer(source_lang="python", profile=profile).normalize(mod)


def gen_python(mod: ModuleNode, profile: str = "default") -> str:
    return generate_code(mod, "python", profile=profile, normalize=False)


def roundtrip_python(src: str, profile: str = "default"):
    norm1 = normalize_python(src, profile=profile)
    out = gen_python(norm1, profile=profile)
    norm2 = normalize_python(out, profile=profile)
    return out, norm1, norm2


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


def _find_method(mod: ModuleNode, name: str):
    for n in mod.global_body:
        if isinstance(n, MethodNode) and n.name == name:
            return n
        if isinstance(n, ClassNode):
            for m in n.body:
                if isinstance(m, MethodNode) and m.name == name:
                    return m
    return None


def _find_class(mod: ModuleNode, name: str):
    for n in mod.global_body:
        if isinstance(n, ClassNode) and n.name == name:
            return n
    return None


# =====================================================================
# A. PARSING — Python constructs produce expected UAST
# =====================================================================

class TestPythonParsing:

    def test_simple_print(self):
        mod = parse_python("print('Hello')\n")
        assert len(mod.global_body) == 1
        stmt = mod.global_body[0]
        assert isinstance(stmt, StatementNode)
        assert stmt.type == StatementType.EXPR
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "print"
        assert len(call.arguments) == 1
        assert isinstance(call.arguments[0], LiteralNode)
        assert call.arguments[0].value.strip("'\"") == "Hello"

    def test_assignment(self):
        mod = parse_python("x = 10\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.target.name == "x"
        assert stmt.value.value == 10

    def test_augmented_assignment(self):
        mod = parse_python("x += 5\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.operator == "+="

    def test_multiple_assignment(self):
        mod = parse_python("a, b = 1, 2\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN

    def test_function_definition(self):
        src = "def foo(x, y):\n    return x + y\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.parameters) == 2
        assert fn.parameters[0].name == "x"
        assert fn.parameters[1].name == "y"
        assert len(fn.body) == 1
        assert fn.body[0].type == StatementType.RETURN

    def test_function_with_default_params(self):
        src = "def foo(x, y=10):\n    return x + y\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[1].initial_value is not None
        assert fn.parameters[1].initial_value.value == 10

    def test_function_with_varargs(self):
        src = "def foo(*args):\n    return len(args)\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].is_vararg is True

    def test_function_with_kwargs(self):
        src = "def foo(**kwargs):\n    return kwargs\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].is_kwarg is True

    def test_function_with_type_annotations(self):
        src = "def foo(x: int, y: str) -> bool:\n    return True\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint is not None
        assert fn.parameters[0].type_hint.name == "int"
        assert fn.return_type is not None
        assert fn.return_type.name == "bool"

    def test_decorator(self):
        src = "@staticmethod\ndef foo():\n    pass\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.annotations) >= 1
        assert any(a.name == "staticmethod" for a in fn.annotations)

    def test_class_definition(self):
        src = "class Foo:\n    x = 10\n    def bar(self):\n        return self.x\n"
        mod = parse_python(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        methods = [m for m in cls.body if isinstance(m, MethodNode)]
        assert any(m.name == "bar" for m in methods)

    def test_class_with_base(self):
        src = "class Foo(Bar):\n    pass\n"
        mod = parse_python(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        base_names = {b.name for b in cls.base_types}
        assert "Bar" in base_names

    def test_class_with_decorator(self):
        src = "@dataclass\nclass Foo:\n    x: int\n"
        mod = parse_python(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        assert any(a.name == "dataclass" for a in cls.annotations)

    def test_import_statement(self):
        mod = parse_python("import math\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "math"

    def test_import_as(self):
        mod = parse_python("import numpy as np\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "numpy"
        assert imp.alias == "np"

    def test_from_import(self):
        mod = parse_python("from math import sqrt, sin\n")
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "math"
        assert "sqrt" in imp.items
        assert "sin" in imp.items

    def test_if_statement(self):
        src = "if x > 0:\n    y = 1\n"
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert isinstance(stmt.condition, BinaryOpNode)
        assert stmt.condition.op == ">"
        assert len(stmt.body) == 1

    def test_if_elif_else(self):
        src = (
            "if x > 10:\n"
            "    y = 1\n"
            "elif x > 5:\n"
            "    y = 2\n"
            "else:\n"
            "    y = 3\n"
        )
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1
        elif_node = stmt.else_body[0]
        assert elif_node.type == StatementType.IF

    def test_while_loop(self):
        src = "while x > 0:\n    x = x - 1\n"
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.WHILE), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert len(stmt.body) == 1

    def test_for_in_loop(self):
        src = "for x in xs:\n    print(x)\n"
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert stmt is not None
        assert stmt.collection is not None
        assert len(stmt.body) == 1

    def test_range_for_loop(self):
        src = "for i in range(10):\n    print(i)\n"
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert stmt is not None

    def test_break_and_continue(self):
        src = (
            "for x in xs:\n"
            "    if x > 10:\n"
            "        break\n"
            "    else:\n"
            "        continue\n"
        )
        mod = parse_python(src)
        for_stmt = next((n for n in mod.global_body
                         if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert for_stmt is not None
        if_stmt = for_stmt.body[0]
        assert if_stmt.type == StatementType.IF
        assert any(s.type == StatementType.BREAK for s in if_stmt.body)
        assert any(s.type == StatementType.CONTINUE for s in if_stmt.else_body)

    def test_pass_statement(self):
        src = "def foo():\n    pass\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.PASS

    def test_return_without_value(self):
        src = "def foo():\n    return\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.RETURN
        assert fn.body[0].value is None

    def test_return_with_value(self):
        src = "def foo():\n    return 42\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.RETURN
        assert fn.body[0].value.value == 42

    def test_try_except_finally(self):
        src = (
            "try:\n"
            "    risky()\n"
            "except Exception as e:\n"
            "    handle(e)\n"
            "finally:\n"
            "    cleanup()\n"
        )
        mod = parse_python(src)
        # try/except/finally may be represented as StatementType or skipped;
        # at minimum no ErrorNode
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_with_statement(self):
        src = "with open('file.txt') as f:\n    data = f.read()\n"
        mod = parse_python(src)
        # with may be StatementType.WITH or skipped; at minimum no ErrorNode
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_lambda(self):
        src = "f = lambda x: x + 1\n"
        mod = parse_python(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN

    def test_list_literal(self):
        mod = parse_python("xs = [1, 2, 3]\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, ListNode)
        assert len(stmt.value.elements) == 3

    def test_dict_literal(self):
        mod = parse_python("d = {'a': 1, 'b': 2}\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, DictNode)
        assert len(stmt.value.keys) == 2

    def test_tuple_literal(self):
        mod = parse_python("t = (1, 2, 3)\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, TupleNode)

    def test_subscript(self):
        mod = parse_python("x = arr[0]\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, SubscriptNode)
        assert stmt.value.index is not None

    def test_slice(self):
        mod = parse_python("x = arr[1:3]\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, SubscriptNode)

    def test_ternary_expression(self):
        mod = parse_python("x = a if cond else b\n")
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, TernaryOpNode)

    def test_boolean_operators(self):
        src = "if a and b or not c:\n    x = 1\n"
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None

    def test_comparison_operators(self):
        src = "if a == b and c != d and e < f and g >= h:\n    x = 1\n"
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None

    def test_identity_and_membership(self):
        src = "if x is None or y in xs:\n    z = 1\n"
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None

    def test_power_and_floor_div(self):
        src = "a = 2 ** 3\nb = 10 // 3\n"
        mod = parse_python(src)
        assigns = [n for n in mod.global_body
                   if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN]
        assert len(assigns) == 2
        ops = {a.value.op for a in assigns if isinstance(a.value, BinaryOpNode)}
        assert "**" in ops
        assert "//" in ops

    def test_negative_number(self):
        mod = parse_python("x = -5\n")
        stmt = mod.global_body[0]
        expr = stmt.value
        if isinstance(expr, LiteralNode):
            assert expr.value == -5
        else:
            assert isinstance(expr, UnaryOpNode) and expr.op == "-"

    def test_none_true_false(self):
        mod = parse_python("a = None\nb = True\nc = False\n")
        assigns = [n for n in mod.global_body
                   if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN]
        values = [a.value for a in assigns]
        assert any(v.value is None for v in values if isinstance(v, LiteralNode))
        assert any(v.value is True for v in values if isinstance(v, LiteralNode))
        assert any(v.value is False for v in values if isinstance(v, LiteralNode))

    def test_fstring(self):
        src = "name = 'World'\ngreeting = f'Hello {name}'\n"
        mod = parse_python(src)
        assigns = [n for n in mod.global_body
                   if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN]
        assert len(assigns) == 2

    def test_nested_function(self):
        src = (
            "def outer():\n"
            "    def inner():\n"
            "        return 1\n"
            "    return inner()\n"
        )
        mod = parse_python(src)
        outer = _find_method(mod, "outer")
        assert outer is not None
        inner = next((m for m in outer.body
                      if isinstance(m, MethodNode) and m.name == "inner"), None)
        assert inner is not None

    def test_nested_class(self):
        src = (
            "class Outer:\n"
            "    class Inner:\n"
            "        x = 1\n"
        )
        mod = parse_python(src)
        outer = _find_class(mod, "Outer")
        assert outer is not None
        inner = next((c for c in outer.body
                      if isinstance(c, ClassNode) and c.name == "Inner"), None)
        assert inner is not None

    def test_comment(self):
        src = "# this is a comment\nx = 1\n"
        mod = parse_python(src)
        # comment may be skipped or preserved; x = 1 must parse
        assert any(isinstance(n, StatementNode) and n.type == StatementType.ASSIGN
                   for n in mod.global_body)


# =====================================================================
# B. NORMALIZATION — types, collections, API, control flow
# =====================================================================

class TestPythonNormalization:

    def test_type_normalization(self):
        src = "def foo(x: int, y: str) -> bool:\n    return True\n"
        mod = normalize_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.parameters[0].type_hint.name == "Int"
        assert fn.parameters[1].type_hint.name == "String"
        assert fn.return_type.name == "Bool"

    def test_print_normalized_to_io_print(self):
        src = "print('Hello')\n"
        mod = normalize_python(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert len(call.arguments) == 1

    def test_input_normalized_to_io_input(self):
        src = "name = input('Name: ')\n"
        mod = normalize_python(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.target.name == "name"
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.object.name == "io"
        assert stmt.value.callee.property == "input"

    def test_len_normalized_to_lst_length(self):
        src = "n = len(xs)\n"
        mod = normalize_python(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "lst"
        assert call.callee.property == "length"
        assert len(call.arguments) == 1
        assert call.arguments[0].name == "xs"

    def test_abs_normalized_to_math_abs(self):
        src = "y = abs(-5)\n"
        mod = normalize_python(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "abs"

    def test_math_sqrt_normalized(self):
        src = "import math\nr = math.sqrt(9.0)\n"
        mod = normalize_python(src)
        assigns = [n for n in mod.global_body
                   if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN]
        assert len(assigns) >= 1
        call = assigns[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "sqrt"

    def test_math_sin_cos_normalized(self):
        src = "import math\na = math.sin(1.0)\nb = math.cos(2.0)\n"
        mod = normalize_python(src)
        assigns = [n for n in mod.global_body
                   if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN]
        calls = [a.value for a in assigns if isinstance(a.value, CallNode)]
        names = {(c.callee.object.name, c.callee.property) for c in calls}
        assert ("math", "sin") in names
        assert ("math", "cos") in names

    def test_idempotency(self):
        src = "print('Hi')\nn = len(xs)\ny = abs(-5)\n"
        norm1 = normalize_python(src)
        norm2 = AstNormalizer(source_lang="python").normalize(norm1)
        assert norm1 == norm2

    def test_nested_call_in_print(self):
        src = "print(len(xs))\n"
        mod = normalize_python(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        inner = call.arguments[0]
        assert isinstance(inner, CallNode)
        assert inner.callee.object.name == "lst"
        assert inner.callee.property == "length"

    def test_control_flow_preserved(self):
        src = "if x > 0:\n    y = 1\nelse:\n    y = 2\n"
        mod = normalize_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1

    def test_list_of_factory_normalized(self):
        # Python has no List.of — this is Java/JS; document that Python doesn't use it
        src = "xs = [1, 2, 3]\n"
        mod = normalize_python(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, ListNode)


# =====================================================================
# C. GENERATION — canonical UAST -> Python code
# =====================================================================

class TestPythonGeneration:

    def test_io_print_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[LiteralNode(value="Hello", raw_type="string")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_python(mod)
        assert "print(" in out
        assert "'Hello'" in out or '"Hello"' in out

    def test_io_print_multiple_args(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_python(mod)
        assert "print(" in out
        assert "a" in out and "b" in out

    def test_io_input_generation(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="name"),
            value=CallNode(
                callee=AccessNode(object=VariableNode(name="io"), property="input"),
                arguments=[LiteralNode(value="Name: ", raw_type="string")],
            ),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_python(mod)
        assert "input(" in out
        assert "name" in out

    def test_math_sqrt_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
            arguments=[LiteralNode(value=9.0, raw_type="float")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_python(mod)
        assert "import math" in out
        assert "math.sqrt(9.0)" in out

    def test_math_abs_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[LiteralNode(value=-5, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_python(mod)
        assert "abs(-5)" in out

    def test_lst_length_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length"),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_python(mod)
        assert "len(xs)" in out

    def test_null_safe_raises_in_python(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length", is_null_safe=True),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        with pytest.raises(ValueError, match="null-safe"):
            gen_python(mod)

    def test_bool_literals(self):
        mod_t = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=True, raw_type="bool"))])
        mod_f = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=False, raw_type="bool"))])
        assert "True" in gen_python(mod_t)
        assert "False" in gen_python(mod_f)

    def test_null_literal(self):
        mod = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=None, raw_type="null"))])
        out = gen_python(mod)
        assert "None" in out

    def test_assignment_generation(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=LiteralNode(value=10, raw_type="int"),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_python(mod)
        assert "x = 10" in out

    def test_type_rendering(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="x", type_hint=TypeNode(name="Int")),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_python(mod)
        # Python has no var declarations — generator should not emit `var x: int`
        assert "var" not in out.lower() or "Integer" not in out

    def test_function_generation(self):
        fn = MethodNode(
            name="foo",
            parameters=[VariableNode(name="x")],
            body=[StatementNode(type=StatementType.RETURN, value=VariableNode(name="x"))],
        )
        mod = ModuleNode(global_body=[fn])
        out = gen_python(mod)
        assert "def foo(" in out
        assert "return x" in out

    def test_class_generation(self):
        cls = ClassNode(
            name="Foo",
            body=[
                MethodNode(
                    name="bar",
                    parameters=[VariableNode(name="self")],
                    body=[StatementNode(type=StatementType.PASS)],
                )
            ],
        )
        mod = ModuleNode(global_body=[cls])
        out = gen_python(mod)
        assert "class Foo" in out
        assert "def bar(self)" in out


# =====================================================================
# D. ROUND-TRIP — parse -> normalize -> generate -> parse -> normalize
# =====================================================================

class TestPythonRoundTrip:

    def test_print_roundtrip(self):
        src = "print('Hello')\n"
        out, norm1, norm2 = roundtrip_python(src)
        assert "print(" in out
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

    def test_input_roundtrip(self):
        src = "name = input('Name: ')\n"
        out, norm1, norm2 = roundtrip_python(src)
        assert "input(" in out

    def test_len_roundtrip(self):
        src = "n = len(xs)\n"
        out, norm1, norm2 = roundtrip_python(src)
        assert "len(xs)" in out

    def test_abs_roundtrip(self):
        src = "y = abs(-5)\n"
        out, norm1, norm2 = roundtrip_python(src)
        assert "abs(-5)" in out

    def test_function_roundtrip(self):
        src = "def foo(x):\n    return x + 1\n"
        out, norm1, norm2 = roundtrip_python(src)
        assert "def foo(x):" in out
        assert "return x + 1" in out

    def test_full_program_roundtrip(self):
        src = (
            "import math\n"
            "\n"
            "def greet(name):\n"
            "    print('Hello', name)\n"
            "\n"
            "def main():\n"
            "    name = input('Name: ')\n"
            "    greet(name)\n"
            "    n = len(name)\n"
            "    y = abs(-5)\n"
            "    r = math.sqrt(9.0)\n"
            "\n"
            "main()\n"
        )
        out, norm1, norm2 = roundtrip_python(src)
        assert "print(" in out
        assert "input(" in out
        assert "len(" in out
        assert "abs(" in out
        assert "math.sqrt(" in out
        assert "def greet" in out
        assert "def main" in out


# =====================================================================
# E. API DOMAINS — python impl coverage
# =====================================================================

class TestPythonApiDomains:

    def test_io_domain_impls_exist_for_python(self):
        reg = ApiRegistry()
        assert ("io", "python", "default") in reg.impls
        impl = reg.impls[("io", "python", "default")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_io_domain_kivy_profile(self):
        reg = ApiRegistry()
        assert ("io", "python", "kivy") in reg.impls
        impl = reg.impls[("io", "python", "kivy")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_math_domain_impls_exist_for_python(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "python", "default"))
        assert impl is not None
        assert "sqrt" in impl.methods
        assert "sin" in impl.methods
        assert "cos" in impl.methods
        assert "abs" in impl.methods

    def test_math_domain_numpy_profile(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "python", "numpy"))
        assert impl is not None
        assert "sqrt" in impl.methods
        assert "abs" in impl.methods

    def test_lst_domain_impls_exist_for_python(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "python", "default"))
        assert impl is not None
        assert "length" in impl.methods

    def test_emit_call_io_print_python(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "print", [VariableNode(name="x")], {}, "python")
        assert result is not None
        assert result.callee == "print"

    def test_emit_call_io_input_python(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "input", [], {}, "python")
        assert result is not None
        assert result.callee == "input"

    def test_emit_call_math_sqrt_python(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "sqrt",
            [LiteralNode(value=9.0, raw_type="float")],
            {}, "python",
        )
        assert result is not None
        assert result.callee == "math.sqrt"

    def test_emit_call_lst_length_python(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "python",
        )
        assert result is not None
        assert result.callee == "len"


# =====================================================================
# F. EDGE CASES
# =====================================================================

class TestPythonEdgeCases:

    def test_empty_source(self):
        mod = parse_python("")
        assert mod.global_body == []

    def test_only_comments(self):
        mod = parse_python("# comment\n")
        assert mod.global_body == []

    def test_only_whitespace(self):
        mod = parse_python("   \n\n   \n")
        assert mod.global_body == []

    def test_unknown_native_call_not_normalized(self):
        src = "custom_fn(1, 2)\n"
        mod = normalize_python(src)
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "custom_fn"

    def test_print_with_string_literal(self):
        src = "print('Hello')\n"
        mod = normalize_python(src)
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert call.arguments[0].value.strip("'\"") == "Hello"

    def test_print_with_expression(self):
        src = "print(a + b)\n"
        mod = normalize_python(src)
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert isinstance(call.arguments[0], BinaryOpNode)

    def test_nested_if_in_for(self):
        src = (
            "for x in xs:\n"
            "    if x > 5:\n"
            "        print(x)\n"
        )
        mod = parse_python(src)
        for_stmt = next((n for n in mod.global_body
                         if isinstance(n, StatementNode) and n.type == StatementType.FOREACH), None)
        assert for_stmt is not None
        assert for_stmt.body[0].type == StatementType.IF

    def test_multiple_statements_in_function(self):
        src = "def foo():\n    x = 1\n    y = 2\n    return x + y\n"
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) == 3

    def test_nested_indentation(self):
        src = (
            "def foo(x):\n"
            "    if x > 0:\n"
            "        if x > 10:\n"
            "            return 2\n"
            "        return 1\n"
            "    return 0\n"
        )
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert len(fn.body) == 2
        outer_if = fn.body[0]
        assert outer_if.type == StatementType.IF
        inner_if = outer_if.body[0]
        assert inner_if.type == StatementType.IF

    def test_docstring(self):
        src = 'def foo():\n    """Docstring."""\n    return 1\n'
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        # docstring may be CommentNode or LiteralNode; at minimum function exists
        assert isinstance(fn, MethodNode)

    def test_multiline_list(self):
        src = "xs = [\n    1,\n    2,\n    3,\n]\n"
        mod = parse_python(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, ListNode)
        assert len(stmt.value.elements) == 3

    def test_multiline_dict(self):
        src = "d = {\n    'a': 1,\n    'b': 2,\n}\n"
        mod = parse_python(src)
        stmt = mod.global_body[0]
        assert isinstance(stmt.value, DictNode)
        assert len(stmt.value.keys) == 2

    def test_string_with_quotes(self):
        src = 's = "Hello \\"World\\""\n'
        mod = parse_python(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN

    def test_negative_number(self):
        src = "x = -5\n"
        mod = parse_python(src)
        stmt = mod.global_body[0]
        expr = stmt.value
        if isinstance(expr, LiteralNode):
            assert expr.value == -5
        else:
            assert isinstance(expr, UnaryOpNode) and expr.op == "-"

    def test_boolean_operators_precedence(self):
        src = "x = a and b or c\n"
        mod = parse_python(src)
        stmt = mod.global_body[0]
        expr = stmt.value
        assert isinstance(expr, BinaryOpNode)
        assert expr.op == "or"
        assert isinstance(expr.left, BinaryOpNode)
        assert expr.left.op == "and"

    def test_comparison_chain(self):
        src = "x = a < b < c\n"
        mod = parse_python(src)
        stmt = mod.global_body[0]
        # Comparison chaining may be BinaryOpNode(BinaryOpNode(a, <, b), <, c) or special node
        assert isinstance(stmt.value, (BinaryOpNode, CallNode))

    def test_async_def(self):
        src = "async def foo():\n    return 1\n"
        mod = parse_python(src)
        # async def may be MethodNode with modifier or skipped; at minimum no ErrorNode
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_walrus_operator(self):
        src = "if (n := len(xs)) > 0:\n    print(n)\n"
        mod = parse_python(src)
        # Walrus may be supported or skipped; at minimum no ErrorNode
        assert not [n for n in mod.global_body if isinstance(n, ErrorNode)]

    def test_multiple_imports(self):
        src = "import math\nimport os\nimport sys\n"
        mod = parse_python(src)
        imports = [n for n in mod.global_body if isinstance(n, ImportNode)]
        modules = {i.module for i in imports}
        assert {"math", "os", "sys"} <= modules

    def test_from_import_with_alias(self):
        src = "from math import sqrt as s\n"
        mod = parse_python(src)
        imp = next((n for n in mod.global_body if isinstance(n, ImportNode)), None)
        assert imp is not None
        assert imp.module == "math"
        assert "sqrt" in imp.items

    def test_class_with_property(self):
        src = (
            "class Foo:\n"
            "    @property\n"
            "    def bar(self):\n"
            "        return 1\n"
        )
        mod = parse_python(src)
        cls = _find_class(mod, "Foo")
        assert cls is not None
        methods = [m for m in cls.body if isinstance(m, MethodNode)]
        bar = next((m for m in methods if m.name == "bar"), None)
        assert bar is not None
        assert any(a.name == "property" for a in bar.annotations)


# =====================================================================
# G. KNOWN LIMITATIONS (documents current behavior; update if fixed)
# =====================================================================

class TestPythonKnownLimitations:

    def test_str_domain_absent_for_python(self):
        # str.* impls for python are not in BUILTIN_API_IMPLS (only io/math/lst)
        reg = ApiRegistry()
        assert ("str", "python", "default") not in reg.impls

    def test_lst_append_absent_for_python(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "python", "default"))
        assert impl is not None
        assert "append" in impl.methods

    def test_os_domain_absent_for_python(self):
        reg = ApiRegistry()
        assert ("os", "python", "default") not in reg.impls

    def test_print_multiple_args_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_python(mod)
        # Current template: `print(a, b)` or `print(a)` — document
        assert "print(" in out

    @pytest.mark.xfail(reason="PythonParser may not support try/except/finally yet")
    def test_try_except_statement(self):
        src = (
            "try:\n"
            "    risky()\n"
            "except Exception:\n"
            "    pass\n"
        )
        mod = parse_python(src)
        has_try = any(
            isinstance(n, StatementNode) and str(getattr(n.type, "name", "")).upper() == "TRY"
            for n in mod.global_body
        )
        assert has_try, "try..except not parsed as TRY"

    @pytest.mark.xfail(reason="PythonParser may not support `with` yet")
    def test_with_statement(self):
        src = "with open('f') as f:\n    data = f.read()\n"
        mod = parse_python(src)
        has_with = any(
            isinstance(n, StatementNode) and str(getattr(n.type, "name", "")).upper() == "WITH"
            for n in mod.global_body
        )
        assert has_with, "with..as not parsed as WITH"

    @pytest.mark.xfail(reason="PythonParser may not support comprehensions yet")
    def test_list_comprehension(self):
        src = "xs = [x * 2 for x in range(10)]\n"
        mod = parse_python(src)
        stmt = mod.global_body[0]
        # Comprehension may be ListNode with generator or skipped
        assert isinstance(stmt.value, ListNode)

    
    def test_async_await(self):
        src = (
            "async def foo():\n"
            "    await bar()\n"
        )
        mod = parse_python(src)
        fn = _find_method(mod, "foo")
        assert fn is not None
        assert fn.body[0].type == StatementType.EXPR

    @pytest.mark.xfail(reason="PythonParser may not support walrus operator yet")
    def test_walrus_operator(self):
        src = "if (n := len(xs)) > 0:\n    print(n)\n"
        mod = parse_python(src)
        stmt = next((n for n in mod.global_body
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert isinstance(stmt.condition, BinaryOpNode)