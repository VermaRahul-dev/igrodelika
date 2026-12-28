from __future__ import annotations

from syntax.ast.nodes import (
    BaseExpression,
    ImportNode,
    ListNode,
    MethodNode,
    PropertyNode,
    StatementNode,
    TupleNode,
    VariableNode,ClassNode
)
from syntax.codegen.brace_codegen import BraceCodeGenerator

class JsCodeGenerator(BraceCodeGenerator):
    """Generates modern ES6+ JavaScript source code from canonical UAST."""

    LANG_NAME = "javascript"
    DEFAULT_TYPE = "let"

    def _emit_import(self, node: ImportNode) -> None:
        if node.items:
            items = ", ".join(node.items)
            self.emit(f'import {{ {items} }} from "{node.module}";')
        elif node.alias:
            self.emit(f'import * as {node.alias} from "{node.module}";')
        else:
            self.emit(f'import "{node.module}";')

    def _emit_property(self, prop: PropertyNode) -> None:
        static_kw = "static " if prop.is_static else ""
        val_str = f" = {self.render_expr(prop.initial_value)}" if prop.initial_value else ""
        self.emit(f"{static_kw}{prop.name}{val_str};")

    def _emit_method(self, node: MethodNode, in_class: bool) -> None:
        params = [self._render_param(p) for p in node.parameters if p.name not in ("self", "cls")]
        if node.is_constructor and in_class:
            self.emit(f"constructor({', '.join(params)}) {{")
        elif in_class:
            static_kw = "static " if node.is_static else ""
            self.emit(f"{static_kw}{node.name}({', '.join(params)}) {{")
        else:
            self.emit(f"function {node.name}({', '.join(params)}) {{")
        self._emit_block_body(node.body)
        self.emit("}")
        self.emit()

    def _render_param(self, p: VariableNode) -> str:
        prefix = "..." if p.is_vararg else ""
        d_str = f" = {self.render_expr(p.initial_value)}" if p.initial_value else ""
        return f"{prefix}{p.name}{d_str}"

    def _emit_var_decl(self, stmt: StatementNode) -> None:
        if stmt.inits:
            for sub in stmt.inits:
                if isinstance(sub, StatementNode):
                    self._emit_var_decl(sub)
            return
        if isinstance(stmt.target, (TupleNode, ListNode)):
            names = ", ".join(self._render_target(el) for el in stmt.target.elements)
            v_str = self.render_expr(stmt.value)
            self.emit(f"const [{names}] = {v_str};")
            return
        if isinstance(stmt.target, VariableNode):
            kw = "let" if stmt.target.is_mutable else "const"
            v_str = f" = {self.render_expr(stmt.value)}" if stmt.value is not None else ""
            self.emit(f"{kw} {stmt.target.name}{v_str};")

    def _emit_foreach(self, stmt: StatementNode) -> None:
        target_str = self._render_target(stmt.target)
        col_str = self.render_expr(stmt.collection)
        self.emit(f"for (const {target_str} of {col_str}) {{")
        self._emit_block_body(stmt.body)
        self.emit("}")

    def _emit_for(self, stmt: StatementNode) -> None:
        init_str = ""
        if isinstance(stmt.target, StatementNode) and isinstance(stmt.target.target, VariableNode):
            v_str = self.render_expr(stmt.target.value)
            init_str = f"let {stmt.target.target.name} = {v_str}"
        elif isinstance(stmt.target, BaseExpression):
            init_str = self.render_expr(stmt.target)
        cond_str = self.render_expr(stmt.condition)
        upd_str = self.render_expr(stmt.update) if isinstance(stmt.update, BaseExpression) else ""
        self.emit(f"for ({init_str}; {cond_str}; {upd_str}) {{")
        self._emit_block_body(stmt.body)
        self.emit("}")

    def _emit_class(self, node: ClassNode) -> None:
        bases = f" extends {', '.join(self.render_type(b) for b in node.base_types)}" if node.base_types else ""
        self.emit(f"class {node.name}{bases} {{")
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

