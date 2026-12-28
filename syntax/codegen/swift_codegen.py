from __future__ import annotations

from typing import Optional

from syntax.ast.nodes import (
    ImportNode,
    ListNode,
    MethodNode,
    PropertyNode,
    StatementNode,
    TupleNode,
    TypeNode,
    VariableNode,
    ClassNode
)
from syntax.codegen.brace_codegen import BraceCodeGenerator

SWIFT_TYPE_MAP = {
    "Int": "Int",
    "Float": "Double",
    "Bool": "Bool",
    "String": "String",
    "Char": "Character",
    "Void": "Void",
    "List": "Array",
    "Dict": "Dictionary",
    "Set": "Set",
}

class SwiftCodeGenerator(BraceCodeGenerator):
    """Generates idiomatic Swift source code from canonical UAST."""

    LANG_NAME = "swift"
    SEMI = ""
    NULL_LITERAL = "nil"
    DEFAULT_TYPE = "Any"

    def render_type(self, t: Optional[TypeNode]) -> str:
        if t is None:
            return ""
        base = SWIFT_TYPE_MAP.get(t.name, t.name)
        if base == "Array" and len(t.arguments) == 1:
            return f"[{self.render_type(t.arguments[0])}]"
        if base == "Dictionary" and len(t.arguments) == 2:
            return f"[{self.render_type(t.arguments[0])}: {self.render_type(t.arguments[1])}]"
        if t.arguments:
            args = ", ".join(self.render_type(a) for a in t.arguments)
            return f"{base}<{args}>"
        return base

    def render_list(self, node: ListNode) -> str:
        elems = ", ".join(self.render_expr(e) for e in node.elements)
        return f"[{elems}]"

    def _emit_import(self, node: ImportNode) -> None:
        self.emit(f"import {node.module}")

    def _emit_property(self, prop: PropertyNode) -> None:
        kw = "var" if prop.is_mutable else "let"
        t_str = f": {self.render_type(prop.type_hint)}" if prop.type_hint else ""
        v_str = f" = {self.render_expr(prop.initial_value)}" if prop.initial_value else ""
        self.emit(f"{kw} {prop.name}{t_str}{v_str}")

    def _emit_method(self, node: MethodNode, in_class: bool) -> None:
        params = [self._render_param(p) for p in node.parameters if p.name not in ("self", "cls")]
        ret_type = self.render_type(node.return_type)
        ret_str = f" -> {ret_type}" if ret_type and ret_type != "Void" else ""
        if node.is_constructor:
            self.emit(f"init({', '.join(params)}) {{")
        else:
            static_kw = "static " if (node.is_static and in_class) else ""
            self.emit(f"{static_kw}func {node.name}({', '.join(params)}){ret_str} {{")
        self._emit_block_body(node.body)
        self.emit("}")
        self.emit()

    def _render_param(self, p: VariableNode) -> str:
        t_str = f": {self.render_type(p.type_hint) or 'Any'}"
        d_str = f" = {self.render_expr(p.initial_value)}" if p.initial_value else ""
        return f"{p.name}{t_str}{d_str}"

    def _emit_var_decl(self, stmt: StatementNode) -> None:
        if stmt.inits:
            for sub in stmt.inits:
                if isinstance(sub, StatementNode):
                    self._emit_var_decl(sub)
            return
        if isinstance(stmt.target, TupleNode):
            names = ", ".join(self._render_target(el) for el in stmt.target.elements)
            v_str = self.render_expr(stmt.value)
            self.emit(f"let ({names}) = {v_str}")
            return
        if isinstance(stmt.target, VariableNode):
            kw = "var" if (stmt.target.is_mutable and stmt.value is not None) else "let"
            t_str = f": {self.render_type(stmt.target.type_hint)}" if stmt.target.type_hint else ""
            v_str = f" = {self.render_expr(stmt.value)}" if stmt.value is not None else ""
            self.emit(f"{kw} {stmt.target.name}{t_str}{v_str}")

    def _emit_foreach(self, stmt: StatementNode) -> None:
        target_str = self._render_target(stmt.target)
        col_str = self.render_expr(stmt.collection)
        self.emit(f"for {target_str} in {col_str} {{")
        self._emit_block_body(stmt.body)
        self.emit("}")

    def _emit_class(self, node: ClassNode) -> None:
        if node.is_interface:
            kw = "protocol"
        elif node.is_value_type:
            kw = "struct"
        else:
            kw = "class"
        bases = f": {', '.join(self.render_type(b) for b in node.base_types)}" if node.base_types else ""
        self.emit(f"{kw} {node.name}{bases} {{")
        self.indent()
        for item in node.body:
            if isinstance(item, PropertyNode):
                self._emit_property(item)
            elif isinstance(item, MethodNode):
                self._emit_method(item, in_class=True)
            elif isinstance(item, ClassNode):
                self._emit_class(item)
        self.dedent()
        self.emit("}")
        self.emit()
