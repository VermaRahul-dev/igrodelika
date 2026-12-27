from __future__ import annotations

from typing import Optional

from syntax.ast.nodes import ImportNode, ListNode, MethodNode, TypeNode, VariableNode
from syntax.codegen.brace_codegen import BraceCodeGenerator

JAVA_TYPE_MAP = {
    "Int": "int",
    "Float": "double",
    "Bool": "boolean",
    "String": "String",
    "Char": "char",
    "Void": "void",
    "List": "List",
    "Dict": "Map",
    "Set": "Set",
}

JAVA_BOXED_MAP = {
    "int": "Integer",
    "double": "Double",
    "boolean": "Boolean",
    "char": "Character",
}

class JavaCodeGenerator(BraceCodeGenerator):
    """Generates Java 17+ source code from canonical UAST."""

    LANG_NAME = "java"
    DEFAULT_TYPE = "var"

    def render_type(self, t: Optional[TypeNode], boxed: bool = False) -> str:
        if t is None:
            return "var"
        base = JAVA_TYPE_MAP.get(t.name, t.name)
        if boxed:
            base = JAVA_BOXED_MAP.get(base, base)
        if base == "List":
            self._required_imports.add("import java.util.List;")
        elif base == "Map":
            self._required_imports.add("import java.util.Map;")
        elif base == "Set":
            self._required_imports.add("import java.util.Set;")

        if t.arguments:
            args = ", ".join(self.render_type(a, boxed=True) for a in t.arguments)
            return f"{base}<{args}>"
        return base

    def render_list(self, node: ListNode) -> str:
        self._required_imports.add("import java.util.List;")
        elems = ", ".join(self.render_expr(e) for e in node.elements)
        return f"List.of({elems})"

    def _emit_import(self, node: ImportNode) -> None:
        if node.items:
            for item in node.items:
                self.emit(f"import {node.module}.{item};")
        else:
            self.emit(f"import {node.module};")

    def _emit_method(self, node: MethodNode, in_class: bool) -> None:
        params = [self._render_param(p) for p in node.parameters if p.name not in ("self", "cls")]
        ret_str = self.render_type(node.return_type) if node.return_type else "void"
        static_kw = "static " if (node.is_static or not in_class) else ""
        self.emit(f"public {static_kw}{ret_str} {node.name}({', '.join(params)}) {{")
        self._emit_block_body(node.body)
        self.emit("}")
        self.emit()
