from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
from typing import Any, Callable, Dict, Optional, Tuple

import numpy as np

# import sympy as sp  # TODO: Think about adding SymPy later for full symbolic algebra (equations, derivatives, integrals)

from syntax.ast.nodes import ASTNode
from syntax.runtime.calculator import Calculator

@dataclass
class MathResult:
    """Structured result for UI visualization: numeric value + exact fraction or n-th root form."""
    numeric: Any
    exact_str: str
    fraction: Optional[Tuple[int, int]] = None
    is_matrix: bool = False

    def __str__(self) -> str:
        if self.exact_str and self.exact_str != str(self.numeric):
            return f"{self.exact_str} (≈ {self.numeric})"
        return str(self.numeric)

def _simplify_nth_root(value: float, max_n: int = 6, max_radicand: int = 10_000) -> Optional[str]:
    """Tries to express `value` as `k * sqrt(m)` or `k * root(m, n)` for small integer n, k, m."""
    if abs(value) < 1e-12:
        return None
    sign = "-" if value < 0 else ""
    abs_val = abs(value)

    for n in range(2, max_n + 1):
        # Check if abs_val^n is close to an integer `radicand`
        power = abs_val ** n
        radicand = round(power)
        if radicand < 2 or radicand > max_radicand:
            continue
        if abs(power - radicand) > 1e-8 * max(1.0, power):
            continue

        # Factor out largest k^n dividing radicand: radicand = k^n * rem
        coeff = 1
        rem = radicand
        limit = int(round(rem ** (1.0 / n))) + 1
        for k in range(limit, 1, -1):
            kn = k ** n
            if rem % kn == 0:
                coeff = k
                rem //= kn
                break

        if rem == 1:
            return f"{sign}{coeff}"
        root_part = f"sqrt({rem})" if n == 2 else f"root({rem}, {n})"
        return f"{sign}{coeff}*{root_part}" if coeff > 1 else f"{sign}{root_part}"

    return None

def format_exact_number(value: Any, max_denominator: int = 10_000) -> MathResult:
    """Converts a float/int/ndarray into a MathResult with exact fraction or n-th root representation."""
    if isinstance(value, np.ndarray):
        return MathResult(
            numeric=value,
            exact_str=np.array2string(value, precision=4, suppress_small=True),
            is_matrix=True,
        )

    if isinstance(value, (int, np.integer)):
        iv = int(value)
        return MathResult(numeric=iv, exact_str=str(iv), fraction=(iv, 1))

    if isinstance(value, (float, np.floating)):
        fv = float(value)
        if not math.isfinite(fv):
            return MathResult(numeric=fv, exact_str=str(fv))

        # 1. Try exact rational fraction first (e.g. 0.875 -> 7/8)
        frac = Fraction(fv).limit_denominator(max_denominator)
        if abs(float(frac) - fv) < 1e-11:
            exact = str(frac.numerator) if frac.denominator == 1 else f"{frac.numerator}/{frac.denominator}"
            return MathResult(
                numeric=fv,
                exact_str=exact,
                fraction=(frac.numerator, frac.denominator),
            )

        # 2. Try n-th root simplification (e.g. sqrt(12) -> 2*sqrt(3), root(54, 3) -> 3*root(2, 3))
        root_str = _simplify_nth_root(fv)
        if root_str is not None:
            return MathResult(numeric=fv, exact_str=root_str)

        return MathResult(numeric=fv, exact_str=f"{fv:.6g}")

    return MathResult(numeric=value, exact_str=str(value))

NUMPY_FUNCTIONS: Dict[str, Callable[..., Any]] = {
    "vec": lambda *args: np.array(args[0] if len(args) == 1 and isinstance(args[0], (list, tuple)) else args, dtype=float),
    "mat": lambda rows: np.array(rows, dtype=float),
    "zeros": lambda *shape: np.zeros(shape, dtype=float),
    "ones": lambda *shape: np.ones(shape, dtype=float),
    "eye": lambda n: np.eye(int(n), dtype=float),
    "dot": lambda a, b: float(np.dot(np.asarray(a), np.asarray(b))) if np.asarray(a).ndim == 1 else np.matmul(np.asarray(a), np.asarray(b)),
    "cross": lambda a, b: np.cross(np.asarray(a), np.asarray(b)),
    "det": lambda m: float(np.linalg.det(np.asarray(m))),
    "inv": lambda m: np.linalg.inv(np.asarray(m)),
    "transpose": lambda m: np.transpose(np.asarray(m)),
    "T": lambda m: np.transpose(np.asarray(m)),
    "norm": lambda v: float(np.linalg.norm(np.asarray(v))),
    "solve": lambda a, b: np.linalg.solve(np.asarray(a), np.asarray(b)),
    "eigvals": lambda m: np.linalg.eigvals(np.asarray(m)),
}

class MathCalculator(Calculator):
    """Extended scientific & linear-algebra calculator supporting NumPy arrays, fractions, and n-th roots."""

    def __init__(
        self,
        variables: Optional[Dict[str, Any]] = None,
        functions: Optional[Dict[str, Callable[..., Any]]] = None,
    ):
        merged_funcs = dict(NUMPY_FUNCTIONS)
        if functions:
            merged_funcs.update(functions)
        super().__init__(variables=variables, functions=merged_funcs, power_caret=True)

    def evaluate_formatted(self, node: ASTNode) -> MathResult:
        """Evaluates AST node and returns a MathResult with fraction / n-th root visualization."""
        raw = self.evaluate(node)
        return format_exact_number(raw)
