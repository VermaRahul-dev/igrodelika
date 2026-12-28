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
    ParamSpec,
    register_api_hook,
)
from syntax.ast.nodes import (
    AccessNode,
    BinaryOpNode,
    CallNode,
    LiteralNode,
    ModuleNode,
    StatementNode,
    StatementType,
    TypeNode,
    UnaryOpNode,
    VariableNode,
)
from syntax.ast.normalizer import AstNormalizer
from syntax.codegen import generate_code


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


# =====================================================================
# 1. is_null_safe on CallNode (not AccessNode)
# =====================================================================

def test_null_safe_on_call_node_preserved():
    """Kotlin `xs?.size()` — null-safe flag on the callee AccessNode inside CallNode."""
    kt_expr = CallNode(
        callee=AccessNode(object=VariableNode(name="xs"), property="size", is_null_safe=True),
        arguments=[],
    )
    mod = ModuleNode(global_body=[_stmt_expr(kt_expr)])
    norm = AstNormalizer(source_lang="kotlin").normalize(mod)

    canon_call = norm.global_body[0].value
    assert isinstance(canon_call, CallNode)
    assert canon_call.callee.object.name == "lst"
    assert canon_call.callee.property == "length"
    assert canon_call.callee.is_null_safe is True

    # Swift supports `?.` -> `xs?.count`
    assert generate_code(norm, "swift", normalize=False).strip() == "xs?.count"

    # Java does not support `?.` -> ValueError
    with pytest.raises(ValueError, match="null-safe"):
        generate_code(norm, "java", normalize=False)


# =====================================================================
# 2. arg_order with permutation
# =====================================================================

def test_arg_order_permutation_roundtrip():
    """Native `(sub, s)` -> canonical `str.find(s, sub)`; emit back with permutation."""
    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="str",
            methods={
                "find": [
                    MethodSpec(
                        "find",
                        (
                            ParamSpec("s", TypeNode(name="String")),
                            ParamSpec("sub", TypeNode(name="String")),
                        ),
                        TypeNode(name="Int"),
                    )
                ]
            },
        )
    )
    reg.register_impl(
        ApiImpl(
            domain="str",
            lang="python",
            methods={
                "find": [
                    MethodImpl(
                        MatchSpec(
                            ("rev_find",),
                            CallForm.FREE,
                            arg_order=((0, "sub"), (1, "s")),
                        ),
                        EmitSpec(
                            "find",
                            CallForm.METHOD,
                            receiver_param="s",
                            arg_order=((0, "sub"),),
                        ),
                    )
                ]
            },
        )
    )

    # Native: rev_find("abc", text)  ->  canonical: str.find(text, "abc")
    native = CallNode(
        callee=VariableNode(name="rev_find"),
        arguments=[
            LiteralNode(value="abc", raw_type="string"),
            VariableNode(name="text"),
        ],
    )
    mod = ModuleNode(global_body=[_stmt_expr(native)])
    norm = AstNormalizer(api_registry=reg, source_lang="python").normalize(mod)

    canon_call = norm.global_body[0].value
    assert isinstance(canon_call, CallNode)
    assert canon_call.callee.object.name == "str"
    assert canon_call.callee.property == "find"
    # Canonical order is (s, sub) -> (text, "abc")
    assert isinstance(canon_call.arguments[0], VariableNode)
    assert canon_call.arguments[0].name == "text"
    assert isinstance(canon_call.arguments[1], LiteralNode)
    assert canon_call.arguments[1].value == "abc"

    # Emit back to Python: `text.find("abc")`
    py = generate_code(norm, "python", api_registry=reg, normalize=False).strip()
    assert py == 'text.find("abc")'


# =====================================================================
# 3. arg_order with incomplete coverage keeps trailing args
# =====================================================================

