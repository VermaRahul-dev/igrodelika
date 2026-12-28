from __future__ import annotations

from typing import Dict, Optional, Type

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.nodes import ModuleNode
from syntax.ast.normalizer import AstNormalizer
from syntax.codegen.base_codegen import BaseCodeGenerator
from syntax.codegen.basic_codegen import BasicCodeGenerator
from syntax.codegen.brace_codegen import BraceCodeGenerator
from syntax.codegen.cpp_codegen import CppCodeGenerator
from syntax.codegen.java_codegen import JavaCodeGenerator
from syntax.codegen.js_codegen import JsCodeGenerator
from syntax.codegen.kotlin_codegen import KotlinCodeGenerator
from syntax.codegen.pascal_codegen import PascalCodeGenerator
from syntax.codegen.python_codegen import PythonCodeGenerator
from syntax.codegen.swift_codegen import SwiftCodeGenerator

GENERATORS_BY_LANG: Dict[str, Type[BaseCodeGenerator]] = {
    "python": PythonCodeGenerator,
    "py": PythonCodeGenerator,
    "cpp": CppCodeGenerator,
    "c++": CppCodeGenerator,
    "java": JavaCodeGenerator,
    "kotlin": KotlinCodeGenerator,
    "kt": KotlinCodeGenerator,
    "swift": SwiftCodeGenerator,
    "javascript": JsCodeGenerator,
    "js": JsCodeGenerator,
    "basic": BasicCodeGenerator,
    "bas": BasicCodeGenerator,
    "qb": BasicCodeGenerator,
    "pascal": PascalCodeGenerator,
    "pas": PascalCodeGenerator,
    "delphi": PascalCodeGenerator,
}

def generate_code(
    module: ModuleNode,
    target_lang: str,
    profile: Optional[str] = None,
    api_registry: Optional[ApiRegistry] = None,
    normalize: bool = True,
    source_lang: Optional[str] = None,
) -> str:
    """Normalizes UAST (optionally) and generates source code for `target_lang` and `profile`."""
    key = target_lang.strip().lower()
    gen_cls = GENERATORS_BY_LANG.get(key)
    if gen_cls is None:
        supported = ", ".join(sorted(GENERATORS_BY_LANG.keys()))
        raise ValueError(f"Unsupported target language '{target_lang}'. Available: {supported}")

    registry = api_registry or ApiRegistry()
    if normalize:
        normalizer = AstNormalizer(
            api_registry=registry,
            source_lang=source_lang,
            profile=profile,
        )
        ast_to_emit = normalizer.normalize(module)
    else:
        ast_to_emit = module

    generator = gen_cls(api_registry=registry, profile=profile)
    return generator.generate(ast_to_emit)

__all__ = [
    "BaseCodeGenerator",
    "BraceCodeGenerator",
    "PythonCodeGenerator",
    "CppCodeGenerator",
    "JavaCodeGenerator",
    "KotlinCodeGenerator",
    "SwiftCodeGenerator",
    "JsCodeGenerator",
    "BasicCodeGenerator",
    "PascalCodeGenerator",
    "GENERATORS_BY_LANG",
    "generate_code",
]
