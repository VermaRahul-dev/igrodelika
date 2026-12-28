from __future__ import annotations

from typing import List

from syntax.ast.api_schema import ApiImpl, CallForm, EmitSpec, MatchSpec, MethodImpl, NodeKind

PASCAL_API_IMPLS: List[ApiImpl] = [
    # --- IO ---
    ApiImpl("io", "pascal", "default", {
        "print": [MethodImpl(
            MatchSpec(("Writeln", "Write", "writeln", "write"), CallForm.FREE),
            EmitSpec("writeln", CallForm.FREE, supports_null_safe=False),
        )],
        "input": [MethodImpl(
            MatchSpec(
                ("Readln", "Read", "readln", "read"),
                CallForm.FREE,
                from_kind=NodeKind.STATEMENT,
                to_kind=NodeKind.STATEMENT,
                assign_target="arg:-1",
            ),
            EmitSpec(
                "readln",
                CallForm.FREE,
                template="readln({target})",
                to_kind=NodeKind.STATEMENT,
                terminator=";",
                supports_null_safe=False,
            ),
        )],
    }),
    # --- LST ---
    ApiImpl("lst", "pascal", "default", {
        "length": [MethodImpl(
            MatchSpec(("Length", "length"), CallForm.FREE, arg_order=((0, "xs"),)),
            EmitSpec("length", CallForm.FREE, arg_order=((0, "xs"),), supports_null_safe=False),
        )],
    }),
    # --- MATH ---
    ApiImpl("math", "pascal", "default", {
        "sqrt": [MethodImpl(MatchSpec(("Sqrt", "sqrt"), CallForm.FREE), EmitSpec("sqrt", CallForm.FREE, supports_null_safe=False))],
        "sin": [MethodImpl(MatchSpec(("Sin", "sin"), CallForm.FREE), EmitSpec("sin", CallForm.FREE, supports_null_safe=False))],
        "cos": [MethodImpl(MatchSpec(("Cos", "cos"), CallForm.FREE), EmitSpec("cos", CallForm.FREE, supports_null_safe=False))],
        "abs": [
            MethodImpl(MatchSpec(("Abs", "abs"), CallForm.FREE), EmitSpec("abs", CallForm.FREE, supports_null_safe=False)),
            MethodImpl(MatchSpec(("Abs", "abs"), CallForm.FREE), EmitSpec("abs", CallForm.FREE, supports_null_safe=False)),
        ],
    }),
]
