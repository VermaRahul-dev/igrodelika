from __future__ import annotations

from typing import List, Optional

from syntax.ast.nodes import (
    ASTNode,
    BaseExpression,
    ClassNode,
    EnumNode,
    ImportNode,
    ListNode,
    MethodNode,
    PropertyNode,
    StatementNode,
    StatementType,
    TupleNode,
    TypeNode,
    CallNode,
    VariableNode,
)
from syntax.codegen.base_codegen import BaseCodeGenerator

BRACE_OP_MAP = {
    "and": "&&",
    "or": "||",
    "not": "!",
    "<>": "!=",
    "//": "/",
    "div": "/",
    "mod": "%",
}

class BraceCodeGenerator(BaseCodeGenerator):
    """Shared code generator for curly-brace languages (C++, Java, Kotlin, Swift, JS)."""

    SEMI: str = ";"
    DEFAULT_TYPE: str = "auto"

    def map_binary_op(self, op: str) -> str:
        return BRACE_OP_MAP.get(op, op)

    def render_unary_op(self, node) -> str:
        op = "!" if node.op == "not" else node.op
        operand_str = self.render_expr(node.operand, parent_prec=14)
        if node.is_postfix:
            return f"{operand_str}{op}"
        if op in ("typeof", "await", "delete"):
            return f"{op} {operand_str}"
        return f"{op}{operand_str}"

    def emit_top_level(self, node: ASTNode) -> None:
        if isinstance(node, ImportNode):
            self._emit_import(node)
        elif isinstance(node, ClassNode):
            self._emit_class(node)
        elif isinstance(node, EnumNode):
            self._emit_enum(node)
        elif isinstance(node, MethodNode):
            self._emit_method(node, in_class=False)
        elif isinstance(node, StatementNode):
            self._emit_statement(node)

    def _emit_import(self, node: ImportNode) -> None:
        pass

    def _emit_enum(self, node: EnumNode) -> None:
        members = ", ".join(m.name for m in node.members)
        self.emit(f"enum {node.name} {{ {members} }}{self.SEMI}")
        self.emit()

    def _emit_class(self, node: ClassNode) -> None:
        bases = [self.render_type(b) for b in node.base_types if b.name not in ("Object", "Any")]
        inherit = f" : {', '.join(bases)}" if bases else ""
        self.emit(f"class {node.name}{inherit} {{")
        self.indent()
        for item in node.body:
            if isinstance(item, PropertyNode):
                self._emit_property(item)
            elif isinstance(item, MethodNode):
                self._emit_method(item, in_class=True)
        self.dedent()
        self.emit(f"}}{self.SEMI if self.LANG_NAME == 'cpp' else ''}")
        self.emit()

    def _emit_property(self, prop: PropertyNode) -> None:
        t_str = self.render_type(prop.type_hint) or self.DEFAULT_TYPE
        val_str = f" = {self.render_expr(prop.initial_value)}" if prop.initial_value else ""
        self.emit(f"{t_str} {prop.name}{val_str}{self.SEMI}")

    def _emit_method(self, node: MethodNode, in_class: bool) -> None:
        params = [self._render_param(p) for p in node.parameters if p.name not in ("self", "cls")]
        ret_str = self.render_type(node.return_type) or "void"
        self.emit(f"{ret_str} {node.name}({', '.join(params)}) {{")
        self._emit_block_body(node.body)
        self.emit("}")
        self.emit()

    def _render_param(self, p: VariableNode) -> str:
        t_str = self.render_type(p.type_hint) or self.DEFAULT_TYPE
        return f"{t_str} {p.name}"

    def _emit_block_body(self, body: List[ASTNode]) -> None:
        self.indent()
        for item in body:
            if isinstance(item, StatementNode):
                self._emit_statement(item)
        self.dedent()

    def _emit_statement(self, stmt: StatementNode) -> None:
        st = stmt.type

        if st == StatementType.PASS:
            return
        if st == StatementType.BREAK:
            lbl = f" {self.render_expr(stmt.target)}" if stmt.target else ""
            self.emit(f"break{lbl}{self.SEMI}")
            return
        if st == StatementType.CONTINUE:
            lbl = f" {self.render_expr(stmt.target)}" if stmt.target else ""
            self.emit(f"continue{lbl}{self.SEMI}")
            return
        if st == StatementType.RETURN:
            val_str = f" {self.render_expr(stmt.value)}" if stmt.value is not None else ""
            self.emit(f"return{val_str}{self.SEMI}")
            return
        if st == StatementType.EXPR:
            if stmt.value is not None:
                self.emit(f"{self.render_expr(stmt.value)}{self.SEMI}")
            return
        
        if st == StatementType.ASSIGN:
            if isinstance(stmt.value, CallNode):
                emitted = self.resolve_api_emit(stmt.value)
                if emitted is not None and emitted.is_statement:
                    term = emitted.terminator or self.SEMI
                    self.emit(f"{emitted.render(self.render_expr, target=stmt.target)}{term}")
                    return
            target_str = self._render_target(stmt.target)
            val_str = self.render_expr(stmt.value)
            self.emit(f"{target_str} {stmt.operator} {val_str}{self.SEMI}")
            return


        if st == StatementType.VAR_DECL:
            self._emit_var_decl(stmt)
            return
        if st == StatementType.IF:
            self._emit_if(stmt)
            return
        if st == StatementType.WHILE:
            cond_str = self.render_expr(stmt.condition) if stmt.condition else "true"
            self.emit(f"while ({cond_str}) {{")
            self._emit_block_body(stmt.body)
            self.emit("}")
            return
        if st == StatementType.FOREACH:
            self._emit_foreach(stmt)
            return
        if st == StatementType.FOR:
            self._emit_for(stmt)
            return
        if st == StatementType.LABEL:
            lbl = self.render_expr(stmt.target) if stmt.target else "label"
            self.emit(f"{lbl}:")
            return
        if st == StatementType.GOTO:
            lbl = self.render_expr(stmt.target) if stmt.target else "label"
            self.emit(f"goto {lbl}{self.SEMI}")
            return

    def _render_target(self, target: Optional[ASTNode]) -> str:
        if isinstance(target, (TupleNode, ListNode)):
            return ", ".join(self._render_target(el) for el in target.elements)
        if isinstance(target, BaseExpression):
            return self.render_expr(target)
        return str(target or "_")

    def _emit_var_decl(self, stmt: StatementNode) -> None:
        if stmt.inits:
            for sub in stmt.inits:
                if isinstance(sub, StatementNode):
                    self._emit_var_decl(sub)
            return
        if isinstance(stmt.target, VariableNode):
            t_str = self.render_type(stmt.target.type_hint) or self.DEFAULT_TYPE
            v_str = f" = {self.render_expr(stmt.value)}" if stmt.value is not None else ""
            self.emit(f"{t_str} {stmt.target.name}{v_str}{self.SEMI}")

    def _emit_if(self, stmt: StatementNode, is_else_if: bool = False) -> None:
        prefix = "} else if" if is_else_if else "if"
        cond_str = self.render_expr(stmt.condition) if stmt.condition else "true"
        self.emit(f"{prefix} ({cond_str}) {{")
        self._emit_block_body(stmt.body)

        if stmt.else_body:
            if len(stmt.else_body) == 1 and isinstance(stmt.else_body[0], StatementNode) and stmt.else_body[0].type == StatementType.IF:
                self._emit_if(stmt.else_body[0], is_else_if=True)
            else:
                self.emit("} else {")
                self._emit_block_body(stmt.else_body)
                self.emit("}")
        else:
            self.emit("}")

    def _emit_foreach(self, stmt: StatementNode) -> None:
        target_str = self._render_target(stmt.target)
        col_str = self.render_expr(stmt.collection)
        self.emit(f"for ({self.DEFAULT_TYPE} {target_str} : {col_str}) {{")
        self._emit_block_body(stmt.body)
        self.emit("}")

    def _emit_for(self, stmt: StatementNode) -> None:
        init_str = ""
        if isinstance(stmt.target, StatementNode) and isinstance(stmt.target.target, VariableNode):
            t_str = self.render_type(stmt.target.target.type_hint) or self.DEFAULT_TYPE
            v_str = self.render_expr(stmt.target.value)
            init_str = f"{t_str} {stmt.target.target.name} = {v_str}"
        elif isinstance(stmt.target, BaseExpression):
            init_str = self.render_expr(stmt.target)
        cond_str = self.render_expr(stmt.condition)
        upd_str = self.render_expr(stmt.update) if isinstance(stmt.update, BaseExpression) else ""
        self.emit(f"for ({init_str}; {cond_str}; {upd_str}) {{")
        self._emit_block_body(stmt.body)
        self.emit("}")
