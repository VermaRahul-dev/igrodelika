from __future__ import annotations

import pytest

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.api_schema import CallForm
from syntax.ast.nodes import (
    AccessNode,
    BinaryOpNode,
    CallNode,
    ClassNode,
    DirectiveNode,
    EnumNode,
    ErrorNode,
    ImportNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
    NewNode,
    PropertyNode,
    RangeNode,
    StatementNode,
    StatementType,
    SubscriptNode,
    TernaryOpNode,
    TypeNode,
    UnaryOpNode,
    VariableNode,
)
from syntax.ast.normalizer import AstNormalizer
from syntax.codegen import generate_code
from syntax.parsers.code import parse_code


def parse_pascal(src: str) -> ModuleNode:
    return parse_code(src, lang="pascal")


def normalize_pascal(src: str, profile: str = "default") -> ModuleNode:
    mod = parse_pascal(src)
    return AstNormalizer(source_lang="pascal", profile=profile).normalize(mod)


def gen_pascal(mod: ModuleNode, profile: str = "default") -> str:
    return generate_code(mod, "pascal", profile=profile, normalize=False)


def roundtrip_pascal(src: str, profile: str = "default"):
    norm1 = normalize_pascal(src, profile=profile)
    out = gen_pascal(norm1, profile=profile)
    norm2 = normalize_pascal(out, profile=profile)
    return out, norm1, norm2


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


def _top_level_statements(mod: ModuleNode):
    """Returns statements from MethodNode('main') if present, else global_body."""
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
# C. GENERATION — canonical UAST -> Pascal code
# =====================================================================

