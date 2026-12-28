from __future__ import annotations

from typing import List, Optional, Set

from syntax.ast.nodes import (
    ASTNode,
    BaseExpression,
    BinaryOpNode,
    MethodNode,
    StatementNode,
    StatementType,
    TypeNode,
    VariableNode,
    CallNode
)
from syntax.codegen.base_codegen import BaseCodeGenerator

BASIC_TYPE_MAP = {
    "Int": "LONG",
    "Float": "DOUBLE",
    "Bool": "INTEGER",
    "String": "STRING",
}

BASIC_OP_MAP = {
    "&&": "AND",
    "and": "AND",
    "||": "OR",
    "or": "OR",
    "!": "NOT",
    "not": "NOT",
    "==": "=",
    "!=": "<>",
    "//": "\\",
    "%": "MOD",
    "**": "^",
}


class BasicCodeGenerator(BaseCodeGenerator):
    """Generates structured QBasic / FreeBASIC source code from canonical UAST."""

    LANG_NAME = "basic"
    BOOL_LITERALS = ("1", "0")
    NULL_LITERAL = "0"

    def map_binary_op(self, op: str) -> str:
        return BASIC_OP_MAP.get(op, op)

    def render_type(self, t: Optional[TypeNode]) -> str:
        if t is None:
            return ""
        return BASIC_TYPE_MAP.get(t.name, t.name)

    def emit_top_level(self, node: ASTNode) -> None:
        if isinstance(node, MethodNode):
            self._emit_method(node)
        elif isinstance(node, StatementNode):
            self._emit_statement(node, hoisted_vars=set())

    def _collect_hoisted_decls(self, stmts: List[ASTNode], seen: Set[str]) -> List[VariableNode]:
        """Recursively collects all mutable local variable declarations to hoist DIM to function top."""
        decls: List[VariableNode] = []
        for item in stmts:
            if not isinstance(item, StatementNode):
                continue
            if item.type == StatementType.VAR_DECL:
                if item.inits:
                    decls.extend(self._collect_hoisted_decls(item.inits, seen))
                elif isinstance(item.target, VariableNode) and item.target.is_mutable:
                    if item.target.name not in seen:
                        seen.add(item.target.name)
                        decls.append(item.target)
            elif item.type in (StatementType.IF, StatementType.WHILE, StatementType.FOR, StatementType.FOREACH):
                if item.type == StatementType.FOR and isinstance(item.target, StatementNode):
                    decls.extend(self._collect_hoisted_decls([item.target], seen))
                decls.extend(self._collect_hoisted_decls(item.body, seen))
                decls.extend(self._collect_hoisted_decls(item.else_body, seen))
        return decls

    def _emit_method(self, node: MethodNode) -> None:
        params: List[str] = []
        param_names: Set[str] = set()
        for p in node.parameters:
            if p.name in ("self", "cls"):
                continue
            param_names.add(p.name)
            t_str = f" AS {self.render_type(p.type_hint)}" if p.type_hint else ""
            params.append(f"{p.name}{t_str}")

        is_func = node.return_type is not None and node.return_type.name != "Void"
        kind = "FUNCTION" if is_func else "SUB"
        ret_str = f" AS {self.render_type(node.return_type)}" if is_func else ""
        self.emit(f"{kind} {node.name}({', '.join(params)}){ret_str}")

        self.indent()
        # Hoist all mutable DIM declarations to the top of the procedure/function
        hoisted_vars: Set[str] = set(param_names)
        hoisted_decls = self._collect_hoisted_decls(node.body, hoisted_vars)
        for v in hoisted_decls:
            t_str = f" AS {self.render_type(v.type_hint)}" if v.type_hint else ""
            self.emit(f"DIM {v.name}{t_str}")

        exec_stmts = [s for s in node.body if isinstance(s, StatementNode)]
        for idx, stmt in enumerate(exec_stmts):
            is_last = idx == len(exec_stmts) - 1
            self._emit_statement(
                stmt,
                current_func=node.name if is_func else None,
                hoisted_vars=hoisted_vars,
                is_tail=is_last,
            )
        self.dedent()
        self.emit(f"END {kind}")
        self.emit()

    def _emit_statement(
        self,
        stmt: StatementNode,
        current_func: Optional[str] = None,
        hoisted_vars: Optional[Set[str]] = None,
        is_tail: bool = False,
    ) -> None:
        st = stmt.type
        hoisted = hoisted_vars if hoisted_vars is not None else set()

        if st == StatementType.PASS:
            return
        if st == StatementType.BREAK:
            self.emit("EXIT FOR")
            return
        if st == StatementType.RETURN:
            if stmt.value is not None and current_func:
                self.emit(f"{current_func} = {self.render_expr(stmt.value)}")
                if not is_tail:
                    self.emit("EXIT FUNCTION")
            elif stmt.value is not None:
                self.emit(f"RETURN {self.render_expr(stmt.value)}")
            elif not is_tail:
                self.emit("EXIT SUB" if current_func is None else "EXIT FUNCTION")
            return
        if st == StatementType.EXPR:
            if stmt.value is not None:
                self.emit(self.render_expr(stmt.value))
            return
        
        if st == StatementType.ASSIGN:
            if isinstance(stmt.value, CallNode):
                emitted = self.resolve_api_emit(stmt.value)
                if emitted is not None and emitted.is_statement:
                    self.emit(f"{emitted.render(self.render_expr, target=stmt.target)}{emitted.terminator}")
                    return
            target = self.render_expr(stmt.target) if isinstance(stmt.target, BaseExpression) else str(stmt.target)
            val = self.render_expr(stmt.value)

            if stmt.operator in ("+=", "-=", "*=", "/="):
                op = stmt.operator[0]
                self.emit(f"{target} = {target} {op} {val}")
            else:
                self.emit(f"{target} = {val}")
            return
        
        if st == StatementType.VAR_DECL:
            if stmt.inits:
                for sub in stmt.inits:
                    if isinstance(sub, StatementNode):
                        self._emit_statement(sub, current_func=current_func, hoisted_vars=hoisted)
                return
            if isinstance(stmt.target, VariableNode):
                if not stmt.target.is_mutable:
                    t_str = f" AS {self.render_type(stmt.target.type_hint)}" if stmt.target.type_hint else ""
                    v_str = f" = {self.render_expr(stmt.value)}" if stmt.value is not None else ""
                    self.emit(f"CONST {stmt.target.name}{t_str}{v_str}")
                elif stmt.target.name in hoisted:
                    if stmt.value is not None:
                        self.emit(f"{stmt.target.name} = {self.render_expr(stmt.value)}")
                else:
                    t_str = f" AS {self.render_type(stmt.target.type_hint)}" if stmt.target.type_hint else ""
                    v_str = f" = {self.render_expr(stmt.value)}" if stmt.value is not None else ""
                    self.emit(f"DIM {stmt.target.name}{t_str}{v_str}")
            return
        if st == StatementType.IF:
            self._emit_if(stmt, current_func=current_func, hoisted_vars=hoisted)
            return
        if st == StatementType.WHILE:
            cond = self.render_expr(stmt.condition) if stmt.condition else "1"
            self.emit(f"WHILE {cond}")
            self._emit_body(stmt.body, current_func=current_func, hoisted_vars=hoisted)
            self.emit("WEND")
            return
        if st == StatementType.FOR:
            self._emit_for(stmt, current_func=current_func, hoisted_vars=hoisted)
            return
        if st == StatementType.LABEL:
            self.emit(f"{self.render_expr(stmt.target)}")
            return
        if st == StatementType.GOTO:
            self.emit(f"GOTO {self.render_expr(stmt.target)}")
            return

    def _emit_body(
        self,
        body: List[ASTNode],
        current_func: Optional[str] = None,
        hoisted_vars: Optional[Set[str]] = None,
    ) -> None:
        self.indent()
        for item in body:
            if isinstance(item, StatementNode):
                self._emit_statement(item, current_func=current_func, hoisted_vars=hoisted_vars)
        self.dedent()

    def _emit_if(
        self,
        stmt: StatementNode,
        is_elseif: bool = False,
        current_func: Optional[str] = None,
        hoisted_vars: Optional[Set[str]] = None,
    ) -> None:
        kw = "ELSEIF" if is_elseif else "IF"
        cond = self.render_expr(stmt.condition) if stmt.condition else "1"
        self.emit(f"{kw} {cond} THEN")
        self._emit_body(stmt.body, current_func=current_func, hoisted_vars=hoisted_vars)
        if stmt.else_body:
            if len(stmt.else_body) == 1 and isinstance(stmt.else_body[0], StatementNode) and stmt.else_body[0].type == StatementType.IF:
                self._emit_if(stmt.else_body[0], is_elseif=True, current_func=current_func, hoisted_vars=hoisted_vars)
                return
            self.emit("ELSE")
            self._emit_body(stmt.else_body, current_func=current_func, hoisted_vars=hoisted_vars)
        self.emit("END IF")

    def _emit_for(
        self,
        stmt: StatementNode,
        current_func: Optional[str] = None,
        hoisted_vars: Optional[Set[str]] = None,
    ) -> None:
        var_name = "i"
        start_str = "0"
        if isinstance(stmt.target, StatementNode) and isinstance(stmt.target.target, VariableNode):
            var_name = stmt.target.target.name
            start_str = self.render_expr(stmt.target.value)
        end_str = self.render_expr(stmt.condition.right) if isinstance(stmt.condition, BinaryOpNode) else "10"
        self.emit(f"FOR {var_name} = {start_str} TO {end_str}")
        self._emit_body(stmt.body, current_func=current_func, hoisted_vars=hoisted_vars)
        self.emit(f"NEXT {var_name}")
