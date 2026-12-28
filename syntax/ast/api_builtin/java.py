from __future__ import annotations

from typing import List

from syntax.ast.api_schema import ApiImpl, CallForm, EmitSpec, MatchSpec, MethodImpl

JAVA_API_IMPLS: List[ApiImpl] = [
    # --- IO ---
    ApiImpl("io", "java", "default", {
        "print": [MethodImpl(MatchSpec(("System.out.println",), CallForm.METHOD), EmitSpec("System.out.println", CallForm.FREE, supports_null_safe=False))],
        "input": [MethodImpl(MatchSpec(("System.console().readLine",), CallForm.METHOD), EmitSpec("System.console().readLine", CallForm.FREE, supports_null_safe=False))],
    }),
    # --- LST ---
    ApiImpl("lst", "java", "default", {
        "length": [MethodImpl(
            MatchSpec(("size",), CallForm.METHOD, receiver_param="xs"),
            EmitSpec("size", CallForm.METHOD, receiver_param="xs", supports_null_safe=False),
        )],
        "append": [MethodImpl(
            MatchSpec(("add",), CallForm.METHOD, receiver_param="xs"),
            EmitSpec("add", CallForm.METHOD, receiver_param="xs", supports_null_safe=False),
        )],
    }),
    # --- MATH ---
    ApiImpl("math", "java", "default", {
        "sqrt": [MethodImpl(MatchSpec(("Math.sqrt",), CallForm.FREE), EmitSpec("Math.sqrt", CallForm.FREE, supports_null_safe=False))],
        "sin": [MethodImpl(MatchSpec(("Math.sin",), CallForm.FREE), EmitSpec("Math.sin", CallForm.FREE, supports_null_safe=False))],
        "cos": [MethodImpl(MatchSpec(("Math.cos",), CallForm.FREE), EmitSpec("Math.cos", CallForm.FREE, supports_null_safe=False))],
        "abs": [
            MethodImpl(MatchSpec(("Math.abs",), CallForm.FREE), EmitSpec("Math.abs", CallForm.FREE, supports_null_safe=False)),
            MethodImpl(MatchSpec(("Math.abs",), CallForm.FREE), EmitSpec("Math.abs", CallForm.FREE, supports_null_safe=False)),
        ],
    }),
]
