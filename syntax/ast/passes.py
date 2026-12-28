from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from syntax.ast.api_registry import callee_to_dotted_name
from syntax.ast.api_schema import MatchResult, NodeKind
from syntax.ast.nodes import (
    AccessNode,
    ASTNode,
    CallNode,
    ListNode,
    StatementNode,
    StatementType,
    TypeNode,
    VariableNode,
    BinaryOpNode
)
from syntax.ast.pipeline import AstRewriter, NormContext

if TYPE_CHECKING:
    from syntax.ast.api_registry import ApiRegistry

CANONICAL_TYPE_MAP: dict[str, str] = {
    "int": "Int", "integer": "Int", "long": "Int", "longint": "Int",
    "int64": "Int", "short": "Int", "byte": "Int", "number": "Int", "bigint": "Int",
    "float": "Float", "double": "Float", "single": "Float",
    "real": "Float", "extended": "Float",
    "bool": "Bool", "boolean": "Bool",
    "str": "String", "string": "String", "std::string": "String",
    "char": "Char",
    "void": "Void", "none": "Void", "unit": "Void",
    "list": "List", "array": "List", "arraylist": "List",
    "std::vector": "List", "vector": "List",
    "dict": "Dict", "map": "Dict", "hashmap": "Dict", "dictionary": "Dict",
    "std::map": "Dict", "std::unordered_map": "Dict",
    "set": "Set", "hashset": "Set", "std::set": "Set",
}


LIST_FACTORY_CALLS = frozenset({
    "listOf", "mutableListOf", "arrayOf", "List.of", "Arrays.asList",
})

class TypeNormalizePass(AstRewriter):
    """Pass 1: Normalizes language-specific TypeNode names into canonical types (Int, Float, List, ...)."""
    name = "type_normalize"

    def leave_node(self, node: ASTNode, ctx: NormContext) -> ASTNode:
        if isinstance(node, TypeNode):
            canon = CANONICAL_TYPE_MAP.get(node.name.lower(), node.name)
            is_prim = canon in ("Int", "Float", "Bool", "String", "Char", "Void")
            if canon != node.name or is_prim != node.is_primitive:
                return replace(node, name=canon, is_primitive=is_prim)
        return node

class LiteralNormalizePass(AstRewriter):
    """Pass 2: Converts collection factory calls (listOf, Arrays.asList) into ListNode."""
    name = "literal_normalize"

    def leave_node(self, node: ASTNode, ctx: NormContext) -> ASTNode:
        if isinstance(node, CallNode):
            dotted = callee_to_dotted_name(node.callee)
            if dotted in LIST_FACTORY_CALLS:
                return ListNode(
                    elements=list(node.arguments),
                    line_number=node.line_number,
                    col_offset=node.col_offset,
                    pos=node.pos,
                    pos_after=node.pos_after,
                )
        return node

class ControlFlowNormalizePass(AstRewriter):
    """Pass 3: Normalizes Pascal `Result := x` and Pascal/BASIC `FuncName := x` into `return x`."""
    name = "control_flow_normalize"

    def leave_node(self, node: ASTNode, ctx: NormContext) -> ASTNode:
        if (
            isinstance(node, StatementNode)
            and node.type == StatementType.ASSIGN
            and isinstance(node.target, VariableNode)
            and ctx.current_func is not None
            and node.target.name.lower() in ("result", ctx.current_func.lower())
        ):
            return replace(node, type=StatementType.RETURN, target=None)
        return node

class ApiMatchPass(AstRewriter):
    """Pass 4: Lifts statement-level API calls (`INPUT x`, `std::cin >> x`) and normalizes expressions into canonical `domain.method(...)`."""
    name = "api_match"

    def __init__(self, registry: ApiRegistry):
        self.registry = registry

    @staticmethod
    def _build_canonical_call(node: ASTNode, matched: MatchResult) -> CallNode:
        canon_callee = AccessNode(
            object=VariableNode(name=matched.domain),
            property=matched.method,
            is_null_safe=matched.is_null_safe,
        )
        return CallNode(
            callee=canon_callee,
            arguments=matched.args,
            keyword_args=matched.kwargs,
            line_number=node.line_number,
            col_offset=node.col_offset,
            pos=node.pos,
            pos_after=node.pos_after,
        )

    def enter_node(self, node: ASTNode, ctx: NormContext) -> ASTNode:
        # 1. Lift statement-level API calls (`INPUT "Name"; x`, `Readln(x)`, `std::cin >> x`)
        if (
            isinstance(node, StatementNode)
            and node.type == StatementType.EXPR
            and node.value is not None
        ):
            matched = self.registry.match_call(node.value, lang=ctx.source_lang, profile=ctx.profile)
            if matched is not None and matched.lift_kind == NodeKind.STATEMENT and matched.assign_target is not None:
                canon_call = self._build_canonical_call(node.value, matched)
                return replace(node, type=StatementType.ASSIGN, target=matched.assign_target, value=canon_call)

        # 2. Match expression-level CallNode & operator chains top-down before visiting children
        if isinstance(node, (CallNode, BinaryOpNode)):
            # Skip already-canonical `domain.method(...)` calls so `leave_node` does not re-match `.length`
            if (
                isinstance(node, CallNode)
                and isinstance(node.callee, AccessNode)
                and isinstance(node.callee.object, VariableNode)
                and node.callee.object.name in self.registry.definitions
            ):
                return node

            matched = self.registry.match_call(node, lang=ctx.source_lang, profile=ctx.profile)
            if matched is not None:
                # Do not strip assign_target if a statement-lift form appears inside a value expression
                if matched.lift_kind == NodeKind.STATEMENT and matched.assign_target is not None:
                    return node
                if (
                    isinstance(node, CallNode)
                    and isinstance(node.callee, AccessNode)
                    and isinstance(node.callee.object, VariableNode)
                    and node.callee.object.name == matched.domain
                    and node.callee.property == matched.method
                    and node.arguments == matched.args
                    and node.keyword_args == matched.kwargs
                ):
                    return node
                return self._build_canonical_call(node, matched)
        return node

    def leave_node(self, node: ASTNode, ctx: NormContext) -> ASTNode:
        # Property-form APIs (`arr.length`, `arr?.count`) are matched bottom-up on AccessNode
        if isinstance(node, AccessNode):
            if isinstance(node.object, VariableNode) and node.object.name in self.registry.definitions:
                return node
            matched = self.registry.match_call(node, lang=ctx.source_lang, profile=ctx.profile)
            if matched is not None:
                return self._build_canonical_call(node, matched)
        return node
