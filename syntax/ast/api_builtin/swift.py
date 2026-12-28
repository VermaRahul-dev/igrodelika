from __future__ import annotations

from typing import List

from syntax.ast.api_schema import ApiImpl, CallForm, EmitSpec, MatchSpec, MethodImpl

SWIFT_API_IMPLS: List[ApiImpl] = [
    # --- IO ---
    ApiImpl("io", "swift", "default", {
        "print": [MethodImpl(MatchSpec(("print",), CallForm.FREE), EmitSpec("print", CallForm.FREE))],
        "input": [MethodImpl(MatchSpec(("readLine",), CallForm.FREE), EmitSpec("readLine", CallForm.FREE))],
    }),
    ApiImpl("io", "swift", "ios", {
        "print": [MethodImpl(MatchSpec(("NSLog", "print"), CallForm.FREE), EmitSpec("print", CallForm.FREE))],
        "input": [MethodImpl(MatchSpec(("readLine",), CallForm.FREE), EmitSpec("readLine", CallForm.FREE))],
    }),
    # --- LST ---
    ApiImpl("lst", "swift", "default", {
        "length": [MethodImpl(
            MatchSpec(("count",), CallForm.PROPERTY, receiver_param="xs"),
            EmitSpec("count", CallForm.PROPERTY, receiver_param="xs", emit_as_access=True),
        )],
        "append": [MethodImpl(
            MatchSpec(("append",), CallForm.METHOD, receiver_param="xs"),
            EmitSpec("append", CallForm.METHOD, receiver_param="xs"),
        )],
    }),
    # --- MATH ---
    ApiImpl("math", "swift", "default", {
        "sqrt": [MethodImpl(MatchSpec(("sqrt",), CallForm.FREE), EmitSpec("sqrt", CallForm.FREE, imports=("import Foundation",)))],
        "sin": [MethodImpl(MatchSpec(("sin",), CallForm.FREE), EmitSpec("sin", CallForm.FREE, imports=("import Foundation",)))],
        "cos": [MethodImpl(MatchSpec(("cos",), CallForm.FREE), EmitSpec("cos", CallForm.FREE, imports=("import Foundation",)))],
        "abs": [
            MethodImpl(MatchSpec(("abs",), CallForm.FREE), EmitSpec("abs", CallForm.FREE, imports=("import Foundation",))),
            MethodImpl(MatchSpec(("abs",), CallForm.FREE), EmitSpec("abs", CallForm.FREE, imports=("import Foundation",))),
        ],
    }),
]
