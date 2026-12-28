from __future__ import annotations

from typing import List

from syntax.ast.api_builtin import hooks as _hooks  # noqa: F401
from syntax.ast.api_builtin.basic import BASIC_API_IMPLS
from syntax.ast.api_builtin.cpp import CPP_API_IMPLS
from syntax.ast.api_builtin.definitions import BUILTIN_API_DEFS, MATH_DEFINITION
from syntax.ast.api_builtin.hooks import BUILTIN_HOOKS
from syntax.ast.api_builtin.java import JAVA_API_IMPLS
from syntax.ast.api_builtin.javascript import JAVASCRIPT_API_IMPLS
from syntax.ast.api_builtin.kotlin import KOTLIN_API_IMPLS
from syntax.ast.api_builtin.pascal import PASCAL_API_IMPLS
from syntax.ast.api_builtin.python import PYTHON_API_IMPLS
from syntax.ast.api_builtin.swift import SWIFT_API_IMPLS
from syntax.ast.api_schema import ApiImpl

BUILTIN_API_IMPLS: List[ApiImpl] = [
    *PYTHON_API_IMPLS,
    *JAVASCRIPT_API_IMPLS,
    *CPP_API_IMPLS,
    *JAVA_API_IMPLS,
    *KOTLIN_API_IMPLS,
    *SWIFT_API_IMPLS,
    *PASCAL_API_IMPLS,
    *BASIC_API_IMPLS,
]

__all__ = [
    "BUILTIN_API_DEFS",
    "BUILTIN_API_IMPLS",
    "BUILTIN_HOOKS",
    "MATH_DEFINITION",
]
