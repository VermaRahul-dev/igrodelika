from __future__ import annotations

from typing import List

from syntax.ast.api_schema import ApiImpl, CallForm, EmitSpec, MatchSpec, MethodImpl

KOTLIN_API_IMPLS: List[ApiImpl] = [
    # --- IO ---
    ApiImpl("io", "kotlin", "default", {
        "print": [MethodImpl(MatchSpec(("println", "print"), CallForm.FREE), EmitSpec("println", CallForm.FREE))],
        "input": [MethodImpl(MatchSpec(("readln", "readLine"), CallForm.FREE), EmitSpec("readln", CallForm.FREE))],
    }),
    ApiImpl("io", "kotlin", "android", {
        "print": [MethodImpl(MatchSpec(("Log.d", "println", "print"), CallForm.FREE), EmitSpec("println", CallForm.FREE))],
        "input": [MethodImpl(MatchSpec(("readln", "readLine"), CallForm.FREE), EmitSpec("readln", CallForm.FREE))],
    }),
    # --- LST ---
    ApiImpl("lst", "kotlin", "default", {
        "length": [MethodImpl(
            MatchSpec(("size",), CallForm.PROPERTY, receiver_param="xs"),
            EmitSpec("size", CallForm.PROPERTY, receiver_param="xs", emit_as_access=True),
        )],
        "append": [MethodImpl(
            MatchSpec(("add",), CallForm.METHOD, receiver_param="xs"),
            EmitSpec("add", CallForm.METHOD, receiver_param="xs"),
        )],
    }),
    # --- MATH ---
    ApiImpl("math", "kotlin", "default", {
        "sqrt": [MethodImpl(MatchSpec(("kotlin.math.sqrt", "sqrt"), CallForm.FREE), EmitSpec("sqrt", CallForm.FREE, imports=("import kotlin.math.sqrt",)))],
        "sin": [MethodImpl(MatchSpec(("kotlin.math.sin", "sin"), CallForm.FREE), EmitSpec("sin", CallForm.FREE, imports=("import kotlin.math.sin",)))],
        "cos": [MethodImpl(MatchSpec(("kotlin.math.cos", "cos"), CallForm.FREE), EmitSpec("cos", CallForm.FREE, imports=("import kotlin.math.cos",)))],
        "abs": [
            MethodImpl(MatchSpec(("kotlin.math.abs", "abs"), CallForm.FREE), EmitSpec("abs", CallForm.FREE, imports=("import kotlin.math.abs",))),
            MethodImpl(MatchSpec(("kotlin.math.abs", "abs"), CallForm.FREE), EmitSpec("abs", CallForm.FREE, imports=("import kotlin.math.abs",))),
        ],
    }),
]
