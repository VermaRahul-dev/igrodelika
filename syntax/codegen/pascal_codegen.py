from __future__ import annotations

from typing import List, Optional

from syntax.ast.nodes import (
    ASTNode,
    BaseExpression,
    BinaryOpNode,
    ImportNode,
    MethodNode,
    StatementNode,
    StatementType,
    CallNode,
    TypeNode,
    VariableNode,ModuleNode, StatementNode, StatementType
)
from syntax.codegen.base_codegen import BaseCodeGenerator

PASCAL_TYPE_MAP = {
    "Int": "integer",
    "Float": "real",
    "Bool": "boolean",
    "String": "string",
    "Char": "char",
    "List": "array",
}

PASCAL_OP_MAP = {
    "&&": "and",
    "||": "or",
    "!": "not",
    "==": "=",
    "!=": "<>",
    "//": "div",
    "%": "mod",
}

class PascalCodeGenerator(BaseCodeGenerator):
    """Generates Turbo Pascal / Free Pascal source code from canonical UAST."""

    LANG_NAME = "pascal"
    BOOL_LITERALS = ("true", "false")
    NULL_LITERAL = "nil"

    def map_binary_op(self, op: str) -> str:
        return PASCAL_OP_MAP.get(op, op)

    def render_type(self, t: Optional[TypeNode]) -> str:
        if t is None:
            return "Variant"
        return PASCAL_TYPE_MAP.get(t.name, t.name)


    def generate(self, module: ModuleNode) -> str:
        self._lines.clear()
        self._indent_level = 0
        self._required_imports.clear()

        var_decls: List[StatementNode] = []
        imports: List[ImportNode] = []
        decls: List[ASTNode] = []
        top_stmts: List[StatementNode] = []

        for node in module.global_body:
            if isinstance(node, ImportNode):
                imports.append(node)
            elif isinstance(node, StatementNode):
                if node.type == StatementType.VAR_DECL:
                    var_decls.append(node)
                else:
                    top_stmts.append(node)
            else:
                decls.append(node)

        for imp in imports:
            self.emit_top_level(imp)

        if var_decls:
            self.emit("var")
            self.indent()
            for v in var_decls:
                self._emit_var_line(v)
            self.dedent()
            self.emit()

        for d in decls:
            self.emit_top_level(d)

        if top_stmts:
            # If there are top-level executable statements alongside `var` declarations,
            # wrap them in a main `begin ... end.` block when `var` is present.
            if var_decls:
                self.emit("begin")
                self.indent()
                for s in top_stmts:
                    self._emit_statement(s)
                self.dedent()
                self.emit("end.")
                self.emit()
            else:
                for s in top_stmts:
                    self._emit_statement(s)

        header = self.render_auto_imports()
        body = "\n".join(self._lines)
        if header and body:
            return f"{header}\n\n{body}\n"
        return f"{header or body}\n" if (header or body) else ""


    def emit_top_level(self, node: ASTNode) -> None:
        if isinstance(node, ImportNode):
            items = ", ".join(node.items) if node.items else node.module
            self.emit(f"uses {items};")
            self.emit()
        elif isinstance(node, MethodNode):
            self._emit_method(node)
        elif isinstance(node, StatementNode):
            self._emit_statement(node)

    def _emit_method(self, node: MethodNode) -> None:
        is_main_block = (
            node.name == "main"
            and not node.parameters
            and (node.return_type is None or node.return_type.name == "Void")
        )

        if not is_main_block:
            params = []
            for p in node.parameters:
                if p.name in ("self", "cls"):
                    continue
                t_str = self.render_type(p.type_hint)
                params.append(f"{p.name}: {t_str}")

            is_func = node.return_type is not None and node.return_type.name != "Void"
            params_str = f"({'; '.join(params)})" if params else ""
            if is_func:
                self.emit(f"function {node.name}{params_str}: {self.render_type(node.return_type)};")
            else:
                self.emit(f"procedure {node.name}{params_str};")

        local_vars: List[StatementNode] = []
        exec_stmts: List[StatementNode] = []
        for item in node.body:
            if isinstance(item, StatementNode):
                if item.type == StatementType.VAR_DECL:
                    local_vars.append(item)
                else:
                    exec_stmts.append(item)

        if local_vars:
            self.emit("var")
            self.indent()
            for v_decl in local_vars:
                self._emit_var_line(v_decl)
            self.dedent()

        self.emit("begin")
        self.indent()
        for stmt in exec_stmts:
            self._emit_statement(stmt)
        self.dedent()
        self.emit("end." if is_main_block else "end;")
        self.emit()


    def _emit_var_line(self, stmt: StatementNode) -> None:
        if stmt.inits:
            for sub in stmt.inits:
                if isinstance(sub, StatementNode):
                    self._emit_var_line(sub)
            return
        if isinstance(stmt.target, VariableNode):
            t_str = self.render_type(stmt.target.type_hint)
            v_str = f" = {self.render_expr(stmt.value)}" if stmt.value is not None else ""
            self.emit(f"{stmt.target.name}: {t_str}{v_str};")

    def _emit_statement(self, stmt: StatementNode) -> None:
        st = stmt.type

        if st == StatementType.PASS:
            return
        if st == StatementType.BREAK:
            self.emit("Break;")
            return
        if st == StatementType.CONTINUE:
            self.emit("Continue;")
            return
        if st == StatementType.RETURN:
            if stmt.value is not None:
                self.emit(f"Exit({self.render_expr(stmt.value)});")
            else:
                self.emit("Exit;")
            return
        if st == StatementType.EXPR:
            if stmt.value is not None:
                self.emit(f"{self.render_expr(stmt.value)};")
            return
        
        if st == StatementType.ASSIGN:
            if isinstance(stmt.value, CallNode):
                emitted = self.resolve_api_emit(stmt.value)
                if emitted is not None and emitted.is_statement:
                    term = emitted.terminator or ";"
                    self.emit(f"{emitted.render(self.render_expr, target=stmt.target)}{term}")
                    return
            target = self.render_expr(stmt.target) if isinstance(stmt.target, BaseExpression) else str(stmt.target)
            val = self.render_expr(stmt.value)
            if stmt.operator in ("+=", "-=", "*=", "/="):
                op = stmt.operator[0]
                self.emit(f"{target} := {target} {op} {val};")
            else:
                self.emit(f"{target} := {val};")
            return
        
        if st == StatementType.VAR_DECL:
            if stmt.inits:
                for sub in stmt.inits:
                    if isinstance(sub, StatementNode):
                        self._emit_statement(sub)
                return
            if isinstance(stmt.target, VariableNode) and stmt.value is not None:
                self.emit(f"{stmt.target.name} := {self.render_expr(stmt.value)};")
            return
        if st == StatementType.IF:
            self._emit_if(stmt)
            return

        if st == StatementType.WHILE:
            cond = self.render_expr(stmt.condition) if stmt.condition else "True"
            self.emit(f"while {cond} do")
            self._emit_compound(stmt.body)
            return
        if st == StatementType.FOR:
            self._emit_for(stmt)
            return

        if st == StatementType.SWITCH:
            self._emit_switch(stmt)
            return
        
        if st == StatementType.LABEL:
            self.emit(f"{self.render_expr(stmt.target)}:")
            return
        if st == StatementType.GOTO:
            self.emit(f"goto {self.render_expr(stmt.target)};")
            return

    def _emit_compound(self, body: List[ASTNode], trailing_semi: bool = True) -> None:
        self.emit("begin")
        self.indent()
        for item in body:
            if isinstance(item, StatementNode):
                self._emit_statement(item)
        self.dedent()
        self.emit("end;" if trailing_semi else "end")

    def _emit_if(self, stmt: StatementNode) -> None:
        cond = self.render_expr(stmt.condition) if stmt.condition else "True"
        self.emit(f"if {cond} then")
        has_else = bool(stmt.else_body)
        self._emit_compound(stmt.body, trailing_semi=not has_else)
        if has_else:
            self.emit("else")
            self._emit_compound(stmt.else_body, trailing_semi=True)

    def _emit_for(self, stmt: StatementNode) -> None:
        var_name = "i"
        start_str = "0"
        if isinstance(stmt.target, StatementNode) and isinstance(stmt.target.target, VariableNode):
            var_name = stmt.target.target.name
            start_str = self.render_expr(stmt.target.value)
        is_downto = isinstance(stmt.condition, BinaryOpNode) and stmt.condition.op == ">="
        kw = "downto" if is_downto else "to"
        end_str = self.render_expr(stmt.condition.right) if isinstance(stmt.condition, BinaryOpNode) else "10"
        self.emit(f"for {var_name} := {start_str} {kw} {end_str} do")
        self._emit_compound(stmt.body)

    def _emit_switch(self, stmt: StatementNode) -> None:
        cond = self.render_expr(stmt.condition) if stmt.condition else "0"
        self.emit(f"case {cond} of")
        self.indent()
        for branch in stmt.body:
            if isinstance(branch, StatementNode) and branch.type == StatementType.CASE:
                lbl = self.render_expr(branch.condition) if branch.condition is not None else "0"
                self.emit(f"{lbl}:")
                self._emit_compound(branch.body, trailing_semi=True)
        self.dedent()
        if stmt.else_body:
            self.emit("else")
            self._emit_compound(stmt.else_body, trailing_semi=True)
        self.emit("end;")
