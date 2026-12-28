from __future__ import annotations

from typing import Dict

from syntax.ast.api_schema import (
    BUILTIN_DOMAIN_DEFINITIONS,
    ApiDefinition,
    MethodSpec,
    ParamSpec,
)
from syntax.ast.nodes import TypeNode

MATH_DEFINITION = ApiDefinition(
    domain="math",
    methods={
        "sqrt": [MethodSpec("sqrt", (ParamSpec("x", TypeNode(name="Float")),), TypeNode(name="Float"))],
        "sin": [MethodSpec("sin", (ParamSpec("x", TypeNode(name="Float")),), TypeNode(name="Float"))],
        "cos": [MethodSpec("cos", (ParamSpec("x", TypeNode(name="Float")),), TypeNode(name="Float"))],
        "abs": [
            MethodSpec("abs", (ParamSpec("x", TypeNode(name="Int")),), TypeNode(name="Int"), overload_key="int"),
            MethodSpec("abs", (ParamSpec("x", TypeNode(name="Float")),), TypeNode(name="Float"), overload_key="float"),
        ],
    },
)

BUILTIN_API_DEFS: Dict[str, ApiDefinition] = {
    **BUILTIN_DOMAIN_DEFINITIONS,
    "math": MATH_DEFINITION,
}
