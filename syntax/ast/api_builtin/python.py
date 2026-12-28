from __future__ import annotations

from typing import List

from syntax.ast.api_schema import ApiImpl, CallForm, EmitSpec, MatchSpec, MethodImpl

PYTHON_API_IMPLS: List[ApiImpl] = [
    # --- IO ---
    ApiImpl("io", "python", "default", {
        "print": [MethodImpl(MatchSpec(("print",), CallForm.FREE), EmitSpec("print", CallForm.FREE, supports_null_safe=False))],
        "input": [MethodImpl(MatchSpec(("input",), CallForm.FREE), EmitSpec("input", CallForm.FREE, supports_null_safe=False))],
    }),
    ApiImpl("io", "python", "kivy", {
        "print": [MethodImpl(
            MatchSpec(("engine.io.print", "print"), CallForm.FREE),
            EmitSpec("engine.io.print", CallForm.FREE, imports=("from igrodelika.api import engine",), supports_null_safe=False),
        )],
        "input": [MethodImpl(
            MatchSpec(("engine.io.input", "input"), CallForm.FREE),
            EmitSpec("engine.io.input", CallForm.FREE, imports=("from igrodelika.api import engine",), supports_null_safe=False),
        )],
    }),
    # --- LST ---
    ApiImpl("lst", "python", "default", {
        "length": [MethodImpl(
            MatchSpec(("len",), CallForm.FREE, arg_order=((0, "xs"),)),
            EmitSpec("len", CallForm.FREE, arg_order=((0, "xs"),), supports_null_safe=False),
        )],
        "append": [MethodImpl(
            MatchSpec(("append",), CallForm.METHOD, receiver_param="xs"),
            EmitSpec("append", CallForm.METHOD, receiver_param="xs", supports_null_safe=False),
        )],
    }),
    # --- MATH ---
    ApiImpl("math", "python", "default", {
        "sqrt": [MethodImpl(MatchSpec(("math.sqrt",), CallForm.FREE), EmitSpec("math.sqrt", CallForm.FREE, imports=("import math",), supports_null_safe=False))],
        "sin": [MethodImpl(MatchSpec(("math.sin",), CallForm.FREE), EmitSpec("math.sin", CallForm.FREE, imports=("import math",), supports_null_safe=False))],
        "cos": [MethodImpl(MatchSpec(("math.cos",), CallForm.FREE), EmitSpec("math.cos", CallForm.FREE, imports=("import math",), supports_null_safe=False))],
        "abs": [
            MethodImpl(MatchSpec(("abs",), CallForm.FREE), EmitSpec("abs", CallForm.FREE, supports_null_safe=False)),
            MethodImpl(MatchSpec(("abs",), CallForm.FREE), EmitSpec("abs", CallForm.FREE, supports_null_safe=False)),
        ],
    }),
    ApiImpl("math", "python", "numpy", {
        "sqrt": [MethodImpl(MatchSpec(("np.sqrt", "math.sqrt"), CallForm.FREE), EmitSpec("np.sqrt", CallForm.FREE, imports=("import numpy as np",), supports_null_safe=False))],
        "sin": [MethodImpl(MatchSpec(("np.sin", "math.sin"), CallForm.FREE), EmitSpec("np.sin", CallForm.FREE, imports=("import numpy as np",), supports_null_safe=False))],
        "cos": [MethodImpl(MatchSpec(("np.cos", "math.cos"), CallForm.FREE), EmitSpec("np.cos", CallForm.FREE, imports=("import numpy as np",), supports_null_safe=False))],
        "abs": [
            MethodImpl(MatchSpec(("np.abs", "abs"), CallForm.FREE), EmitSpec("np.abs", CallForm.FREE, imports=("import numpy as np",), supports_null_safe=False)),
            MethodImpl(MatchSpec(("np.abs", "abs"), CallForm.FREE), EmitSpec("np.abs", CallForm.FREE, imports=("import numpy as np",), supports_null_safe=False)),
        ],
    }),
]
