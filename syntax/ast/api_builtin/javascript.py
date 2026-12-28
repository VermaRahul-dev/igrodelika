from __future__ import annotations

from typing import List

from syntax.ast.api_schema import ApiImpl, CallForm, EmitSpec, MatchSpec, MethodImpl

JAVASCRIPT_API_IMPLS: List[ApiImpl] = [
    # --- IO ---
    ApiImpl("io", "javascript", "default", {
        "print": [MethodImpl(MatchSpec(("console.log",), CallForm.METHOD), EmitSpec("console.log", CallForm.FREE))],
        "input": [MethodImpl(MatchSpec(("prompt",), CallForm.FREE), EmitSpec("prompt", CallForm.FREE))],
    }),
    ApiImpl("io", "javascript", "node", {
        "print": [MethodImpl(MatchSpec(("console.log",), CallForm.METHOD), EmitSpec("console.log", CallForm.FREE))],
        "input": [MethodImpl(MatchSpec(("readline", "prompt"), CallForm.FREE), EmitSpec("prompt", CallForm.FREE))],
    }),
    # --- LST ---
    ApiImpl("lst", "javascript", "default", {
        "length": [MethodImpl(
            MatchSpec(("length",), CallForm.PROPERTY, receiver_param="xs"),
            EmitSpec("length", CallForm.PROPERTY, receiver_param="xs", emit_as_access=True),
        )],
        "append": [MethodImpl(
            MatchSpec(("push",), CallForm.METHOD, receiver_param="xs"),
            EmitSpec("push", CallForm.METHOD, receiver_param="xs"),
        )],
    }),
    # --- MATH ---
    ApiImpl("math", "javascript", "default", {
        "sqrt": [MethodImpl(MatchSpec(("Math.sqrt",), CallForm.FREE), EmitSpec("Math.sqrt", CallForm.FREE))],
        "sin": [MethodImpl(MatchSpec(("Math.sin",), CallForm.FREE), EmitSpec("Math.sin", CallForm.FREE))],
        "cos": [MethodImpl(MatchSpec(("Math.cos",), CallForm.FREE), EmitSpec("Math.cos", CallForm.FREE))],
        "abs": [
            MethodImpl(MatchSpec(("Math.abs",), CallForm.FREE), EmitSpec("Math.abs", CallForm.FREE)),
            MethodImpl(MatchSpec(("Math.abs",), CallForm.FREE), EmitSpec("Math.abs", CallForm.FREE)),
        ],
    }),
]
