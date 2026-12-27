import math
import numpy as np
import pytest

from syntax import parse_code
from syntax.runtime import CalcError, Calculator, MathCalculator

def eval_basic(expr: str, calc: Calculator | None = None):
    c = calc or Calculator()
    return c.evaluate(parse_code(expr, "py"))

def eval_math(expr: str, calc: MathCalculator | None = None):
    c = calc or MathCalculator()
    return c.evaluate_formatted(parse_code(expr, "py"))

# =====================================================================
# 1. BASIC CALCULATOR: ARITHMETIC, FUNCTIONS, CONSTANTS & VARIABLES
# =====================================================================

def test_basic_arithmetic_and_powers():
    calc = Calculator()
    assert eval_basic("2 + 3 * 4", calc) == 14
    assert eval_basic("(2 + 3) * 4", calc) == 20
    # Both `^` (math caret) and `**` (Python power) work as exponentiation
    assert eval_basic("2 ^ 10", calc) == 1024
    assert eval_basic("2 ** 10", calc) == 1024
    assert eval_basic("-5 + 12 // 5", calc) == -3

def test_basic_math_functions_and_constants():
    calc = Calculator()
    assert math.isclose(eval_basic("sin(pi / 2)", calc), 1.0)
    assert math.isclose(eval_basic("cos(0) + log(e)", calc), 2.0)
    assert math.isclose(eval_basic("sqrt(144) + cbrt(27)", calc), 15.0)
    assert eval_basic("fact(5)", calc) == 120
    assert eval_basic("max(10, 25, 7) - min(3, 8)", calc) == 22

def test_basic_variables_and_errors():
    calc = Calculator(variables={"hp": 100})
    eval_basic("dmg = hp * 0.25", calc)
    assert eval_basic("hp - dmg", calc) == 75.0

    with pytest.raises(CalcError):
        eval_basic("unknown_var + 1", calc)

    with pytest.raises(ZeroDivisionError):
        eval_basic("10 / 0", calc)

# =====================================================================
# 2. MATH CALCULATOR: EXACT FRACTIONS & N-TH ROOTS VISUALIZATION
# =====================================================================

def test_exact_fractions_and_nth_roots():
    calc = MathCalculator()

    # Rational fractions
    res_frac = eval_math("3 / 4 + 1 / 8", calc)
    assert res_frac.exact_str == "7/8"
    assert res_frac.fraction == (7, 8)
    assert math.isclose(res_frac.numeric, 0.875)

    res_neg_frac = eval_math("-2 / 6", calc)
    assert res_neg_frac.exact_str == "-1/3"
    assert res_neg_frac.fraction == (-1, 3)

    # Square roots: sqrt(12) = 2*sqrt(3)
    res_sqrt = eval_math("sqrt(12)", calc)
    assert res_sqrt.exact_str == "2*sqrt(3)"
    assert math.isclose(res_sqrt.numeric, math.sqrt(12))

    # Cube roots: root(54, 3) = 3*root(2, 3)
    res_cbrt = eval_math("root(54, 3)", calc)
    assert res_cbrt.exact_str == "3*root(2, 3)"
    assert math.isclose(res_cbrt.numeric, 54 ** (1.0 / 3.0))

# =====================================================================
# 3. MATH CALCULATOR: NUMPY VECTORS & MATRICES
# =====================================================================

def test_numpy_vectors_and_matrices():
    calc = MathCalculator()

    assert eval_basic("dot(vec(1, 2, 3), vec(4, 5, 6))", calc) == 32.0
    assert eval_basic("norm(vec(3, 4))", calc) == 5.0

    cross_res = eval_math("cross(vec(1, 0, 0), vec(0, 1, 0))", calc)
    assert cross_res.is_matrix is True
    assert np.allclose(cross_res.numeric, np.array([0.0, 0.0, 1.0]))

    # Determinant & linear system solve: 2x + y = 5, x + 3y = 10 -> x = 1, y = 3
    assert math.isclose(eval_basic("det(mat([[2, 1], [1, 3]]))", calc), 5.0)
    sol = eval_math("solve(mat([[2, 1], [1, 3]]), vec(5, 10))", calc)
    assert np.allclose(sol.numeric, np.array([1.0, 3.0]))
