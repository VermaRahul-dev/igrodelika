from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Set

from syntax.ast.api_registry import ApiRegistry, callee_to_dotted_name
from syntax.ast.api_schema import EmitResult
from syntax.ast.nodes import (
    AccessNode,
    ASTNode,
    BaseExpression,
    BinaryOpNode,
    CallNode,
    DictNode,
    ListNode,
    LiteralNode,
    ModuleNode,
    NewNode,
    SubscriptNode,
    TupleNode,
    TypeNode,
    UnaryOpNode,
    VariableNode,
)

CODEGEN_PRECEDENCE: Dict[str, int] = {
    "=": 1,
    "+=": 1,
    "-=": 1,
    "*=": 1,
    "/=": 1,
    "//=": 1,
    "%=": 1,
    "**=": 1,
    "or": 2,
    "||": 2,
    "and": 3,
    "&&": 3,
    "|": 4,
    "^": 5,
    "&": 6,
    "==": 7,
    "!=": 7,
    "<>": 7,
    "<": 8,
    ">": 8,
    "<=": 8,
    ">=": 8,
    "in": 8,
    "is": 8,
    "<<": 9,
    ">>": 9,
    "+": 10,
    "-": 10,
    "*": 11,
    "/": 11,
    "//": 11,
    "div": 11,
    "%": 11,
    "mod": 11,
    "**": 13,
}

