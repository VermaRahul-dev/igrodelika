from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, fields, is_dataclass, replace
import logging
from typing import Any, List, Optional

from syntax.ast.nodes import ASTNode, MethodNode

logger = logging.getLogger(__name__)


@dataclass
class NormContext:
    """Explicit context passed through pipeline passes without global state."""
    source_lang: Optional[str] = None
    profile: str = "default"
    current_func: Optional[str] = None
    diagnostics: List[str] = field(default_factory=list)

    def with_func(self, func_name: Optional[str]) -> NormContext:
        return NormContext(
            source_lang=self.source_lang,
            profile=self.profile,
            current_func=func_name,
            diagnostics=self.diagnostics,
        )


class Pass(ABC):
    """Single AST transformation step: ASTNode -> ASTNode."""

    name: str = "unnamed_pass"

    @abstractmethod
    def run(self, tree: ASTNode, ctx: NormContext) -> ASTNode:
        ...


class Pipeline:
    """Ordered sequence of AST normalization passes."""

    def __init__(self, passes: List[Pass]):
        self.passes = list(passes)

    def run(self, tree: ASTNode, ctx: Optional[NormContext] = None) -> ASTNode:
        res_tree, _ = self.run_with_diagnostics(tree, ctx)
        return res_tree

    def run_with_diagnostics(
        self,
        tree: ASTNode,
        ctx: Optional[NormContext] = None,
    ) -> tuple[ASTNode, List[str]]:
        active_ctx = NormContext(
            source_lang=ctx.source_lang if ctx else None,
            profile=ctx.profile if ctx else "default",
            current_func=ctx.current_func if ctx else None,
        )
        for p in self.passes:
            before = tree
            tree = p.run(tree, active_ctx)
            if tree is not before:
                active_ctx.diagnostics.append(f"pass:{p.name}")
                logger.debug("Pipeline pass '%s' modified AST", p.name)
        
        if ctx is not None:
            ctx.diagnostics.extend(active_ctx.diagnostics)
        
        return tree, list(active_ctx.diagnostics)
        


class AstRewriter(Pass):
    """Generic copy-on-write AST rewriter using dataclass introspection."""

    def run(self, tree: ASTNode, ctx: NormContext) -> ASTNode:
        return self.visit(tree, ctx)

    def visit(self, node: Any, ctx: NormContext) -> Any:
        if not isinstance(node, ASTNode) or not is_dataclass(node):
            return node

        # 1. Top-down hook (before visiting children)
        current = self.enter_node(node, ctx)
        if not isinstance(current, ASTNode):
            return current

        # Compute child context AFTER enter_node so renamed MethodNodes update current_func
        child_ctx = ctx.with_func(current.name) if isinstance(current, MethodNode) else ctx

        # 2. Recursively rewrite children (copy-on-write)
        updates: dict[str, Any] = {}
        for f in fields(current):
            val = getattr(current, f.name)
            new_val = self._rewrite_field_value(val, child_ctx)
            if new_val is not val:
                updates[f.name] = new_val

        rewritten = replace(current, **updates) if updates else current

        # 3. Bottom-up hook (after visiting children)
        return self.leave_node(rewritten, child_ctx)

    def enter_node(self, node: ASTNode, ctx: NormContext) -> ASTNode:
        """Override to transform a node top-down before visiting children."""
        return node

    def leave_node(self, node: ASTNode, ctx: NormContext) -> ASTNode:
        """Override to transform a node bottom-up after visiting children."""
        return node

    def _rewrite_field_value(self, val: Any, ctx: NormContext) -> Any:
        if isinstance(val, ASTNode):
            return self.visit(val, ctx)
        if isinstance(val, list):
            changed = False
            new_list = []
            for item in val:
                new_item = self.visit(item, ctx) if isinstance(item, ASTNode) else item
                if new_item is not item:
                    changed = True
                new_list.append(new_item)
            return new_list if changed else val
        if isinstance(val, dict):
            changed = False
            new_dict = {}
            for k, v in val.items():
                new_v = self.visit(v, ctx) if isinstance(v, ASTNode) else v
                if new_v is not v:
                    changed = True
                new_dict[k] = new_v
            return new_dict if changed else val
        return val
