import math
import pytest

from syntax.ast.nodes import (
    AccessNode,
    BaseExpression,
    BinaryOpNode,
    CallNode,
    DictNode,
    ListNode,
    LiteralNode,
    SubscriptNode,
    TernaryOpNode,
    TupleNode,
    UnaryOpNode,
    VariableNode,
)
from syntax.lexer import Lexer, TokenType
from syntax.parsers.code.base_code_parser import BaseCodeParser, ParseError, Scope


def parse_expr(code: str, lang: str = "py") -> BaseExpression:
    """Helper to tokenize and parse a single expression via BaseCodeParser."""
    tokens = Lexer(lang).tokenize(code)
    parser = BaseCodeParser(tokens, source_text=code)
    return parser.parse_expression()


# =====================================================================
# 1. OPERATOR PRECEDENCE & PARENTHESES
# =====================================================================

def test_operator_precedence():
    """Multiplication and power bind tighter than addition."""
    # 2 + 3 * 4 ** 2  ->  2 + (3 * (4 ** 2))
    ast = parse_expr("2 + 3 * 4 ** 2")
    assert isinstance(ast, BinaryOpNode)
    assert ast.op == "+"
    assert isinstance(ast.left, LiteralNode) and ast.left.value == 2

    mul = ast.right
    assert isinstance(mul, BinaryOpNode) and mul.op == "*"
    assert isinstance(mul.left, LiteralNode) and mul.left.value == 3

    power = mul.right
    assert isinstance(power, BinaryOpNode) and power.op == "**"
    assert power.left.value == 4 and power.right.value == 2


def test_right_associative_power():
    """2 ** 3 ** 2 must parse as 2 ** (3 ** 2), not (2 ** 3) ** 2."""
    ast = parse_expr("2 ** 3 ** 2")
    assert isinstance(ast, BinaryOpNode) and ast.op == "**"
    assert ast.left.value == 2
    assert isinstance(ast.right, BinaryOpNode) and ast.right.op == "**"


def test_parentheses_override_precedence():
    """(2 + 3) * (4 - 1)"""
    ast = parse_expr("(2 + 3) * (4 - 1)")
    assert isinstance(ast, BinaryOpNode) and ast.op == "*"
    assert isinstance(ast.left, BinaryOpNode) and ast.left.op == "+"
    assert isinstance(ast.right, BinaryOpNode) and ast.right.op == "-"


def test_unary_and_postfix_operators():
    """Unary minus, logical not, and C++ postfix increment."""
    ast = parse_expr("-x + !flag", lang="cpp")
    assert isinstance(ast, BinaryOpNode) and ast.op == "+"
    assert isinstance(ast.left, UnaryOpNode) and ast.left.op == "-" and not ast.left.is_postfix
    assert isinstance(ast.right, UnaryOpNode) and ast.right.op == "!"

    post = parse_expr("i++", lang="cpp")
    assert isinstance(post, UnaryOpNode) and post.op == "++" and post.is_postfix


# =====================================================================
# 2. POSTFIX CHAINS: CALLS, MEMBER ACCESS, SUBSCRIPTS, SLICES
# =====================================================================

def test_chained_access_calls_and_subscripts():
    """enemy.inventory[0].use(target, power=10)"""
    ast = parse_expr("enemy.inventory[0].use(target, power=10)")
    assert isinstance(ast, CallNode)
    assert len(ast.arguments) == 1
    assert "power" in ast.keyword_args

    # Callee must be AccessNode(..., property='use')
    use_access = ast.callee
    assert isinstance(use_access, AccessNode) and use_access.property == "use"

    # Object before '.use' must be SubscriptNode(..., index=0)
    subscript = use_access.object
    assert isinstance(subscript, SubscriptNode)
    assert isinstance(subscript.index, LiteralNode) and subscript.index.value == 0


def test_null_safe_and_cpp_namespace_access():
    """Kotlin '?.' and C++ '::' / '->' operators."""
    kt_ast = parse_expr("player?.weapon?.damage", lang="kt")
    assert isinstance(kt_ast, AccessNode) and kt_ast.is_null_safe is True
    assert isinstance(kt_ast.object, AccessNode) and kt_ast.object.is_null_safe is True

    cpp_ast = parse_expr("std::math::clamp", lang="cpp")
    assert isinstance(cpp_ast, AccessNode) and cpp_ast.property == "clamp"


def test_python_slices():
    """arr[1:10:2] and arr[:5]"""
    full_slice = parse_expr("arr[1:10:2]")
    assert isinstance(full_slice, SubscriptNode)
    assert full_slice.index is None
    assert full_slice.slice_start.value == 1
    assert full_slice.slice_stop.value == 10
    assert full_slice.slice_step.value == 2

    short_slice = parse_expr("arr[:5]")
    assert short_slice.slice_start is None
    assert short_slice.slice_stop.value == 5
    assert short_slice.slice_step is None


