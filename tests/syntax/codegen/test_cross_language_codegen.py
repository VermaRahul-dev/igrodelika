from dataclasses import dataclass
import pytest

from syntax import parse_code
from syntax.codegen import generate_code

ALL_8_LANGUAGES = [
    "python",
    "cpp",
    "java",
    "kotlin",
    "swift",
    "javascript",
    "basic",
    "pascal",
]

PYTHON_FIB_SOURCE = """
def fib(n: int) -> int:
    if n <= 1:
        return n
    a: int = 0
    b: int = 1
    i: int = 2
    while i <= n:
        temp: int = a + b
        a = b
        b = temp
        i += 1
    return b
"""

FIB_SOURCES_BY_LANG = {
    "python": PYTHON_FIB_SOURCE,
    "cpp": """
int fib(int n) {
    if (n <= 1) { return n; }
    int a = 0;
    int b = 1;
    int i = 2;
    while (i <= n) {
        int temp = a + b;
        a = b;
        b = temp;
        i += 1;
    }
    return b;
}
""",
    "java": """
public static int fib(int n) {
    if (n <= 1) { return n; }
    int a = 0;
    int b = 1;
    int i = 2;
    while (i <= n) {
        int temp = a + b;
        a = b;
        b = temp;
        i += 1;
    }
    return b;
}
""",
    "kotlin": """
fun fib(n: Int): Int {
    if (n <= 1) { return n }
    var a: Int = 0
    var b: Int = 1
    var i: Int = 2
    while (i <= n) {
        val temp: Int = a + b
        a = b
        b = temp
        i += 1
    }
    return b
}
""",
    "swift": """
func fib(_ n: Int) -> Int {
    if n <= 1 { return n }
    var a: Int = 0
    var b: Int = 1
    var i: Int = 2
    while i <= n {
        let temp: Int = a + b
        a = b
        b = temp
        i += 1
    }
    return b
}
""",
    "javascript": """
function fib(n) {
    if (n <= 1) { return n; }
    let a = 0;
    let b = 1;
    let i = 2;
    while (i <= n) {
        const temp = a + b;
        a = b;
        b = temp;
        i += 1;
    }
    return b;
}
""",
    "basic": """
FUNCTION fib(n AS INTEGER) AS INTEGER
    IF n <= 1 THEN
        fib = n
        EXIT FUNCTION
    END IF
    DIM a AS INTEGER = 0
    DIM b AS INTEGER = 1
    DIM i AS INTEGER = 2
    WHILE i <= n
        DIM temp AS INTEGER = a + b
        a = b
        b = temp
        i = i + 1
    WEND
    fib = b
END FUNCTION
""",
    "pascal": """
function fib(n: Integer): Integer;
var
  a, b, i, temp: Integer;
begin
  if n <= 1 then
    Exit(n);
  a := 0;
  b := 1;
  i := 2;
  while i <= n do
  begin
    temp := a + b;
    a := b;
    b := temp;
    i := i + 1;
  end;
  Result := b;
end;
""",
}

# =====================================================================
# 1. TRANSLATE PYTHON FIBONACCI -> ALL 8 LANGUAGES & ROUND-TRIP PARSE
# =====================================================================

@pytest.mark.parametrize("target_lang", ALL_8_LANGUAGES)
def test_translate_fibonacci_to_all_8_languages(target_lang: str):
    py_ast = parse_code(PYTHON_FIB_SOURCE, "python")
    assert py_ast.errors == []

    generated_code = generate_code(py_ast, target_lang)
    assert "fib" in generated_code

    # Verify the generated code in `target_lang` parses back cleanly with zero syntax errors
    reparsed = parse_code(generated_code, target_lang)
    assert reparsed.errors == [], f"Syntax errors in generated {target_lang}:\n{generated_code}\n{reparsed.errors}"
    assert "fib" in reparsed.global_functions

# =====================================================================
# 2. COMPILE ALL 8 LANGUAGES -> PYTHON & EXECUTE `fib(10) == 55`
# =====================================================================

@pytest.mark.parametrize("source_lang", ALL_8_LANGUAGES)
def test_execute_compiled_fibonacci_from_all_languages(source_lang: str):
    src = FIB_SOURCES_BY_LANG[source_lang]
    ast_mod = parse_code(src, source_lang)
    assert ast_mod.errors == [], f"Parse errors in {source_lang}: {ast_mod.errors}"

    compiled_py = generate_code(ast_mod, "python")
    namespace: dict = {}
    exec(compiled_py, namespace)

    assert "fib" in namespace
    assert namespace["fib"](0) == 0
    assert namespace["fib"](1) == 1
    assert namespace["fib"](10) == 55

# =====================================================================
# 3. API PROFILE SWITCHING (`default` -> `numpy`)
# =====================================================================

def test_codegen_api_profile_switching():
    kt_code = """
fun calcLen(x: Double, y: Double): Double {
    val coords = listOf(x, y)
    return kotlin.math.sqrt(x * x + y * y)
}
"""
    mod = parse_code(kt_code, "kotlin")

    py_default = generate_code(mod, "python", profile=None)
    assert "import math" in py_default
    assert "math.sqrt(" in py_default
    assert "[x, y]" in py_default

    py_numpy = generate_code(mod, "python", profile="numpy")
    assert "import numpy as np" in py_numpy
    assert "np.sqrt(" in py_numpy
    assert "np.array([x, y])" in py_numpy

    # Execute the NumPy-compiled function
    ns: dict = {}
    exec(py_numpy, ns)
    assert ns["calcLen"](3.0, 4.0) == 5.0

# =====================================================================
# 4. GAME ENGINE AI SCRIPT WITH LIVE ENTITY CONTEXT
# =====================================================================

@dataclass
class DummyGoblin:
    x: int
    hp: int
    attacked: bool = False

    def attack(self) -> None:
        self.attacked = True

def test_ai_script_mutating_game_entity():
    # AI behavior written in Kotlin, compiled to Python, and executed against a live Goblin object
    ai_script = """
fun updateAI(goblin: Any, playerX: Int) {
    if (goblin.hp < 20) {
        goblin.x -= 1
    } else if (goblin.x < playerX) {
        goblin.x += 1
    } else {
        goblin.attack()
    }
}
"""
    mod = parse_code(ai_script, "kotlin")
    assert mod.errors == []

    compiled_py = generate_code(mod, "python")
    engine_ctx: dict = {}
    exec(compiled_py, engine_ctx)

    goblin = DummyGoblin(x=5, hp=100)
    engine_ctx["updateAI"](goblin, 6)
    assert goblin.x == 6
    assert goblin.attacked is False

    engine_ctx["updateAI"](goblin, 6)
    assert goblin.attacked is True