class TestPascalGeneration:

    def test_io_print_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[LiteralNode(value="Hello", raw_type="string")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_pascal(mod)
        assert "writeln(" in out
        assert "'Hello'" in out or '"Hello"' in out

    def test_io_print_multiple_args(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_pascal(mod)
        assert "writeln(" in out
        assert "a" in out and "b" in out

    def test_io_input_with_target(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=CallNode(
                callee=AccessNode(object=VariableNode(name="io"), property="input"),
                arguments=[],
            ),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_pascal(mod)
        assert "readln(x)" in out

    def test_io_input_with_prompt_ignored(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=CallNode(
                callee=AccessNode(object=VariableNode(name="io"), property="input"),
                arguments=[LiteralNode(value="Name", raw_type="string")],
            ),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_pascal(mod)
        assert "readln(x)" in out

    def test_math_sqrt_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
            arguments=[LiteralNode(value=9, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_pascal(mod)
        assert "sqrt(9)" in out

    def test_math_abs_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[LiteralNode(value=-5, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_pascal(mod)
        assert "abs(-5)" in out

    def test_lst_length_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length"),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_pascal(mod)
        assert "length(xs)" in out

    def test_bool_literals(self):
        mod_t = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=True, raw_type="bool"))])
        mod_f = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=False, raw_type="bool"))])
        assert "true" in gen_pascal(mod_t).lower()
        assert "false" in gen_pascal(mod_f).lower()

    def test_null_literal(self):
        mod = ModuleNode(global_body=[_stmt_expr(LiteralNode(value=None, raw_type="null"))])
        out = gen_pascal(mod)
        assert "nil" in out.lower()

    def test_null_safe_raises_in_pascal(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length", is_null_safe=True),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        with pytest.raises(ValueError, match="null-safe"):
            gen_pascal(mod)

    def test_assignment_uses_colon_equals(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=LiteralNode(value=10, raw_type="int"),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_pascal(mod)
        assert ":=" in out

    def test_type_rendering(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="x", type_hint=TypeNode(name="Int")),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_pascal(mod)
        assert "var" in out
        assert "integer" in out.lower()
        assert "x: integer;" in out.lower()

    def test_var_section_roundtrip(self):
        src = "var x: Integer; y: Real;\n"
        out, norm1, norm2 = roundtrip_pascal(src)
        assert "var" in out
        assert "x: integer;" in out.lower()
        assert "y: real;" in out.lower()
        assert out.count("var") == 1, f"only one `var` keyword expected, got {out.count('var')}"

    def test_function_return_type_rendering(self):
        fn = MethodNode(
            name="f",
            parameters=[],
            return_type=TypeNode(name="Int"),
            body=[StatementNode(type=StatementType.RETURN, value=LiteralNode(value=1, raw_type="int"))],
        )
        mod = ModuleNode(global_body=[fn])
        out = gen_pascal(mod)
        assert "function f" in out.lower()
        assert "integer" in out.lower()

    def test_case_generation(self):
        sw = StatementNode(
            type=StatementType.SWITCH,
            condition=VariableNode(name="x"),
            body=[
                StatementNode(
                    type=StatementType.CASE,
                    condition=LiteralNode(value=1, raw_type="int"),
                    body=[StatementNode(type=StatementType.ASSIGN,
                                        target=VariableNode(name="y"),
                                        value=LiteralNode(value=10, raw_type="int"))],
                ),
                StatementNode(
                    type=StatementType.CASE,
                    condition=LiteralNode(value=2, raw_type="int"),
                    body=[StatementNode(type=StatementType.ASSIGN,
                                        target=VariableNode(name="y"),
                                        value=LiteralNode(value=20, raw_type="int"))],
                ),
            ],
        )
        mod = ModuleNode(global_body=[sw])
        out = gen_pascal(mod)
        assert "case" in out.lower(), "SWITCH must generate Pascal `case`"
        assert "1:" in out
        assert "2:" in out
        assert "end;" in out

    def test_downto_generation(self):
        init = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(name="i", initial_value=LiteralNode(value=10, raw_type="int")),
            value=LiteralNode(value=10, raw_type="int"),
        )
        cond = BinaryOpNode(
            op=">=",
            left=VariableNode(name="i"),
            right=LiteralNode(value=1, raw_type="int"),
        )
        upd = BinaryOpNode(
            op="-=",
            left=VariableNode(name="i"),
            right=LiteralNode(value=1, raw_type="int"),
        )
        for_stmt = StatementNode(
            type=StatementType.FOR,
            target=init,
            condition=cond,
            update=upd,
            body=[StatementNode(type=StatementType.EXPR, value=CallNode(
                callee=VariableNode(name="Writeln"),
                arguments=[VariableNode(name="i")],
            ))],
        )
        mod = ModuleNode(global_body=[for_stmt])
        out = gen_pascal(mod)
        assert "downto" in out, f"expected `downto` for >= condition, got:\n{out}"

    def test_main_begin_end_generation(self):
        main = MethodNode(
            name="main",
            body=[StatementNode(type=StatementType.EXPR, value=CallNode(
                callee=VariableNode(name="Writeln"),
                arguments=[LiteralNode(value="Hi", raw_type="string")],
            ))],
        )
        mod = ModuleNode(global_body=[main])
        out = gen_pascal(mod)
        assert "begin" in out.lower(), "main block must generate `begin`"
        assert "end." in out, "main block must end with `end.`"
        assert "procedure main" not in out.lower(), "main block must NOT be `procedure main;`"


# =====================================================================
# D. ROUND-TRIP — parse -> normalize -> generate -> parse -> normalize
# =====================================================================

class TestPascalRoundTrip:

    def test_writeln_roundtrip(self):
        src = "begin\n  Writeln('Hello');\nend.\n"
        out, norm1, norm2 = roundtrip_pascal(src)
        assert "writeln(" in out
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

    def test_readln_roundtrip(self):
        src = "begin\n  Readln(x);\nend.\n"
        out, norm1, norm2 = roundtrip_pascal(src)
        assert "readln(x)" in out

    def test_sqrt_roundtrip(self):
        src = "begin\n  y := Sqrt(9);\nend.\n"
        out, norm1, norm2 = roundtrip_pascal(src)
        assert "sqrt(9)" in out

    def test_length_roundtrip(self):
        src = "begin\n  n := Length(xs);\nend.\n"
        out, norm1, norm2 = roundtrip_pascal(src)
        assert "length(xs)" in out

    def test_result_return_roundtrip(self):
        src = "function f(x: Integer): Integer;\nbegin\n  Result := x * 2;\nend;\n"
        out, norm1, norm2 = roundtrip_pascal(src)
        assert "Result" in out or ":=" in out or "Exit(" in out

    def test_full_program_roundtrip(self):
        src = (
            "program Main;\n"
            "var\n"
            "  x: Integer;\n"
            "  xs: array[1..10] of Integer;\n"
            "begin\n"
            "  Writeln('Hello');\n"
            "  Readln(x);\n"
            "  x := Sqrt(9);\n"
            "  x := Length(xs);\n"
            "end.\n"
        )
        out, norm1, norm2 = roundtrip_pascal(src)
        assert "writeln(" in out
        assert "readln(" in out
        assert "sqrt(" in out
        assert "length(" in out
        assert "begin" in out.lower()
        assert "end." in out


# =====================================================================
# E. API DOMAINS — pascal impl coverage
# =====================================================================

class TestPascalApiDomains:

    def test_io_domain_impls_exist_for_pascal(self):
        reg = ApiRegistry()
        assert ("io", "pascal", "default") in reg.impls
        impl = reg.impls[("io", "pascal", "default")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_math_domain_impls_exist_for_pascal(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "pascal", "default"))
        assert impl is not None
        assert "sqrt" in impl.methods
        assert "sin" in impl.methods
        assert "cos" in impl.methods
        assert "abs" in impl.methods

    def test_lst_domain_impls_exist_for_pascal(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "pascal", "default"))
        assert impl is not None
        assert "length" in impl.methods

    def test_emit_call_io_print_pascal(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "print", [VariableNode(name="x")], {}, "pascal")
        assert result is not None
        assert result.callee == "writeln"

    def test_emit_call_io_input_pascal(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "input", [], {}, "pascal")
        assert result is not None
        assert result.callee == "readln"
        assert result.hook == "pascal.readln_emit" or result.template is not None

    def test_emit_call_math_sqrt_pascal(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "sqrt",
            [LiteralNode(value=9, raw_type="int")],
            {}, "pascal",
        )
        assert result is not None
        assert result.callee == "sqrt"

    def test_emit_call_lst_length_pascal(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "pascal",
        )
        assert result is not None
        assert result.callee == "length"