class BaseCodeGenerator(ABC):
    """Abstract base class for translating canonical UAST into target language source code."""

    LANG_NAME: str = ""
    INDENT_STR: str = "    "
    BOOL_LITERALS: tuple[str, str] = ("true", "false")
    NULL_LITERAL: str = "null"

    def __init__(
        self,
        api_registry: Optional[ApiRegistry] = None,
        profile: Optional[str] = None,
    ):
        self.api = api_registry or ApiRegistry()
        self.profile = profile
        self._lines: List[str] = []
        self._indent_level: int = 0
        self._required_imports: Set[str] = set()

    def generate(self, module: ModuleNode) -> str:
        """Generates complete source code for a canonical ModuleNode."""
        self._lines.clear()
        self._indent_level = 0
        self._required_imports.clear()

        for node in module.global_body:
            self.emit_top_level(node)

        header = self.render_auto_imports()
        body = "\n".join(self._lines)
        if header and body:
            return f"{header}\n\n{body}\n"
        return f"{header or body}\n" if (header or body) else ""

    def emit(self, text: str = "") -> None:
        if not text:
            self._lines.append("")
        else:
            prefix = self.INDENT_STR * self._indent_level
            self._lines.append(f"{prefix}{text}")

    def indent(self) -> None:
        self._indent_level += 1

    def dedent(self) -> None:
        self._indent_level = max(0, self._indent_level - 1)

    def render_auto_imports(self) -> str:
        """Returns auto-injected import lines required by resolved API calls (e.g. `import math`)."""
        return "\n".join(sorted(self._required_imports))

    def resolve_api_emit(self, node: CallNode) -> Optional[EmitResult]:
        """Resolves canonical `domain.method` CallNode into an EmitResult (with auto-imports)."""
        dotted = callee_to_dotted_name(node.callee)
        if not dotted or "." not in dotted:
            return None
        parts = dotted.split(".", 1)
        if len(parts) != 2:
            return None
        domain, method = parts
        is_null_safe = (
            getattr(node.callee, "is_null_safe", False)
            if isinstance(node.callee, AccessNode)
            else False
        )
        emitted = self.api.emit_call(
            domain=domain,
            method=method,
            args=list(node.arguments),
            kwargs=dict(node.keyword_args),
            target_lang=self.LANG_NAME,
            profile=self.profile,
            is_null_safe=is_null_safe,
        )
        if emitted is not None:
            for imp in emitted.imports:
                self._required_imports.add(imp)
        return emitted


    @abstractmethod
    def emit_top_level(self, node: ASTNode) -> None:
        """Emits a top-level module node (function, class, import, or global statement)."""

    # =====================================================================
    # SHARED EXPRESSION & TYPE RENDERING
    # =====================================================================

    def render_expr(self, expr: Optional[BaseExpression], parent_prec: int = 0) -> str:
        if expr is None:
            return ""

        if isinstance(expr, LiteralNode):
            return self.render_literal(expr)

        if isinstance(expr, VariableNode):
            return self.render_variable(expr)

        if isinstance(expr, UnaryOpNode):
            return self.render_unary_op(expr)

        if isinstance(expr, BinaryOpNode):
            return self.render_binary_op(expr, parent_prec)

        if isinstance(expr, CallNode):
            return self.render_call(expr)

        if isinstance(expr, AccessNode):
            obj_str = self.render_expr(expr.object, parent_prec=15)
            return f"{obj_str}{expr.sep}{expr.property}"


        if isinstance(expr, SubscriptNode):
            obj_str = self.render_expr(expr.object, parent_prec=15)
            idx_str = self.render_expr(expr.index)
            return f"{obj_str}[{idx_str}]"

        if isinstance(expr, ListNode):
            return self.render_list(expr)

        if isinstance(expr, TupleNode):
            return self.render_tuple(expr)

        if isinstance(expr, DictNode):
            return self.render_dict(expr)

        if isinstance(expr, NewNode):
            return self.render_new(expr)

        return str(expr)

    def render_literal(self, node: LiteralNode) -> str:
        if node.raw_type == "bool":
            return self.BOOL_LITERALS[0] if node.value else self.BOOL_LITERALS[1]
        if node.raw_type == "null" or node.value is None:
            return self.NULL_LITERAL
        if node.raw_type in ("string", "char"):
            val = str(node.value)
            if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
                inner = val[1:-1]
            else:
                inner = val
            escaped = inner.replace("\\", "\\\\").replace('"', '\\"')
            return f'"{escaped}"'
        return str(node.value)

    def render_variable(self, node: VariableNode) -> str:
        return node.name

    def render_unary_op(self, node: UnaryOpNode) -> str:
        operand_str = self.render_expr(node.operand, parent_prec=14)
        if node.is_postfix:
            return f"{operand_str}{node.op}"
        if node.op in ("not", "typeof", "await", "delete"):
            return f"{node.op} {operand_str}"
        return f"{node.op}{operand_str}"

    def render_binary_op(self, node: BinaryOpNode, parent_prec: int = 0) -> str:
        op = self.map_binary_op(node.op)
        prec = CODEGEN_PRECEDENCE.get(op, 9)
        left_str = self.render_expr(node.left, parent_prec=prec)
        right_str = self.render_expr(node.right, parent_prec=prec + 1)
        res = f"{left_str} {op} {right_str}"
        return f"({res})" if prec < parent_prec else res

    def map_binary_op(self, op: str) -> str:
        """Hook to map canonical operators to target language operators (e.g. `and` -> `&&`)."""
        return op

    def render_call(self, node: CallNode) -> str:
        emitted = self.resolve_api_emit(node)
        if emitted is not None:
            return emitted.render(self.render_expr)

        callee_str = self.render_expr(node.callee, parent_prec=15)
        args_parts = [self.render_expr(a) for a in node.arguments]
        for k, v in node.keyword_args.items():
            args_parts.append(self.render_kwarg(k, v))
        return f"{callee_str}({', '.join(args_parts)})"

    def render_kwarg(self, key: str, value: BaseExpression) -> str:
        return f"{key}={self.render_expr(value)}"

    def render_list(self, node: ListNode) -> str:
        elems = ", ".join(self.render_expr(e) for e in node.elements)
        return f"[{elems}]"

    def render_tuple(self, node: TupleNode) -> str:
        elems = ", ".join(self.render_expr(e) for e in node.elements)
        if len(node.elements) == 1:
            return f"({elems},)"
        return f"({elems})"

    def render_dict(self, node: DictNode) -> str:
        pairs = [
            f"{self.render_expr(k)}: {self.render_expr(v)}"
            for k, v in zip(node.keys, node.values)
        ]
        return f"{{{', '.join(pairs)}}}"

    def render_new(self, node: NewNode) -> str:
        type_str = self.render_type(node.type_ref)
        args = ", ".join(self.render_expr(a) for a in node.arguments)
        return f"{type_str}({args})"

    def render_type(self, t: Optional[TypeNode]) -> str:
        if t is None:
            return ""
        if t.arguments:
            args = ", ".join(self.render_type(a) for a in t.arguments)
            return f"{t.name}<{args}>"
        return t.name
