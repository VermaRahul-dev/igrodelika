from __future__ import annotations

from typing import Optional

from syntax.ast.nodes import ImportNode, ListNode, TypeNode
from syntax.codegen.brace_codegen import BraceCodeGenerator

CPP_TYPE_MAP = {
    "Int": "int",
    "Float": "double",
    "Bool": "bool",
    "String": "std::string",
    "Char": "char",
    "Void": "void",
    "List": "std::vector",
    "Dict": "std::unordered_map",
    "Set": "std::unordered_set",
}

class CppCodeGenerator(BraceCodeGenerator):
    """Generates C++17 source code from canonical UAST."""

    LANG_NAME = "cpp"
    DEFAULT_TYPE = "auto"

    def _register_import_for_call(self, target_call: str) -> None:
        if target_call == "std::cout" or target_call == "std::cin":
            self._required_imports.add("#include <iostream>")
        elif target_call.startswith("std::sqrt") or target_call.startswith("std::sin") or target_call.startswith("std::cos") or target_call.startswith("std::abs"):
            self._required_imports.add("#include <cmath>")

    def render_type(self, t: Optional[TypeNode]) -> str:
        if t is None:
            return "auto"
        base = CPP_TYPE_MAP.get(t.name, t.name)
        if base == "std::string":
            self._required_imports.add("#include <string>")
        elif base == "std::vector":
            self._required_imports.add("#include <vector>")
        elif base == "std::unordered_map":
            self._required_imports.add("#include <unordered_map>")

        if t.arguments:
            args = ", ".join(self.render_type(a) for a in t.arguments)
            return f"{base}<{args}>"
        return base

    def render_list(self, node: ListNode) -> str:
        elems = ", ".join(self.render_expr(e) for e in node.elements)
        return f"{{{elems}}}"

    def _emit_import(self, node: ImportNode) -> None:
        if node.is_local:
            self.emit(f'#include "{node.module}"')
        else:
            self.emit(f"#include <{node.module}>")