def test_arg_order_incomplete_keeps_trailing_args():
    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="demo",
            methods={
                "f": [
                    MethodSpec(
                        "f",
                        (ParamSpec("a"), ParamSpec("b"), ParamSpec("c")),
                    )
                ]
            },
        )
    )
    reg.register_impl(
        ApiImpl(
            domain="demo",
            lang="python",
            methods={
                "f": [
                    MethodImpl(
                        # Only maps position 1 -> "b"; "a" and "c" are unmapped
                        MatchSpec(("f",), CallForm.FREE, arg_order=((1, "b"),)),
                        EmitSpec("f", CallForm.FREE),
                    )
                ]
            },
        )
    )

    native = CallNode(
        callee=VariableNode(name="f"),
        arguments=[
            VariableNode(name="A"),
            VariableNode(name="B"),
            VariableNode(name="C"),
        ],
    )
    mod = ModuleNode(global_body=[_stmt_expr(native)])
    norm = AstNormalizer(api_registry=reg, source_lang="python").normalize(mod)

    canon_call = norm.global_body[0].value
    assert isinstance(canon_call, CallNode)
    # "b" must be at canonical index 1; trailing args preserved (not silently dropped)
    assert len(canon_call.arguments) == 3
    names = [a.name for a in canon_call.arguments if isinstance(a, VariableNode)]
    assert "B" in names
    assert "A" in names and "C" in names


# =====================================================================
# 4. variadic io.print with multiple args
# =====================================================================

def test_variadic_io_print_multiple_args():
    native = CallNode(
        callee=VariableNode(name="print"),
        arguments=[
            VariableNode(name="a"),
            VariableNode(name="b"),
            VariableNode(name="c"),
        ],
    )
    mod = ModuleNode(global_body=[_stmt_expr(native)])
    norm = AstNormalizer(source_lang="python").normalize(mod)

    canon_call = norm.global_body[0].value
    assert isinstance(canon_call, CallNode)
    assert canon_call.callee.object.name == "io"
    assert canon_call.callee.property == "print"
    assert len(canon_call.arguments) == 3

    py = generate_code(norm, "python", normalize=False).strip()
    assert py == "print(a, b, c)"


# =====================================================================
# 5. io.print in C++ in EXPR position -> statement form with `;`
# =====================================================================

def test_io_print_cpp_in_expr_position():
    # Canonical `io.print(msg)` placed directly as EXPR statement
    canon_call = CallNode(
        callee=AccessNode(object=VariableNode(name="io"), property="print"),
        arguments=[VariableNode(name="msg")],
    )
    mod = ModuleNode(global_body=[_stmt_expr(canon_call)])

    cpp = generate_code(mod, "cpp", normalize=False)
    assert "#include <iostream>" in cpp
    assert "std::cout << msg << std::endl;" in cpp


# =====================================================================
# 6. io.input in C++ with target=None (EXPR position)
# =====================================================================

def test_io_input_cpp_without_target():
    canon_call = CallNode(
        callee=AccessNode(object=VariableNode(name="io"), property="input"),
        arguments=[],
    )
    mod = ModuleNode(global_body=[_stmt_expr(canon_call)])

    cpp = generate_code(mod, "cpp", normalize=False)
    # Must not produce dangling `std::cin >> `
    assert "std::cin >>" not in cpp or "std::cin;" in cpp
    # Reasonable fallback: bare `std::cin` statement
    assert "std::cin" in cpp


# =====================================================================
# 7. strip_sentinels with multiple sentinels and mid-chain
# =====================================================================

def test_strip_sentinels_multiple_and_mid_chain():
    std_cout = AccessNode(object=VariableNode(name="std"), property="cout", sep="::")
    std_endl = AccessNode(object=VariableNode(name="std"), property="endl", sep="::")

    # std::cout << a << std::endl << b << std::endl
    chain = BinaryOpNode(
        left=BinaryOpNode(
            left=BinaryOpNode(
                left=BinaryOpNode(left=std_cout, op="<<", right=VariableNode(name="a")),
                op="<<",
                right=std_endl,
            ),
            op="<<",
            right=VariableNode(name="b"),
        ),
        op="<<",
        right=std_endl,
    )

    mod = ModuleNode(global_body=[_stmt_expr(chain)])
    norm = AstNormalizer(source_lang="cpp").normalize(mod)

    canon = norm.global_body[0].value
    assert isinstance(canon, CallNode)
    assert canon.callee.object.name == "io"
    assert canon.callee.property == "print"
    names = [a.name for a in canon.arguments if isinstance(a, VariableNode)]
    assert names == ["a", "b"]