# =====================================================================
# F. EDGE CASES
# =====================================================================

class TestPascalEdgeCases:

    def test_empty_source(self):
        mod = parse_pascal("")
        assert _top_level_statements(mod) == []

    def test_only_comments(self):
        mod = parse_pascal("// comment\n{ block }\n(* another *)\n")
        assert _top_level_statements(mod) == []

    def test_semicolon_only(self):
        mod = parse_pascal(";;;")
        assert _top_level_statements(mod) == []

    def test_unknown_native_call_not_normalized(self):
        src = "begin\n  custom_fn(1, 2);\nend.\n"
        mod = normalize_pascal(src)
        stmt = next((n for n in _top_level_statements(mod)
                     if isinstance(n, StatementNode) and n.type == StatementType.EXPR), None)
        assert stmt is not None
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "custom_fn"

    def test_writeln_with_string_literal(self):
        src = "begin\n  Writeln('Hello');\nend.\n"
        mod = normalize_pascal(src)
        stmt = next((n for n in _top_level_statements(mod)
                     if isinstance(n, StatementNode) and n.type == StatementType.EXPR), None)
        assert stmt is not None
        call = stmt.value
        assert call.callee.object.name == "io"
        arg = call.arguments[0]
        assert isinstance(arg, LiteralNode)
        assert arg.value.strip("'\"") == "Hello"

    def test_writeln_with_expression(self):
        src = "begin\n  Writeln(a + b);\nend.\n"
        mod = normalize_pascal(src)
        stmt = next((n for n in _top_level_statements(mod)
                     if isinstance(n, StatementNode) and n.type == StatementType.EXPR), None)
        assert stmt is not None
        call = stmt.value
        assert call.callee.object.name == "io"
        assert isinstance(call.arguments[0], BinaryOpNode)

    def test_nested_if_in_while(self):
        src = (
            "begin\n"
            "  while x > 0 do\n"
            "  begin\n"
            "    if x > 5 then y := 1;\n"
            "    x := x - 1;\n"
            "  end;\n"
            "end.\n"
        )
        mod = parse_pascal(src)
        while_stmt = next((n for n in _top_level_statements(mod)
                           if isinstance(n, StatementNode) and n.type == StatementType.WHILE), None)
        assert while_stmt is not None
        assert len(while_stmt.body) >= 1
        assert any(isinstance(s, StatementNode) and s.type == StatementType.IF
                   for s in while_stmt.body)

    def test_multiple_statements_in_begin_end(self):
        src = "begin\n  x := 1;\n  y := 2;\n  z := 3;\nend.\n"
        mod = parse_pascal(src)
        assigns = [n for n in _top_level_statements(mod)
                   if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN]
        assert len(assigns) == 3

    def test_empty_statement(self):
        src = "begin\n  ;\n  x := 1;\nend.\n"
        mod = parse_pascal(src)
        assigns = [n for n in _top_level_statements(mod)
                   if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN]
        assert assigns, "empty statement must not swallow the following assign"

    def test_negative_number(self):
        src = "begin\n  x := -5;\nend.\n"
        mod = parse_pascal(src)
        stmt = next((n for n in _top_level_statements(mod)
                     if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN), None)
        assert stmt is not None
        expr = stmt.value
        if isinstance(expr, LiteralNode):
            assert expr.value == -5
        else:
            assert isinstance(expr, UnaryOpNode) and expr.op == "-"

    def test_comparison_operators(self):
        src = "begin\n  if (a = b) or (c <> d) or (e <= f) or (g >= h) then x := 1;\nend.\n"
        mod = parse_pascal(src)
        stmt = next((n for n in _top_level_statements(mod)
                     if isinstance(n, StatementNode) and n.type == StatementType.IF), None)
        assert stmt is not None
        assert stmt.condition is not None


# =====================================================================
# G. KNOWN LIMITATIONS (documents current behavior; update if fixed)
# =====================================================================

class TestPascalKnownLimitations:

    def test_str_domain_absent_for_pascal(self):
        reg = ApiRegistry()
        assert ("str", "pascal", "default") not in reg.impls

    def test_lst_append_absent_for_pascal(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "pascal", "default"))
        assert impl is not None
        assert "append" not in impl.methods

    def test_writeln_multiple_args_only_first(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_pascal(mod)
        assert "writeln(" in out

    def test_readln_multiple_vars_only_last_target(self):
        src = "begin\n  Readln(x, y);\nend.\n"
        mod = normalize_pascal(src)
        stmt = next((n for n in _top_level_statements(mod)
                     if isinstance(n, StatementNode) and n.type == StatementType.ASSIGN), None)
        if stmt is not None:
            assert stmt.target.name == "y"
            assert len(stmt.value.arguments) == 1
            assert stmt.value.arguments[0].name == "x"
