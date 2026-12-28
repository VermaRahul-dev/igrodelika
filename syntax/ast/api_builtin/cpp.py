from __future__ import annotations

from typing import List

from syntax.ast.api_schema import ApiImpl, CallForm, EmitSpec, MatchSpec, MethodImpl, NodeKind

CPP_API_IMPLS: List[ApiImpl] = [
    # --- IO ---
    ApiImpl("io", "cpp", "default", {
        "print": [MethodImpl(
            MatchSpec(("std::cout",), CallForm.OPERATOR, from_kind=NodeKind.STATEMENT, strip_sentinels=("std::endl",)),
            EmitSpec(
                "std::cout",
                CallForm.TEMPLATE,
                template="std::cout << {0} << std::endl",
                imports=("#include <iostream>",),
                to_kind=NodeKind.STATEMENT,
                supports_null_safe=False,
            ),
        )],
        "input": [MethodImpl(
            MatchSpec(
                ("std::cin",),
                CallForm.OPERATOR,
                from_kind=NodeKind.STATEMENT,
                to_kind=NodeKind.STATEMENT,
                assign_target="arg:-1",
            ),
            EmitSpec(
                "std::cin",
                CallForm.OPERATOR,
                imports=("#include <iostream>",),
                to_kind=NodeKind.STATEMENT,
                hook="cpp.cin_emit",
                supports_null_safe=False,
            ),
        )],
    }),
    # --- LST ---
    ApiImpl("lst", "cpp", "default", {
        "length": [MethodImpl(
            MatchSpec(("size",), CallForm.METHOD, receiver_param="xs"),
            EmitSpec("size", CallForm.METHOD, receiver_param="xs", supports_null_safe=False),
        )],
        "append": [MethodImpl(
            MatchSpec(("push_back",), CallForm.METHOD, receiver_param="xs"),
            EmitSpec("push_back", CallForm.METHOD, receiver_param="xs", supports_null_safe=False),
        )],
    }),
    # --- MATH ---
    ApiImpl("math", "cpp", "default", {
        "sqrt": [MethodImpl(MatchSpec(("std::sqrt",), CallForm.FREE), EmitSpec("std::sqrt", CallForm.FREE, imports=("#include <cmath>",), supports_null_safe=False))],
        "sin": [MethodImpl(MatchSpec(("std::sin",), CallForm.FREE), EmitSpec("std::sin", CallForm.FREE, imports=("#include <cmath>",), supports_null_safe=False))],
        "cos": [MethodImpl(MatchSpec(("std::cos",), CallForm.FREE), EmitSpec("std::cos", CallForm.FREE, imports=("#include <cmath>",), supports_null_safe=False))],
        "abs": [
            MethodImpl(MatchSpec(("std::abs",), CallForm.FREE), EmitSpec("std::abs", CallForm.FREE, imports=("#include <cmath>",), supports_null_safe=False)),
            MethodImpl(MatchSpec(("std::fabs", "std::abs"), CallForm.FREE), EmitSpec("std::fabs", CallForm.FREE, imports=("#include <cmath>",), supports_null_safe=False)),
        ],
    }),
]