# =====================================================================
# 8. register_impl(replace=False) merges methods
# =====================================================================

def test_register_impl_no_replace_merges():
    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="demo",
            methods={
                "foo": [MethodSpec("foo", (ParamSpec("x"),))],
                "bar": [MethodSpec("bar", (ParamSpec("x"),))],
            },
        )
    )
    reg.register_impl(
        ApiImpl(
            domain="demo",
            lang="python",
            methods={
                "foo": [MethodImpl(MatchSpec(("foo_native",), CallForm.FREE), EmitSpec("foo_native"))],
            },
        ),
        replace=False,
    )
    reg.register_impl(
        ApiImpl(
            domain="demo",
            lang="python",
            methods={
                "bar": [MethodImpl(MatchSpec(("bar_native",), CallForm.FREE), EmitSpec("bar_native"))],
            },
        ),
        replace=False,
    )

    impl = reg.impls[("demo", "python", "default")]
    assert "foo" in impl.methods
    assert "bar" in impl.methods
    assert len(impl.methods["foo"]) == 1
    assert len(impl.methods["bar"]) == 1


# =====================================================================
# 9. lang=None uses fallback index
# =====================================================================

def test_lang_none_uses_fallback_index():
    # `print` is registered for python:default; with lang=None the fallback lookup must find it
    native = CallNode(
        callee=VariableNode(name="print"),
        arguments=[VariableNode(name="x")],
    )
    mod = ModuleNode(global_body=[_stmt_expr(native)])
    norm = AstNormalizer(source_lang=None).normalize(mod)

    canon = norm.global_body[0].value
    assert isinstance(canon, CallNode)
    assert canon.callee.object.name == "io"
    assert canon.callee.property == "print"


# =====================================================================
# 10. normalize_api=False skips ApiMatchPass
# =====================================================================

def test_normalize_api_false_skips_match():
    native = CallNode(
        callee=VariableNode(name="print"),
        arguments=[VariableNode(name="x")],
    )
    mod = ModuleNode(global_body=[_stmt_expr(native)])
    norm = AstNormalizer(source_lang="python", normalize_api=False).normalize(mod)

    canon = norm.global_body[0].value
    assert isinstance(canon, CallNode)
    # Not rewritten to io.print
    assert isinstance(canon.callee, VariableNode)
    assert canon.callee.name == "print"


# =====================================================================
# 11. AccessNode.sep isolated render
# =====================================================================

def test_access_node_sep_render_isolated():
    from syntax.codegen import generate_code as _gen  # noqa: F401
    from syntax.codegen.brace_codegen import BraceCodeGenerator

    class _Dummy(BraceCodeGenerator):
        LANG_NAME = "cpp"

        def emit_top_level(self, node):
            pass

    gen = _Dummy()
    assert gen.render_expr(AccessNode(object=VariableNode(name="std"), property="cout", sep="::")) == "std::cout"
    assert gen.render_expr(AccessNode(object=VariableNode(name="a"), property="b", sep=".")) == "a.b"

# =====================================================================
# 12. Overload selection with UnaryOpNode(-5.0)
# =====================================================================

def test_overload_selection_with_unary_literal():
    # `std::abs(-5.0)` — UnaryOpNode wrapping a float literal
    call = CallNode(
        callee=AccessNode(object=VariableNode(name="std"), property="abs", sep="::"),
        arguments=[UnaryOpNode(op="-", operand=LiteralNode(value=5.0, raw_type="float"))],
    )
    mod = ModuleNode(global_body=[_stmt_expr(call)])
    norm = AstNormalizer(source_lang="cpp").normalize(mod)

    cpp = generate_code(norm, "cpp", normalize=False)
    # Either std::abs or std::fabs is acceptable (both compile for double);
    # the important part is that it's not a crash and the overload is resolved.
    assert "std::abs(-5.0)" in cpp or "std::fabs(-5.0)" in cpp


