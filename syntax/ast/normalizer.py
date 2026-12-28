from __future__ import annotations

from typing import Optional

from .api_registry import ApiRegistry, callee_to_dotted_name
from .nodes import ModuleNode
from .passes import (

    ApiMatchPass,
    ControlFlowNormalizePass,
    LiteralNormalizePass,
    TypeNormalizePass,
)
from syntax.ast.pipeline import NormContext, Pipeline

class AstNormalizer:
    """Facade running the ordered canonical normalization pipeline over a ModuleNode."""

    def __init__(
        self,
        api_registry: Optional[ApiRegistry] = None,
        normalize_api: bool = True,
        source_lang: Optional[str] = None,
        profile: Optional[str] = None,
    ):
        self.api = api_registry or ApiRegistry()
        self.source_lang = source_lang
        self.profile = profile or "default"
        self.last_diagnostics: list[str] = []

        passes = [
            TypeNormalizePass(),
            LiteralNormalizePass(),
            ControlFlowNormalizePass(),
        ]
        if normalize_api:
            passes.append(ApiMatchPass(self.api))
          
        self.pipeline = Pipeline(passes)

    def normalize(self, module: ModuleNode) -> ModuleNode:
        mod, diags = self.normalize_with_diagnostics(module)
        self.last_diagnostics = diags
        return mod


    def normalize_with_diagnostics(self, module: ModuleNode) -> tuple[ModuleNode, list[str]]:
        ctx = NormContext(source_lang=self.source_lang, profile=self.profile)
        return self.pipeline.run_with_diagnostics(module, ctx)  # type: ignore

    
__all__ = [
    "ApiRegistry",
    "AstNormalizer",
    "callee_to_dotted_name",
]
