from __future__ import annotations

from typing import Callable, Dict

from syntax.ast.api_schema import EmitResult, register_api_hook
from syntax.ast.nodes import LiteralNode


@register_api_hook("basic.input_emit")
def _emit_basic_input(emit: EmitResult, render_expr, target=None, ctx=None) -> str:
    target_str = render_expr(target) if target is not None else ""
    if emit.args:
        first_arg = emit.args[0]
        if not (isinstance(first_arg, LiteralNode) and first_arg.value == ""):
            prompt_str = render_expr(first_arg)
            if prompt_str:
                return f"INPUT {prompt_str}; {target_str}".strip()
    return f"INPUT {target_str}".strip()


@register_api_hook("basic.print_emit")
def _emit_basic_print(emit: EmitResult, render_expr, target=None, ctx=None) -> str:
    if not emit.args:
        return "PRINT"
    parts = [render_expr(a) for a in emit.args]
    return f"PRINT {'; '.join(parts)}"


@register_api_hook("cpp.cin_emit")
def _emit_cpp_cin(emit: EmitResult, render_expr, target=None, ctx=None) -> str:
    if target is None:
        return "std::cin"
    target_str = render_expr(target)
    return f"std::cin >> {target_str}".strip()


BUILTIN_HOOKS: Dict[str, Callable] = {
    "basic.input_emit": _emit_basic_input,
    "basic.print_emit": _emit_basic_print,
    "cpp.cin_emit": _emit_cpp_cin,
}