# =====================================================================
# 13. MatchSpec.hook contract (must return MatchResult)
# =====================================================================

def test_match_spec_hook_returns_match_result():
    from syntax.ast.api_schema import MatchResult, NodeKind

    @register_api_hook("test.chain_hook")
    def _hook(node, match_spec):
        if isinstance(node, BinaryOpNode) and node.op == "<<":
            return MatchResult(
                domain="io",
                method="print",
                args=[node.right],
                kwargs={},
                lift_kind=NodeKind.EXPRESSION,
            )
        return None

    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="io",
            methods={
                "print": [MethodSpec("print", (ParamSpec("value", variadic=True),))],
            },
        )
    )
    reg.register_impl(
        ApiImpl(
            domain="io",
            lang="demo",
            methods={
                "print": [
                    MethodImpl(
                        MatchSpec(
                            ("weird_stream",),
                            CallForm.OPERATOR,
                            hook="test.chain_hook",
                        ),
                        EmitSpec("weird_stream", CallForm.TEMPLATE, template="stream({0})"),
                    )
                ]
            },
        )
    )

    node = BinaryOpNode(
        left=VariableNode(name="weird_stream"),
        op="<<",
        right=VariableNode(name="x"),
    )
    # match_call must invoke the hook and return a MatchResult
    result = reg.match_call(node, lang="demo")
    assert result is not None
    assert result.domain == "io"
    assert result.method == "print"
    assert result.args[0].name == "x"


# =====================================================================
# 14. EmitResult.render with named params + {args} + {target}
# =====================================================================

def test_emit_result_render_named_params_and_args():
    from syntax.ast.api_schema import EmitResult

    emitted = EmitResult(
        callee="foo",
        args=[VariableNode(name="a"), VariableNode(name="b")],
        kwargs={},
        form=CallForm.FREE,
        param_names=("first", "second"),
        template="foo(first={first}, second={second}, all={args}, tgt={target})",
    )
    rendered = emitted.render(
        lambda e: e.name if isinstance(e, VariableNode) else str(e),
        target=VariableNode(name="t"),
    )
    assert rendered == "foo(first=a, second=b, all=a, b, tgt=t)"


# =====================================================================
# 15. _emit_basic_input with empty prompt
# =====================================================================

def test_basic_input_empty_prompt():
    native = _stmt_expr(
        CallNode(
            callee=VariableNode(name="INPUT"),
            arguments=[
                LiteralNode(value="", raw_type="string"),
                VariableNode(name="x"),
            ],
        )
    )
    norm = AstNormalizer(source_lang="basic").normalize(ModuleNode(global_body=[native]))
    lifted = norm.global_body[0]
    assert lifted.type == StatementType.ASSIGN
    assert lifted.target.name == "x"
    # Empty prompt should not produce `INPUT ""; x`
    bas = generate_code(norm, "basic", normalize=False).strip()
    assert bas == "INPUT x"


# =====================================================================
# 16. BinaryOpNode(<<) in ASSIGN position (semantically invalid, but fixed behavior)
# =====================================================================

def test_cpp_cout_in_assign_position():
    std_cout = AccessNode(object=VariableNode(name="std"), property="cout", sep="::")
    chain = BinaryOpNode(left=std_cout, op="<<", right=VariableNode(name="y"))
    assign = StatementNode(
        type=StatementType.ASSIGN,
        target=VariableNode(name="x"),
        value=chain,
    )
    mod = ModuleNode(global_body=[assign])
    norm = AstNormalizer(source_lang="cpp").normalize(mod)

    stmt = norm.global_body[0]
    assert stmt.type == StatementType.ASSIGN
    assert isinstance(stmt.value, CallNode)
    assert stmt.value.callee.object.name == "io"

    cpp = generate_code(norm, "cpp", normalize=False)
    # Statement form is emitted; `x` may be lost (documented limitation)
    assert "std::cout << y << std::endl;" in cpp