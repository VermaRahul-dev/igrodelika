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
)
from syntax.ast.nodes import (
    CallNode,
    ModuleNode,
    StatementNode,
    StatementType,
    VariableNode,
    AccessNode
)
from syntax.ast.normalizer import AstNormalizer
from syntax.ast.passes import ApiMatchPass
from syntax.ast.pipeline import NormContext, Pipeline


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


# =====================================================================
# 1. validate_impl: overload count mismatch
# =====================================================================

def test_validate_impl_overload_count_mismatch():
    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="math",
            methods={
                "abs": [
                    MethodSpec("abs", (ParamSpec("x"),), overload_key="int"),
                    MethodSpec("abs", (ParamSpec("x"),), overload_key="float"),
                ]
            },
        )
    )
    # Only 1 impl for 2 overloads
    bad_impl = ApiImpl(
        domain="math",
        lang="python",
        methods={
            "abs": [
                MethodImpl(MatchSpec(("abs",), CallForm.FREE), EmitSpec("abs")),
            ]
        },
    )
    with pytest.raises(ValueError, match="Overload count mismatch"):
        reg.register_impl(bad_impl, validate=True)


# =====================================================================
# 2. validate_impl: unknown method
# =====================================================================

def test_validate_impl_unknown_method():
    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="demo",
            methods={"foo": [MethodSpec("foo", (ParamSpec("x"),))]},
        )
    )
    bad_impl = ApiImpl(
        domain="demo",
        lang="python",
        methods={
            "unknown": [MethodImpl(MatchSpec(("unknown",), CallForm.FREE), EmitSpec("unknown"))],
        },
    )
    with pytest.raises(ValueError, match="Unknown method 'demo.unknown'"):
        reg.register_impl(bad_impl, validate=True)


# =====================================================================
# 3. validate_impl: unknown arg_order param
# =====================================================================

def test_validate_impl_unknown_arg_order_param():
    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="demo",
            methods={"f": [MethodSpec("f", (ParamSpec("a"), ParamSpec("b")))]},
        )
    )
    bad_impl = ApiImpl(
        domain="demo",
        lang="python",
        methods={
            "f": [
                MethodImpl(
                    MatchSpec(("f",), CallForm.FREE, arg_order=((0, "wrong"),)),
                    EmitSpec("f"),
                )
            ]
        },
    )
    with pytest.raises(ValueError, match="Unknown arg_order param 'wrong'"):
        reg.register_impl(bad_impl, validate=True)


# =====================================================================
# 4. validate_impl: unregistered hook
# =====================================================================

def test_validate_impl_unregistered_hook():
    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="demo",
            methods={"f": [MethodSpec("f", (ParamSpec("a"),))]},
        )
    )
    bad_impl = ApiImpl(
        domain="demo",
        lang="python",
        methods={
            "f": [
                MethodImpl(
                    MatchSpec(("f",), CallForm.FREE, hook="does.not.exist"),
                    EmitSpec("f"),
                )
            ]
        },
    )
    with pytest.raises(ValueError, match="Unregistered API hook"):
        reg.register_impl(bad_impl, validate=True)


# =====================================================================
# 5. normalize_with_diagnostics returns (module, diagnostics)
# =====================================================================

def test_normalize_with_diagnostics_returns_tuple():
    reg = ApiRegistry(use_builtins=True)
    native = CallNode(
        callee=VariableNode(name="print"),
        arguments=[VariableNode(name="x")],
    )
    mod = ModuleNode(global_body=[_stmt_expr(native)])
    normalizer = AstNormalizer(api_registry=reg, source_lang="python")

    result, diags = normalizer.normalize_with_diagnostics(mod)
    assert isinstance(result, ModuleNode)
    assert "pass:api_match" in diags
    assert normalizer.last_diagnostics == []  # normalize_with_diagnostics doesn't set last_diagnostics


# =====================================================================
# 6. Pipeline.run standalone works and produces diagnostics
# =====================================================================

def test_pipeline_run_standalone_diagnostics():
    reg = ApiRegistry(use_builtins=True)
    native = CallNode(
        callee=VariableNode(name="print"),
        arguments=[VariableNode(name="x")],
    )
    mod = ModuleNode(global_body=[_stmt_expr(native)])

    ctx = NormContext(source_lang="python", profile="default")
    pipeline = Pipeline([ApiMatchPass(reg)])
    out = pipeline.run(mod, ctx)
    assert isinstance(out, ModuleNode)
    assert "pass:api_match" in ctx.diagnostics
    # Callee must be canonical
    canon = out.global_body[0].value
    assert isinstance(canon, CallNode)
    assert canon.callee.object.name == "io"
    assert canon.callee.property == "print"


# =====================================================================
# 7. Kotlin / Swift terminator consistency (sanity check)
# =====================================================================

@pytest.mark.parametrize(
    "lang,expected_suffix",
    [
        ("python", "len(xs)"),
        ("javascript", "xs.length;"),
        ("kotlin", "xs.size"),
        ("swift", "xs.count"),
        ("java", "xs.size();"),
        ("cpp", "xs.size();"),
    ],
)
def test_lst_length_terminator_per_lang(lang, expected_suffix):
    """Guard the exact terminator per language — catches SEMI misconfiguration."""
    from syntax.ast.normalizer import AstNormalizer as _AN
    from syntax.codegen import generate_code as _gen

    native = CallNode(
        callee=AccessNode(object=VariableNode(name="xs"), property="size"),
        arguments=[],
    )
    # Build a canonical CallNode directly to avoid source-lang ambiguity
    canon = CallNode(
        callee=AccessNode(object=VariableNode(name="lst"), property="length"),
        arguments=[VariableNode(name="xs")],
    )
    mod = ModuleNode(global_body=[_stmt_expr(canon)])
    out = _gen(mod, lang, normalize=False).strip()
    assert out == expected_suffix