# =====================================================================
# 3. TERNARY & COLLECTIONS
# =====================================================================

def test_ternary_operator():
    """hp > 0 ? 100 : 0"""
    ast = parse_expr("hp > 0 ? 100 : 0", lang="cpp")
    assert isinstance(ast, TernaryOpNode)
    assert isinstance(ast.condition, BinaryOpNode) and ast.condition.op == ">"
    assert ast.true_expr.value == 100
    assert ast.false_expr.value == 0


def test_collections_list_dict_tuple():
    """[1, 2], {'a': 10}, (1, 2, 3), ()"""
    lst = parse_expr("[1, 2 + 3]")
    assert isinstance(lst, ListNode) and len(lst.elements) == 2

    dct = parse_expr('{"hp": 100, "mana": 50}')
    assert isinstance(dct, DictNode) and len(dct.keys) == 2

    tpl = parse_expr("(10, 20, 30)")
    assert isinstance(tpl, TupleNode) and len(tpl.elements) == 3

    empty_tpl = parse_expr("()")
    assert isinstance(empty_tpl, TupleNode) and len(empty_tpl.elements) == 0


# =====================================================================
# 4. BACKTRACKING (try_parse), SCOPES & ERROR RECOVERY
# =====================================================================

def test_try_parse_backtracking():
    """Failed speculative parse must restore exact token position."""
    tokens = Lexer("py").tokenize("a + b")
    parser = BaseCodeParser(tokens)

    def failing_rule():
        parser.consume()  # eats 'a'
        parser.expect(TokenType.SYMBOL, "=")  # fails on '+'

    assert parser.try_parse(failing_rule) is None
    assert parser.pos == 0
    assert parser.peek().value == "a"


def test_scope_stack():
    parser = BaseCodeParser(Lexer("py").tokenize(""))
    assert parser.current_scope == Scope.MODULE
    parser.push_scope(Scope.CLASS)
    parser.push_scope(Scope.FUNCTION)
    assert parser.current_scope == Scope.FUNCTION
    parser.pop_scope()
    assert parser.current_scope == Scope.CLASS
    parser.pop_scope()
    assert parser.current_scope == Scope.MODULE


def test_syntax_error_raises_parse_error():
    with pytest.raises(ParseError):
        parse_expr("(1 + 2")


# =====================================================================
# 5. MINI CALCULATOR EVALUATION DEMO (WITH FUNCTION CONTEXT)
# =====================================================================

def eval_ast(node: BaseExpression, vars_ctx: dict, funcs_ctx: dict):
    """Reference evaluator showing how BaseCodeParser powers game formula calculators."""
    if isinstance(node, LiteralNode):
        return node.value
    if isinstance(node, VariableNode):
        return vars_ctx[node.name]
    if isinstance(node, UnaryOpNode):
        val = eval_ast(node.operand, vars_ctx, funcs_ctx)
        return -val if node.op == "-" else +val
    if isinstance(node, BinaryOpNode):
        l = eval_ast(node.left, vars_ctx, funcs_ctx)
        r = eval_ast(node.right, vars_ctx, funcs_ctx)
        ops = {
            "+": lambda a, b: a + b,
            "-": lambda a, b: a - b,
            "*": lambda a, b: a * b,
            "/": lambda a, b: a / b,
            "**": lambda a, b: a ** b,
            ">": lambda a, b: a > b,
        }
        return ops[node.op](l, r)
    if isinstance(node, TernaryOpNode):
        cond = eval_ast(node.condition, vars_ctx, funcs_ctx)
        return eval_ast(node.true_expr if cond else node.false_expr, vars_ctx, funcs_ctx)
    if isinstance(node, CallNode) and isinstance(node.callee, VariableNode):
        fn = funcs_ctx[node.callee.name]
        args = [eval_ast(arg, vars_ctx, funcs_ctx) for arg in node.arguments]
        return fn(*args)
    raise ValueError(f"Unsupported node: {node}")


def test_calculator_with_context():
    formula = "max(10, (base_dmg * 2 - armor) * sin(angle)) + (is_crit ? 50 : 0)"
    ast = parse_expr(formula, lang="cpp")

    variables = {"base_dmg": 25, "armor": 10, "angle": math.pi / 2, "is_crit": True}
    functions = {"max": max, "sin": math.sin}

    result = eval_ast(ast, variables, functions)
    assert result == pytest.approx(90.0)
