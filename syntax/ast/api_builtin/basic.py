from __future__ import annotations

from typing import List

from syntax.ast.api_schema import ApiImpl, CallForm, EmitSpec, MatchSpec, MethodImpl, NodeKind

BASIC_API_IMPLS: List[ApiImpl] = [
    # --- IO ---
    ApiImpl("io", "basic", "default", {
        "print": [MethodImpl(
            MatchSpec(("PRINT",), CallForm.STATEMENT, from_kind=NodeKind.STATEMENT),
            EmitSpec("PRINT", CallForm.STATEMENT, to_kind=NodeKind.STATEMENT, hook="basic.print_emit", supports_null_safe=False),
        )],
        "input": [MethodImpl(
            MatchSpec(
                ("INPUT",),
                CallForm.STATEMENT,
                from_kind=NodeKind.STATEMENT,
                to_kind=NodeKind.STATEMENT,
                assign_target="arg:-1",
            ),
            EmitSpec("INPUT", CallForm.STATEMENT, to_kind=NodeKind.STATEMENT, hook="basic.input_emit", supports_null_safe=False),
        )],
    }),
    # --- LST ---
    ApiImpl("lst", "basic", "default", {
        "length": [MethodImpl(
            MatchSpec(("LEN",), CallForm.FREE, arg_order=((0, "xs"),)),
            EmitSpec("LEN", CallForm.FREE, arg_order=((0, "xs"),), supports_null_safe=False),
        )],
    }),
    # --- MATH ---
    ApiImpl("math", "basic", "default", {
        "sqrt": [MethodImpl(MatchSpec(("SQR",), CallForm.FREE), EmitSpec("SQR", CallForm.FREE, supports_null_safe=False))],
        "sin": [MethodImpl(MatchSpec(("SIN",), CallForm.FREE), EmitSpec("SIN", CallForm.FREE, supports_null_safe=False))],
        "cos": [MethodImpl(MatchSpec(("COS",), CallForm.FREE), EmitSpec("COS", CallForm.FREE, supports_null_safe=False))],
        "abs": [
            MethodImpl(MatchSpec(("ABS",), CallForm.FREE), EmitSpec("ABS", CallForm.FREE, supports_null_safe=False)),
            MethodImpl(MatchSpec(("ABS",), CallForm.FREE), EmitSpec("ABS", CallForm.FREE, supports_null_safe=False)),
        ],
    }),
]
