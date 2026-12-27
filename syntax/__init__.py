from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Type

from syntax.ast.nodes import ModuleNode
from syntax.lexer import Lexer, Token
from syntax.parsers.code.base_code_parser import BaseCodeParser
from syntax.parsers.code.basic_parser import BasicParser
from syntax.parsers.code.cpp_parser import CppParser
from syntax.parsers.code.java_parser import JavaParser
from syntax.parsers.code.js_parser import JsParser
from syntax.parsers.code.kotlin_parser import KotlinParser
from syntax.parsers.code.pascal_parser import PascalParser
from syntax.parsers.code.python_parser import PythonParser
from syntax.parsers.code.swift_parser import SwiftParser
from syntax.parsers.indented_parser import IndentedParser

PARSERS_BY_LANG: Dict[str, Type[BaseCodeParser]] = {
    "python": PythonParser,
    "py": PythonParser,
    "cpp": CppParser,
    "c++": CppParser,
    "c": CppParser,
    "java": JavaParser,
    "kotlin": KotlinParser,
    "kt": KotlinParser,
    "swift": SwiftParser,
    "javascript": JsParser,
    "js": JsParser,
    "basic": BasicParser,
    "bas": BasicParser,
    "qb": BasicParser,
    "zx": BasicParser,
    "pascal": PascalParser,
    "pas": PascalParser,
    "delphi": PascalParser,
}

EXT_TO_LANG: Dict[str, str] = {
    ".py": "python",
    ".pyw": "python",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".h": "cpp",
    ".c": "cpp",
    ".java": "java",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".swift": "swift",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".bas": "basic",
    ".qb": "basic",
    ".zx": "basic",
    ".pas": "pascal",
    ".pp": "pascal",
    ".dpr": "pascal",
}


def detect_language_from_path(file_path: str) -> Optional[str]:
    """Detects canonical language name from a file path extension."""
    ext = Path(file_path).suffix.lower()
    return EXT_TO_LANG.get(ext)


def get_code_parser(
    lang: str,
    tokens: List[Token],
    file_path: str = "",
    source_text: str = "",
) -> BaseCodeParser:
    """Instantiates the appropriate UAST parser for the given language name or alias."""
    key = lang.strip().lower()
    parser_cls = PARSERS_BY_LANG.get(key)
    if parser_cls is None:
        supported = ", ".join(sorted(set(EXT_TO_LANG.values())))
        raise ValueError(f"Unsupported language '{lang}'. Supported languages: {supported}")
    return parser_cls(tokens, file_path=file_path, source_text=source_text)


def parse_tokens(
    tokens: List[Token],
    lang: str,
    file_path: str = "",
    source_text: str = "",
) -> ModuleNode:
    """Parses pre-tokenized tokens into a canonical UAST ModuleNode (fast path for code editor)."""
    parser = get_code_parser(lang, tokens, file_path=file_path, source_text=source_text)
    return parser.parse()


def parse_code(
    source: str,
    lang: Optional[str] = None,
    file_path: str = "",
) -> ModuleNode:
    """Tokenizes and parses source code into a canonical UAST ModuleNode."""
    resolved_lang = lang or (detect_language_from_path(file_path) if file_path else None)
    if not resolved_lang:
        raise ValueError("Language must be specified either via 'lang' or a recognized 'file_path' extension.")

    tokens = Lexer(resolved_lang).tokenize(source)
    return parse_tokens(tokens, resolved_lang, file_path=file_path, source_text=source)


__all__ = [
    "BaseCodeParser",
    "PythonParser",
    "CppParser",
    "JavaParser",
    "KotlinParser",
    "SwiftParser",
    "JsParser",
    "BasicParser",
    "PascalParser",
    "PARSERS_BY_LANG",
    "EXT_TO_LANG",
    "detect_language_from_path",
    "get_code_parser",
    "parse_tokens",
    "parse_code",
    "IndentedParser"
]
