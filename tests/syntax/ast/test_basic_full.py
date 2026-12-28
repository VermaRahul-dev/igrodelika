# tests/test_basic_full.py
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


def parse_basic(src: str) -> ModuleNode:
    return parse_code(src, lang="basic")


def normalize_basic(src: str, profile: str = "default") -> ModuleNode:
    mod = parse_basic(src)
    return AstNormalizer(source_lang="basic", profile=profile).normalize(mod)


def gen_basic(mod: ModuleNode, profile: str = "default") -> str:
    return generate_code(mod, "basic", profile=profile, normalize=False)


def roundtrip_basic(src: str, profile: str = "default"):
    norm1 = normalize_basic(src, profile=profile)
    out = gen_basic(norm1, profile=profile)
    norm2 = normalize_basic(out, profile=profile)
    return out, norm1, norm2


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


def _find_method(mod: ModuleNode, name: str):
    for n in mod.global_body:
        if isinstance(n, MethodNode) and n.name.lower() == name.lower():
            return n
    return None


# =====================================================================
# A. PARSING — BASIC constructs produce expected UAST
# =====================================================================

class TestBasicParsing:

    def test_print_string(self):
        mod = parse_basic('PRINT "Hello"\n')
        assert len(mod.global_body) == 1
        stmt = mod.global_body[0]
        assert isinstance(stmt, StatementNode)
        assert stmt.type == StatementType.EXPR
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "PRINT"
        assert len(call.arguments) == 1
        assert isinstance(call.arguments[0], LiteralNode)
        assert call.arguments[0].value.strip('"') == "Hello"

    def test_print_variable(self):
        mod = parse_basic("PRINT x\n")
        call = mod.global_body[0].value
        assert call.callee.name == "PRINT"
        assert call.arguments[0].name == "x"

    def test_print_multiple_comma(self):
        mod = parse_basic("PRINT a, b\n")
        call = mod.global_body[0].value
        assert [a.name for a in call.arguments] == ["a", "b"]

    def test_print_multiple_semicolon(self):
        mod = parse_basic("PRINT a; b\n")
        call = mod.global_body[0].value
        assert [a.name for a in call.arguments] == ["a", "b"]

    def test_print_no_args(self):
        mod = parse_basic("PRINT\n")
        call = mod.global_body[0].value
        assert call.callee.name == "PRINT"
        assert call.arguments == []

    def test_print_trailing_semicolon(self):
        mod = parse_basic('PRINT "Hello";\n')
        call = mod.global_body[0].value
        assert call.callee.name == "PRINT"
        assert len(call.arguments) == 1

    def test_input_variable(self):
        mod = parse_basic("INPUT x\n")
        call = mod.global_body[0].value
        assert call.callee.name == "INPUT"
        assert len(call.arguments) == 1
        assert call.arguments[0].name == "x"

    def test_input_with_prompt_semicolon(self):
        mod = parse_basic('INPUT "Name"; x\n')
        call = mod.global_body[0].value
        assert call.callee.name == "INPUT"
        assert len(call.arguments) == 2
        assert call.arguments[0].value.strip('"') == "Name"
        assert call.arguments[1].name == "x"

    def test_input_with_prompt_comma(self):
        mod = parse_basic('INPUT "Name", x\n')
        call = mod.global_body[0].value
        assert call.callee.name == "INPUT"
        assert len(call.arguments) == 2
        assert call.arguments[1].name == "x"

    def test_cls_command(self):
        mod = parse_basic("CLS\n")
        call = mod.global_body[0].value
        assert call.callee.name == "CLS"
        assert call.arguments == []

    def test_plot_command(self):
        mod = parse_basic("PLOT 10, 20\n")
        call = mod.global_body[0].value
        assert call.callee.name == "PLOT"
        assert [a.value for a in call.arguments] == [10, 20]

    def test_let_assignment(self):
        mod = parse_basic("LET x = 10\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.target.name == "x"
        assert stmt.value.value == 10

    def test_assignment_without_let(self):
        mod = parse_basic("x = 10\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.target.name == "x"
        assert stmt.value.value == 10

    def test_dim_single(self):
        mod = parse_basic("DIM x AS INTEGER\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "x"
        assert stmt.target.type_hint.name == "INTEGER"

    def test_dim_multi_shared_type(self):
        # DIM a, b AS INTEGER -> both a and b get INTEGER
        mod = parse_basic("DIM a, b AS INTEGER\n")
        stmt = mod.global_body[0]
        items = stmt.inits if stmt.inits else [stmt]
        names = []
        for it in items:
            if isinstance(it, StatementNode) and it.target:
                names.append(it.target.name)
            elif isinstance(it, VariableNode):
                names.append(it.name)
        assert set(names) == {"a", "b"}
        for it in items:
            if isinstance(it, StatementNode) and it.target:
                assert it.target.type_hint is not None
                assert it.target.type_hint.name == "INTEGER"
            elif isinstance(it, VariableNode):
                assert it.type_hint is not None
                assert it.type_hint.name == "INTEGER"

    def test_dim_array_ignores_bounds(self):
        mod = parse_basic("DIM grid(10, 10)\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL

    def test_const_declaration(self):
        mod = parse_basic("CONST MAX = 100\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.VAR_DECL
        assert stmt.target.name == "MAX"
        assert stmt.target.is_mutable is False
        assert stmt.target.initial_value.value == 100

    def test_sub_procedure(self):
        src = "SUB greet(name AS STRING)\nPRINT name\nEND SUB\n"
        mod = parse_basic(src)
        fn = _find_method(mod, "greet")
        assert fn is not None
        assert len(fn.parameters) == 1
        assert fn.parameters[0].name == "name"
        assert fn.parameters[0].type_hint.name == "STRING"
        assert len(fn.body) == 1

    def test_function_return_type(self):
        src = "FUNCTION double_it(x AS INTEGER) AS INTEGER\nRETURN x * 2\nEND FUNCTION\n"
        mod = parse_basic(src)
        fn = _find_method(mod, "double_it")
        assert fn is not None
        assert fn.return_type is not None
        assert fn.return_type.name == "INTEGER"
        assert fn.body[0].type == StatementType.RETURN

    def test_def_fn(self):
        mod = parse_basic("DEF FN d(x, y) = SQR(x*x + y*y)\n")
        fn = _find_method(mod, "FN_d")
        assert fn is not None
        assert len(fn.parameters) == 2
        assert fn.body[0].type == StatementType.RETURN
        assert isinstance(fn.body[0].value, CallNode)
        assert fn.body[0].value.callee.name == "SQR"

    def test_if_single_line(self):
        mod = parse_basic('IF x > 10 THEN PRINT "OK"\n')
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.IF
        assert isinstance(stmt.condition, BinaryOpNode)
        assert stmt.condition.op == ">"
        assert len(stmt.body) == 1
        assert stmt.body[0].value.callee.name == "PRINT"

    def test_if_single_line_else(self):
        mod = parse_basic('IF x > 10 THEN PRINT "OK" ELSE PRINT "NO"\n')
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.IF
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1
        assert stmt.else_body[0].value.callee.name == "PRINT"

    def test_if_single_line_colon_separates(self):
        # REQUIRES FIX 4: `: stmt2` after IF is NOT part of IF.body
        src = 'IF x > 10 THEN PRINT "OK": PRINT "Done"\n'
        mod = parse_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.IF
        # Only PRINT "OK" is inside IF.body
        assert len(stmt.body) == 1
        # PRINT "Done" is a separate top-level statement
        assert len(mod.global_body) >= 2
        next_stmt = mod.global_body[1]
        assert next_stmt.type == StatementType.EXPR
        assert next_stmt.value.callee.name == "PRINT"

    def test_if_multiline(self):
        src = 'IF x > 10 THEN\nPRINT "OK"\nEND IF\n'
        mod = parse_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.IF
        assert len(stmt.body) == 1

    def test_if_elseif_else_multiline(self):
        src = (
            "IF x > 10 THEN\n"
            "PRINT \"HIGH\"\n"
            "ELSEIF x > 5 THEN\n"
            "PRINT \"MID\"\n"
            "ELSE\n"
            "PRINT \"LOW\"\n"
            "END IF\n"
        )
        mod = parse_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.IF
        assert len(stmt.body) == 1
        assert len(stmt.else_body) == 1
        elif_node = stmt.else_body[0]
        assert elif_node.type == StatementType.IF
        assert len(elif_node.body) == 1
        assert len(elif_node.else_body) == 1

    def test_for_to_step(self):
        src = "FOR i = 1 TO 10 STEP 2\nPRINT i\nNEXT i\n"
        mod = parse_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.FOR
        assert stmt.body[0].value.callee.name == "PRINT"

    def test_for_no_step(self):
        src = "FOR i = 1 TO 10\nPRINT i\nNEXT\n"
        mod = parse_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.FOR

    def test_while_wend(self):
        src = "WHILE x > 0\nx = x - 1\nWEND\n"
        mod = parse_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.WHILE
        assert stmt.condition is not None
        assert len(stmt.body) == 1

    def test_do_while_loop(self):
        src = "DO WHILE x > 0\nx = x - 1\nLOOP\n"
        mod = parse_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.WHILE
        assert stmt.condition is not None

    def test_do_loop_until_negates_condition(self):
        # REQUIRES FIX 5: LOOP UNTIL cond -> WHILE not cond
        src = "DO\nx = x + 1\nLOOP UNTIL x > 10\n"
        mod = parse_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.WHILE
        assert stmt.condition is not None
        assert isinstance(stmt.condition, UnaryOpNode)
        assert stmt.condition.op == "not"

    def test_goto_number(self):
        mod = parse_basic("GOTO 100\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.GOTO
        assert isinstance(stmt.target, LiteralNode)
        assert stmt.target.value == 100

    def test_goto_label(self):
        mod = parse_basic("GOTO loop_start\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.GOTO
        assert stmt.target.name == "loop_start"

    def test_gosub(self):
        mod = parse_basic("GOSUB 500\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.GOSUB
        assert stmt.target.value == 500

    def test_return_statement(self):
        mod = parse_basic("RETURN\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.RETURN

    def test_end_statement(self):
        mod = parse_basic("END\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.RETURN

    def test_stop_statement(self):
        mod = parse_basic("STOP\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.RETURN

    def test_line_number_label(self):
        mod = parse_basic('10 PRINT "HI"\n')
        assert len(mod.global_body) >= 1
        assert mod.global_body[0].type == StatementType.LABEL
        assert mod.global_body[0].target.value == 10

    def test_rem_comment_skipped(self):
        mod = parse_basic("REM this is a comment\nPRINT x\n")
        # Comment may be skipped; at minimum PRINT x parses
        assert any(
            isinstance(n, StatementNode) and n.type == StatementType.EXPR
            for n in mod.global_body
        )

    def test_not_precedence(self):
        # REQUIRES FIX 6: NOT x = 10 -> NOT (x = 10)
        mod = parse_basic("y = NOT x = 10\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert isinstance(stmt.value, UnaryOpNode)
        assert stmt.value.op == "not"
        assert isinstance(stmt.value.operand, BinaryOpNode)
        assert stmt.value.operand.op == "="

    def test_operator_precedence(self):
        mod = parse_basic("y = 1 + 2 * 3\n")
        stmt = mod.global_body[0]
        expr = stmt.value
        assert isinstance(expr, BinaryOpNode) and expr.op == "+"
        assert isinstance(expr.right, BinaryOpNode) and expr.right.op == "*"

    def test_power_operator(self):
        mod = parse_basic("y = 2 ^ 3\n")
        expr = mod.global_body[0].value
        assert isinstance(expr, BinaryOpNode) and expr.op == "^"

    def test_unary_not(self):
        mod = parse_basic("y = NOT flag\n")
        expr = mod.global_body[0].value
        assert isinstance(expr, UnaryOpNode)
        assert expr.op == "not"

    def test_sub_call_without_parens(self):
        mod = parse_basic("DrawEnemy 10, 20\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.EXPR
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "DrawEnemy"
        assert [a.value for a in call.arguments] == [10, 20]


# =====================================================================
# B. NORMALIZATION — types, collections, API
# =====================================================================

class TestBasicNormalization:

    def test_print_normalized_to_io_print(self):
        mod = normalize_basic('PRINT "Hello"\n')
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert len(call.arguments) == 1

    def test_print_multiple_args_normalized(self):
        mod = normalize_basic("PRINT a, b\n")
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert [a.name for a in call.arguments] == ["a", "b"]

    def test_input_lifted_to_assign(self):
        mod = normalize_basic("INPUT x\n")
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.target.name == "x"
        assert isinstance(stmt.value, CallNode)
        assert stmt.value.callee.object.name == "io"
        assert stmt.value.callee.property == "input"
        assert stmt.value.arguments == []

    def test_input_with_prompt_lifted(self):
        mod = normalize_basic('INPUT "Name"; x\n')
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.target.name == "x"
        assert stmt.value.callee.property == "input"
        assert len(stmt.value.arguments) == 1
        assert stmt.value.arguments[0].value.strip('"') == "Name"

    def test_sqr_normalized_to_math_sqrt(self):
        # REQUIRES FIX 1: ApiImpl("math", "basic") with SQR
        mod = normalize_basic("y = SQR(9)\n")
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "sqrt"

    def test_sin_cos_normalized(self):
        # REQUIRES FIX 1
        mod = normalize_basic("a = SIN(1)\nb = COS(2)\n")
        c1 = mod.global_body[0].value
        c2 = mod.global_body[1].value
        assert c1.callee.object.name == "math" and c1.callee.property == "sin"
        assert c2.callee.object.name == "math" and c2.callee.property == "cos"

    def test_abs_normalized(self):
        # REQUIRES FIX 1
        mod = normalize_basic("y = ABS(-5)\n")
        call = mod.global_body[0].value
        assert call.callee.object.name == "math"
        assert call.callee.property == "abs"

    def test_len_normalized_to_lst_length(self):
        # REQUIRES FIX 2: ApiImpl("lst", "basic") with LEN
        mod = normalize_basic("n = LEN(xs)\n")
        call = mod.global_body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "lst"
        assert call.callee.property == "length"
        assert len(call.arguments) == 1
        assert call.arguments[0].name == "xs"

    def test_type_normalization(self):
        mod = normalize_basic("DIM x AS INTEGER\nDIM y AS DOUBLE\nDIM s AS STRING\n")
        types = {
            s.target.name: s.target.type_hint.name
            for s in mod.global_body
            if isinstance(s, StatementNode) and s.target and s.target.type_hint
        }
        assert types["x"] == "Int"
        assert types["y"] == "Float"
        assert types["s"] == "String"

    def test_idempotency(self):
        src = 'PRINT "Hi"\nINPUT x\nn = LEN(xs)\ny = SQR(9)\n'
        norm1 = normalize_basic(src)
        norm2 = AstNormalizer(source_lang="basic").normalize(norm1)
        assert norm1 == norm2

    def test_nested_call_in_print(self):
        mod = normalize_basic("PRINT SQR(9)\n")
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        inner = call.arguments[0]
        assert isinstance(inner, CallNode)
        assert inner.callee.object.name == "math"
        assert inner.callee.property == "sqrt"


# =====================================================================
# C. GENERATION — canonical UAST -> BASIC code
# =====================================================================

class TestBasicGeneration:

    def test_io_print_single(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[LiteralNode(value="Hello", raw_type="string")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_basic(mod)
        assert 'PRINT "Hello"' in out

    def test_io_print_multiple_args(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_basic(mod)
        assert "PRINT a; b" in out or "PRINT a, b" in out

    def test_io_print_no_args(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_basic(mod)
        assert "PRINT" in out
        # No dangling space
        assert "PRINT \n" not in out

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
        out = gen_basic(mod)
        assert "INPUT x" in out

    def test_io_input_with_prompt(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="x"),
            value=CallNode(
                callee=AccessNode(object=VariableNode(name="io"), property="input"),
                arguments=[LiteralNode(value="Name", raw_type="string")],
            ),
        )
        mod = ModuleNode(global_body=[assign])
        out = gen_basic(mod)
        assert 'INPUT "Name"; x' in out

    def test_math_sqrt_generation(self):
        # REQUIRES FIX 1
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
            arguments=[LiteralNode(value=9, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_basic(mod)
        assert "SQR(9)" in out

    def test_math_abs_generation(self):
        # REQUIRES FIX 1
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[LiteralNode(value=-5, raw_type="int")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_basic(mod)
        assert "ABS(-5)" in out or "ABS(0 - 5)" in out

    def test_lst_length_generation(self):
        # REQUIRES FIX 2
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length"),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_basic(mod)
        assert "LEN(xs)" in out

    def test_null_safe_raises_in_basic(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length", is_null_safe=True),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        with pytest.raises(ValueError, match="null-safe"):
            gen_basic(mod)


# =====================================================================
# D. ROUND-TRIP — parse -> normalize -> generate -> parse -> normalize
# =====================================================================

class TestBasicRoundTrip:

    def test_print_roundtrip_single(self):
        src = 'PRINT "Hello"\n'
        out, norm1, norm2 = roundtrip_basic(src)
        assert 'PRINT "Hello"' in out
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

    def test_print_roundtrip_multiple(self):
        # REQUIRES FIX 3
        src = "PRINT a; b\n"
        out, norm1, norm2 = roundtrip_basic(src)
        assert "PRINT a" in out and "b" in out

    def test_input_roundtrip(self):
        src = "INPUT x\n"
        out, norm1, norm2 = roundtrip_basic(src)
        assert "INPUT x" in out

    def test_input_prompt_roundtrip(self):
        src = 'INPUT "Name"; x\n'
        out, norm1, norm2 = roundtrip_basic(src)
        assert 'INPUT "Name"; x' in out

    def test_math_sqrt_roundtrip(self):
        # REQUIRES FIX 1
        src = "y = SQR(9)\n"
        out, norm1, norm2 = roundtrip_basic(src)
        assert "SQR(9)" in out

    def test_lst_length_roundtrip(self):
        # REQUIRES FIX 2
        src = "n = LEN(xs)\n"
        out, norm1, norm2 = roundtrip_basic(src)
        assert "LEN(xs)" in out

    def test_full_program_roundtrip(self):
        src = (
            "DIM score AS INTEGER\n"
            "INPUT \"Name\"; player_name\n"
            'PRINT "Hello"\n'
            "score = SQR(16)\n"
            "n = LEN(xs)\n"
            "IF score > 10 THEN\n"
            "  PRINT score\n"
            "END IF\n"
        )
        out, norm1, norm2 = roundtrip_basic(src)
        assert 'INPUT "Name"; player_name' in out
        assert 'PRINT "Hello"' in out
        assert "SQR(16)" in out
        assert "LEN(xs)" in out


# =====================================================================
# E. API DOMAINS — basic impl coverage
# =====================================================================

class TestBasicApiDomains:

    def test_io_domain_impls_exist_for_basic(self):
        reg = ApiRegistry()
        assert ("io", "basic", "default") in reg.impls
        impl = reg.impls[("io", "basic", "default")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_math_domain_impls_exist_for_basic(self):
        # REQUIRES FIX 1
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "basic", "default"))
        assert impl is not None
        assert "sqrt" in impl.methods
        assert "sin" in impl.methods
        assert "cos" in impl.methods
        assert "abs" in impl.methods

    def test_lst_domain_impls_exist_for_basic(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "basic", "default"))
        assert impl is not None
        assert "length" in impl.methods

    def test_emit_call_io_print_basic(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "print", [VariableNode(name="x")], {}, "basic")
        assert result is not None
        assert result.callee == "PRINT"
        assert result.form == CallForm.STATEMENT

    def test_emit_call_io_input_basic(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "input", [], {}, "basic")
        assert result is not None
        assert result.callee == "INPUT"
        assert result.hook == "basic.input_emit"

    def test_emit_call_math_sqrt_basic(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "sqrt",
            [LiteralNode(value=9, raw_type="int")],
            {}, "basic",
        )
        assert result is not None
        assert result.callee == "SQR"

    def test_emit_call_lst_length_basic(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "lst", "length",
            [VariableNode(name="xs")],
            {}, "basic",
        )
        assert result is not None
        assert result.callee == "LEN"


# =====================================================================
# F. EDGE CASES
# =====================================================================

class TestBasicEdgeCases:

    def test_empty_source(self):
        mod = parse_basic("")
        assert mod.global_body == []

    def test_only_comments(self):
        mod = parse_basic("REM comment\n' another comment\n")
        assert isinstance(mod, ModuleNode)

    def test_unknown_native_call_not_normalized(self):
        mod = normalize_basic("custom_fn 1, 2\n")
        stmt = mod.global_body[0]
        call = stmt.value
        assert isinstance(call, CallNode)
        assert call.callee.name == "custom_fn"

    def test_print_with_string_literal(self):
        mod = normalize_basic('PRINT "Hello"\n')
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert call.arguments[0].value.strip('"') == "Hello"

    def test_print_with_expression(self):
        mod = normalize_basic("PRINT a + b\n")
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert isinstance(call.arguments[0], BinaryOpNode)

    def test_colon_separated_statements(self):
        mod = parse_basic("x = 1: y = 2\n")
        assert len(mod.global_body) == 2
        assert mod.global_body[0].type == StatementType.ASSIGN
        assert mod.global_body[1].type == StatementType.ASSIGN

    def test_line_number_and_statement(self):
        mod = parse_basic('10 PRINT "HI"\n20 END\n')
        assert len(mod.global_body) >= 2

    def test_sub_call_no_parens(self):
        mod = normalize_basic("DrawEnemy 10, 20\n")
        call = mod.global_body[0].value
        assert call.callee.name == "DrawEnemy"
        assert [a.value for a in call.arguments] == [10, 20]

    def test_negative_literal(self):
        mod = parse_basic("x = -5\n")
        expr = mod.global_body[0].value
        # Either LiteralNode(-5) or UnaryOpNode('-', LiteralNode(5))
        if isinstance(expr, LiteralNode):
            assert expr.value == -5
        else:
            assert isinstance(expr, UnaryOpNode) and expr.op == "-"

    def test_nested_if_in_for(self):
        src = "FOR i = 1 TO 10\nIF i > 5 THEN\nPRINT i\nEND IF\nNEXT i\n"
        mod = parse_basic(src)
        for_stmt = mod.global_body[0]
        assert for_stmt.type == StatementType.FOR
        assert for_stmt.body[0].type == StatementType.IF


# =====================================================================
# G. KNOWN LIMITATIONS (documents current behavior; update if fixed)
# =====================================================================

class TestBasicKnownLimitations:

    def test_print_at_not_canonical(self):
        # ZX Spectrum PRINT AT — AT stays as CallNode(AT, ...)
        mod = normalize_basic('PRINT AT 5, 10; "Hello"\n')
        call = mod.global_body[0].value
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        # AT is an uncanonicalized CallNode inside args
        at_arg = call.arguments[0]
        assert isinstance(at_arg, CallNode)
        assert at_arg.callee.name.upper() == "AT"

    def test_print_trailing_semicolon_lost(self):
        # Trailing `;` in PRINT "Hello"; is not preserved
        src = 'PRINT "Hello";\n'
        out, norm1, norm2 = roundtrip_basic(src)
        assert 'PRINT "Hello"' in out
        # Trailing `;` may be lost — documented
        # (if fixed, update this assertion)

    def test_input_multiple_vars_only_last_target(self):
        # INPUT x, y — only y becomes assign_target; x becomes prompt
        src = "INPUT x, y\n"
        mod = normalize_basic(src)
        stmt = mod.global_body[0]
        assert stmt.type == StatementType.ASSIGN
        assert stmt.target.name == "y"
        # x becomes an arg to io.input (prompt) — semantically wrong but current behavior
        assert len(stmt.value.arguments) == 1
        assert stmt.value.arguments[0].name == "x"

    def test_str_domain_absent_for_basic(self):
        # str.* impls for basic are not in BUILTIN_API_IMPLS
        reg = ApiRegistry()
        assert ("str", "basic", "default") not in reg.impls

    def test_lst_append_absent_for_basic(self):
        # lst.append for basic is not implemented
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "basic", "default"))
        assert impl is not None
        assert "append" not in impl.methods

    def test_select_case_supported(self):
        src = (
            "SELECT CASE x\n"
            "CASE 1\n"
            "  y = 10\n"
            "CASE 2\n"
            "  y = 20\n"
            "END SELECT\n"
        )
        mod = parse_basic(src)
        has_switch = any(
            isinstance(n, StatementNode) and n.type == StatementType.SWITCH
            for n in mod.global_body
        )
        assert has_switch is True
