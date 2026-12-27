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
    VariableNode,
)
from syntax.codegen.base_codegen import BaseCodeGenerator

PYTHON_TYPE_MAP = {
    "Int": "int",
    "Float": "float",
    "Bool": "bool",
    "String": "str",
    "Char": "str",
    "Void": "None",
    "List": "list",
    "Dict": "dict",
    "Set": "set",
}

PYTHON_OP_MAP = {
    "&&": "and",
    "||": "or",
    "!": "not",
    "<>": "!=",
    "div": "//",
    "mod": "%",
}

class PythonCodeGenerator(BaseCodeGenerator):
    """Generates clean, idiomatic Python 3 source code from canonical UAST."""

    LANG_NAME = "python"
    BOOL_LITERALS = ("True", "False")
    NULL_LITERAL = "None"

    def _register_import_for_call(self, target_call: str) -> None:
        if target_call.startswith("math."):
            self._required_imports.add("import math")
        elif target_call.startswith("np."):
            self._required_imports.add("import numpy as np")
        elif target_call.startswith("time."):
            self._required_imports.add("import time")
        elif target_call.startswith("sys."):
            self._required_imports.add("import sys")
        elif target_call.startswith("engine."):
            self._required_imports.add("from igrodelika.api import engine")

    def map_binary_op(self, op: str) -> str:
        return PYTHON_OP_MAP.get(op, op)

    def render_type(self, t: Optional[TypeNode]) -> str:
        if t is None:
            return ""
        base = PYTHON_TYPE_MAP.get(t.name, t.name)
        if base in ("Any", "Optional", "Union", "Callable"):
            self._required_imports.add(f"from typing import {base}")
        if t.arguments:
            args = ", ".join(self.render_type(a) for a in t.arguments)
            return f"{base}[{args}]"
        return base


    def render_list(self, node: ListNode) -> str:
        elems = ", ".join(self.render_expr(e) for e in node.elements)
        if self.profile == "numpy":
            self._required_imports.add("import numpy as np")
            return f"np.array([{elems}])"
        return f"[{elems}]"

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
        if node.items:
            items_str = ", ".join(node.items)
            self.emit(f"from {node.module} import {items_str}")
        elif node.alias:
            self.emit(f"import {node.module} as {node.alias}")
        else:
            self.emit(f"import {node.module}")

    def _emit_enum(self, node: EnumNode) -> None:
        self._required_imports.add("from enum import Enum")
        self.emit(f"class {node.name}(Enum):")
        self.indent()
        if not node.members:
            self.emit("pass")
        else:
            for idx, m in enumerate(node.members):
                val = self.render_expr(m.initial_value) if m.initial_value else str(idx)
                self.emit(f"{m.name} = {val}")
        self.dedent()
        self.emit()

    def _emit_class(self, node: ClassNode) -> None:
        bases = [self.render_type(b) for b in node.base_types if b.name not in ("Object", "Any")]
        bases_str = f"({', '.join(bases)})" if bases else ""
        self.emit(f"class {node.name}{bases_str}:")
        self.indent()

        if not node.body:
            self.emit("pass")
        else:
            for item in node.body:
                if isinstance(item, PropertyNode):
                    t_str = f": {self.render_type(item.type_hint)}" if item.type_hint else ""
                    v_str = f" = {self.render_expr(item.initial_value)}" if item.initial_value else ""
                    if t_str or v_str:
                        self.emit(f"{item.name}{t_str}{v_str}")
                elif isinstance(item, MethodNode):
                    self._emit_method(item, in_class=True)
        self.dedent()
        self.emit()

    def _emit_method(self, node: MethodNode, in_class: bool) -> None:
        if node.is_static and in_class:
            self.emit("@staticmethod")
        elif node.is_class_level and in_class:
            self.emit("@classmethod")

        params_parts: List[str] = []
        if in_class and not node.is_static and (not node.parameters or node.parameters[0].name not in ("self", "cls")):
            params_parts.append("cls" if node.is_class_level else "self")

        for p in node.parameters:
            prefix = "**" if p.is_kwarg else ("*" if p.is_vararg else "")
            t_str = f": {self.render_type(p.type_hint)}" if p.type_hint and p.name not in ("self", "cls") else ""
            d_str = f" = {self.render_expr(p.initial_value)}" if p.initial_value else ""
            params_parts.append(f"{prefix}{p.name}{t_str}{d_str}")

        fn_name = "__init__" if node.is_constructor else node.name
        ret_str = f" -> {self.render_type(node.return_type)}" if node.return_type and not node.is_constructor else ""
        self.emit(f"def {fn_name}({', '.join(params_parts)}){ret_str}:")

        self.indent()
        if not node.body:
            self.emit("pass")
        else:
            for stmt in node.body:
                if isinstance(stmt, StatementNode):
                    self._emit_statement(stmt)
                elif isinstance(stmt, MethodNode):
                    self._emit_method(stmt, in_class=False)
        self.dedent()
        self.emit()

    # =====================================================================
    # STATEMENTS & CONTROL FLOW
    # =====================================================================

    def _emit_statement(self, stmt: StatementNode) -> None:
        st = stmt.type

        if st == StatementType.PASS:
            self.emit("pass")
            return
        if st == StatementType.BREAK:
            self.emit("break")
            return
        if st == StatementType.CONTINUE:
            self.emit("continue")
            return
        if st == StatementType.RETURN:
            val_str = f" {self.render_expr(stmt.value)}" if stmt.value is not None else ""
            self.emit(f"return{val_str}")
            return
        if st == StatementType.EXPR:
            if stmt.value is not None:
                self.emit(self.render_expr(stmt.value))
            return
        if st == StatementType.ASSIGN:
            target_str = self._render_assign_target(stmt.target)
            val_str = self.render_expr(stmt.value)
            op = "=" if stmt.operator == ":=" else stmt.operator
            self.emit(f"{target_str} {op} {val_str}")
            return
        if st == StatementType.VAR_DECL:
            if stmt.inits:
                for sub in stmt.inits:
                    if isinstance(sub, StatementNode):
                        self._emit_statement(sub)
                return
            if isinstance(stmt.target, VariableNode):
                t_str = f": {self.render_type(stmt.target.type_hint)}" if stmt.target.type_hint else ""
                v_str = self.render_expr(stmt.value) if stmt.value is not None else "None"
                self.emit(f"{stmt.target.name}{t_str} = {v_str}")
            elif stmt.target is not None:
                target_str = self._render_assign_target(stmt.target)
                v_str = self.render_expr(stmt.value) if stmt.value is not None else "None"
                self.emit(f"{target_str} = {v_str}")
            return
        if st == StatementType.IF:
            self._emit_if(stmt)
            return
        if st == StatementType.WHILE:
            cond_str = self.render_expr(stmt.condition) if stmt.condition else "True"
            self.emit(f"while {cond_str}:")
            self._emit_block_body(stmt.body)
            return
        if st == StatementType.FOREACH:
            target_str = self._render_assign_target(stmt.target)
            col_str = self.render_expr(stmt.collection)
            self.emit(f"for {target_str} in {col_str}:")
            self._emit_block_body(stmt.body)
            return
        if st == StatementType.FOR:
            self._emit_c_style_for(stmt)
            return
        if st == StatementType.LABEL:
            lbl = self.render_expr(stmt.target) if stmt.target else "label"
            self.emit(f"# LABEL: {lbl}")
            return
        if st == StatementType.GOTO:
            lbl = self.render_expr(stmt.target) if stmt.target else "label"
            self.emit(f"# TODO(goto): jump to {lbl}")
            return

    def _render_assign_target(self, target: Optional[ASTNode]) -> str:
        if isinstance(target, TupleNode):
            return ", ".join(self._render_assign_target(el) for el in target.elements)
        if isinstance(target, ListNode):
            return f"[{', '.join(self._render_assign_target(el) for el in target.elements)}]"
        if isinstance(target, BaseExpression):
            return self.render_expr(target)
        return str(target or "_")

    def _emit_block_body(self, body: List[ASTNode]) -> None:
        self.indent()
        if not body:
            self.emit("pass")
        else:
            for item in body:
                if isinstance(item, StatementNode):
                    self._emit_statement(item)
        self.dedent()

    def _emit_if(self, stmt: StatementNode, is_elif: bool = False) -> None:
        kw = "elif" if is_elif else "if"
        cond_str = self.render_expr(stmt.condition) if stmt.condition else "True"
        self.emit(f"{kw} {cond_str}:")
        self._emit_block_body(stmt.body)

        if stmt.else_body:
            if len(stmt.else_body) == 1 and isinstance(stmt.else_body[0], StatementNode) and stmt.else_body[0].type == StatementType.IF:
                self._emit_if(stmt.else_body[0], is_elif=True)
            else:
                self.emit("else:")
                self._emit_block_body(stmt.else_body)

    def _emit_c_style_for(self, stmt: StatementNode) -> None:
        """Lowers C-style `for (init; cond; update)` into a Python `while` loop."""
        if isinstance(stmt.target, StatementNode):
            self._emit_statement(stmt.target)
        cond_str = self.render_expr(stmt.condition) if stmt.condition else "True"
        self.emit(f"while {cond_str}:")
        self.indent()
        if not stmt.body and stmt.update is None:
            self.emit("pass")
        else:
            for item in stmt.body:
                if isinstance(item, StatementNode):
                    self._emit_statement(item)
            if stmt.update is not None:
                if isinstance(stmt.update, StatementNode):
                    self._emit_statement(stmt.update)
                elif isinstance(stmt.update, BaseExpression):
                    self.emit(self.render_expr(stmt.update))
        self.dedent()
