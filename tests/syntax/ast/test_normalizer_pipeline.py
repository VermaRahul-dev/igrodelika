import pytest

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.api_schema import (
    ApiDefinition,
    ApiImpl,
    CallForm,
    EmitSpec,
    MatchSpec,
    MethodImpl,
    MethodSpec,
    ParamSpec,
)
from syntax.ast.nodes import (
    AccessNode,
    BinaryOpNode,
    CallNode,
    DictNode,
    ListNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
    StatementNode,
    StatementType,
    TupleNode,
    TypeNode,
    VariableNode,
)
from syntax.ast.normalizer import AstNormalizer
from syntax.codegen import generate_code


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


# =====================================================================
# 1. TYPES, COLLECTIONS (LIST / DICT / TUPLE) & CONTROL FLOW
# =====================================================================

def test_types_collections_and_pascal_result():
    fn = MethodNode(
        name="foo",
        parameters=[
            VariableNode(name="a", type_hint=TypeNode(name="integer")),
            VariableNode(name="b", type_hint=TypeNode(name="std::string")),
        ],
        return_type=TypeNode(name="boolean"),
        body=[
            StatementNode(
                type=StatementType.ASSIGN,
                target=VariableNode(name="xs"),
                value=CallNode(
                    callee=VariableNode(name="listOf"),
                    arguments=[
                        LiteralNode(value=1, raw_type="int"),
                        LiteralNode(value=2, raw_type="int"),
                    ],
                ),
            ),
            StatementNode(
                type=StatementType.ASSIGN,
                target=VariableNode(name="d"),
                value=DictNode(
                    keys=[LiteralNode(value="k", raw_type="string")],
                    values=[
                        CallNode(
                            callee=AccessNode(object=VariableNode(name="Arrays"), property="asList"),
                            arguments=[LiteralNode(value=3, raw_type="int")],
                        )
                    ],
                ),
            ),
            StatementNode(
                type=StatementType.ASSIGN,
                target=VariableNode(name="t"),
                value=TupleNode(
                    elements=[
                        CallNode(
                            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
                            arguments=[LiteralNode(value=4.0, raw_type="float")],
                        ),
                        LiteralNode(value="ok", raw_type="string"),
                    ]
                ),
            ),
            StatementNode(
                type=StatementType.ASSIGN,
                target=VariableNode(name="Result"),
                value=LiteralNode(value=True, raw_type="bool"),
            ),
        ],
    )
    mod = ModuleNode(global_body=[fn])
    norm = AstNormalizer(source_lang="pascal").normalize(mod)
    norm_fn = norm.global_body[0]
    assert isinstance(norm_fn, MethodNode)

    # Canonical types
    assert norm_fn.parameters[0].type_hint.name == "Int"
    assert norm_fn.parameters[1].type_hint.name == "String"
    assert norm_fn.return_type.name == "Bool"

    # listOf -> ListNode
    assert isinstance(norm_fn.body[0].value, ListNode)
    assert len(norm_fn.body[0].value.elements) == 2

    # Arrays.asList inside DictNode -> ListNode
    dict_node = norm_fn.body[1].value
    assert isinstance(dict_node, DictNode)
    assert isinstance(dict_node.values[0], ListNode)

    # TupleNode preserved and inner call normalized
    tuple_node = norm_fn.body[2].value
    assert isinstance(tuple_node, TupleNode)
    inner_call = tuple_node.elements[0]
    assert isinstance(inner_call, CallNode)
    assert inner_call.callee.object.name == "math"
    assert inner_call.callee.property == "sqrt"

    # Result := true -> return true
    ret_stmt = norm_fn.body[3]
    assert ret_stmt.type == StatementType.RETURN
    assert ret_stmt.target is None


# =====================================================================
# 2. LIST LENGTH (`lst.length`) ACROSS 6 LANGUAGES + NULL-SAFETY
# =====================================================================

@pytest.mark.parametrize(
    "source_lang,native_expr",
    [
        ("python", CallNode(callee=VariableNode(name="len"), arguments=[VariableNode(name="xs")])),
        ("javascript", AccessNode(object=VariableNode(name="xs"), property="length")),
        ("kotlin", AccessNode(object=VariableNode(name="xs"), property="size")),
        ("kotlin", CallNode(callee=AccessNode(object=VariableNode(name="xs"), property="size"), arguments=[])),
        ("swift", AccessNode(object=VariableNode(name="xs"), property="count")),
        ("java", CallNode(callee=AccessNode(object=VariableNode(name="xs"), property="size"), arguments=[])),
        ("cpp", CallNode(callee=AccessNode(object=VariableNode(name="xs"), property="size"), arguments=[])),
    ],
)
def test_lst_length_roundtrip(source_lang, native_expr):
    mod = ModuleNode(global_body=[_stmt_expr(native_expr)])
    norm = AstNormalizer(source_lang=source_lang).normalize(mod)
    canon_call = norm.global_body[0].value

    assert isinstance(canon_call, CallNode)
    assert canon_call.callee.object.name == "lst"
    assert canon_call.callee.property == "length"
    assert len(canon_call.arguments) == 1
    assert canon_call.arguments[0].name == "xs"

    assert generate_code(norm, "python", normalize=False).strip() == "len(xs)"
    assert generate_code(norm, "javascript", normalize=False).strip() == "xs.length;"
    assert generate_code(norm, "kotlin", normalize=False).strip() == "xs.size"
    assert generate_code(norm, "swift", normalize=False).strip() == "xs.count"
    assert generate_code(norm, "java", normalize=False).strip() == "xs.size();"
    assert generate_code(norm, "cpp", normalize=False).strip() == "xs.size();"


def test_null_safe_property_preserved_and_guarded():
    kt_expr = AccessNode(object=VariableNode(name="xs"), property="size", is_null_safe=True)
    mod = ModuleNode(global_body=[_stmt_expr(kt_expr)])
    norm = AstNormalizer(source_lang="kotlin").normalize(mod)

    assert generate_code(norm, "swift", normalize=False).strip() == "xs?.count"
    with pytest.raises(ValueError, match="null-safe"):
        generate_code(norm, "java", normalize=False)

# =====================================================================
# 3. CONSOLE IO (`io.print`, `io.input`), C++ OPERATORS & STATEMENT LIFT
# =====================================================================

def test_cpp_cout_and_cin_operator_roundtrip():
    # std::cout << msg << std::endl;
    std_cout = AccessNode(object=VariableNode(name="std"), property="cout", sep="::")
    std_endl = AccessNode(object=VariableNode(name="std"), property="endl", sep="::")
    cout_chain = BinaryOpNode(
        left=BinaryOpNode(left=std_cout, op="<<", right=VariableNode(name="msg")),
        op="<<",
        right=std_endl,
    )

    # std::cin >> x;
    std_cin = AccessNode(object=VariableNode(name="std"), property="cin", sep="::")
    cin_chain = BinaryOpNode(left=std_cin, op=">>", right=VariableNode(name="x"))

    mod = ModuleNode(global_body=[_stmt_expr(cin_chain), _stmt_expr(cout_chain)])
    norm = AstNormalizer(source_lang="cpp").normalize(mod)

    # 1. `std::cin >> x` lifted to `x = io.input()`
    stmt_in = norm.global_body[0]
    assert stmt_in.type == StatementType.ASSIGN
    assert isinstance(stmt_in.target, VariableNode) and stmt_in.target.name == "x"
    assert isinstance(stmt_in.value, CallNode)
    assert stmt_in.value.callee.object.name == "io"
    assert stmt_in.value.callee.property == "input"
    assert stmt_in.value.arguments == []

    # 2. `std::cout << msg << std::endl` normalized to `io.print(msg)` (without std::endl!)
    stmt_out = norm.global_body[1]
    assert stmt_out.type == StatementType.EXPR
    assert isinstance(stmt_out.value, CallNode)
    assert stmt_out.value.callee.object.name == "io"
    assert stmt_out.value.callee.property == "print"
    assert len(stmt_out.value.arguments) == 1
    assert stmt_out.value.arguments[0].name == "msg"

    # 3. Emit to Python, BASIC, Pascal and back to C++
    py_code = generate_code(norm, "python", normalize=False)
    assert "x = input()" in py_code
    assert "print(msg)" in py_code

    bas_code = generate_code(norm, "basic", normalize=False)
    assert "INPUT x" in bas_code
    assert "PRINT msg" in bas_code

    pas_code = generate_code(norm, "pascal", normalize=False)
    assert "readln(x);" in pas_code
    assert "writeln(msg);" in pas_code

    cpp_code = generate_code(norm, "cpp", normalize=False)
    assert "#include <iostream>" in cpp_code
    assert "std::cin >> x;" in cpp_code
    assert "std::cout << msg << std::endl;" in cpp_code


def test_basic_input_with_prompt_and_pascal_readln_lift():
    # BASIC: INPUT "Name"; user_name
    basic_input = _stmt_expr(
        CallNode(
            callee=VariableNode(name="INPUT"),
            arguments=[
                LiteralNode(value="Name", raw_type="string"),
                VariableNode(name="user_name"),
            ],
        )
    )
    norm_bas = AstNormalizer(source_lang="basic").normalize(ModuleNode(global_body=[basic_input]))
    lifted = norm_bas.global_body[0]
    assert lifted.type == StatementType.ASSIGN
    assert lifted.target.name == "user_name"
    assert lifted.value.callee.property == "input"
    assert lifted.value.arguments[0].value == "Name"

    # Re-emit back to BASIC -> `INPUT "Name"; user_name`
    assert generate_code(norm_bas, "basic", normalize=False).strip() == 'INPUT "Name"; user_name'

    # Pascal: Readln(user_name);
    pas_readln = _stmt_expr(
        CallNode(callee=VariableNode(name="Readln"), arguments=[VariableNode(name="user_name")])
    )
    norm_pas = AstNormalizer(source_lang="pascal").normalize(ModuleNode(global_body=[pas_readln]))
    assert norm_pas.global_body[0].type == StatementType.ASSIGN
    assert norm_pas.global_body[0].target.name == "user_name"
    assert generate_code(norm_pas, "pascal", normalize=False).strip() == "readln(user_name);"


# =====================================================================
# 4. MATH FUNCTIONS, PROFILES, OVERLOADS, IDEMPOTENCY & COLLISIONS
# =====================================================================

def test_math_profiles_imports_and_overloads():
    # std::sqrt(9.0), std::abs(-5), std::abs(-5.5)
    sqrt_call = CallNode(
        callee=AccessNode(object=VariableNode(name="std"), property="sqrt", sep="::"),
        arguments=[LiteralNode(value=9.0, raw_type="float")],
    )
    abs_int = CallNode(
        callee=AccessNode(object=VariableNode(name="std"), property="abs", sep="::"),
        arguments=[LiteralNode(value=-5, raw_type="int")],
    )
    abs_float = CallNode(
        callee=AccessNode(object=VariableNode(name="std"), property="abs", sep="::"),
        arguments=[LiteralNode(value=-5.5, raw_type="float")],
    )

    mod = ModuleNode(global_body=[_stmt_expr(sqrt_call), _stmt_expr(abs_int), _stmt_expr(abs_float)])
    normalizer = AstNormalizer(source_lang="cpp")
    norm = normalizer.normalize(mod)
    assert "pass:api_match" in normalizer.last_diagnostics

    # Idempotency: normalizing again does not alter AST
    norm2 = normalizer.normalize(norm)
    assert norm2 == norm
    assert normalizer.last_diagnostics == []

    # Default Python profile -> `import math` + `math.sqrt(9.0)`
    py_default = generate_code(norm, "python", profile="default", normalize=False)
    assert "import math" in py_default
    assert "math.sqrt(9.0)" in py_default

    # Numpy Python profile -> `import numpy as np` + `np.sqrt(9.0)` + `np.abs(-5)`
    py_numpy = generate_code(norm, "python", profile="numpy", normalize=False)
    assert "import numpy as np" in py_numpy
    assert "np.sqrt(9.0)" in py_numpy
    assert "np.abs(-5)" in py_numpy

    # C++ overload discrimination: Int -> std::abs, Float -> std::fabs + `#include <cmath>`
    cpp_out = generate_code(norm, "cpp", normalize=False)
    assert "#include <cmath>" in cpp_out
    assert "std::sqrt(9.0);" in cpp_out
    assert "std::abs(-5);" in cpp_out
    assert "std::fabs(-5.5);" in cpp_out


def test_registry_collision_detection():
    reg = ApiRegistry(use_builtins=False)
    reg.register_definition(
        ApiDefinition(
            domain="demo",
            methods={
                "foo": [MethodSpec("foo", (ParamSpec("x"),))],
                "bar": [MethodSpec("bar", (ParamSpec("x"),))],
            },
        )
    )
    reg.register_impl(
        ApiImpl(
            domain="demo",
            lang="python",
            methods={
                "foo": [MethodImpl(MatchSpec(("clash_fn",), CallForm.FREE), EmitSpec("clash_fn"))],
                "bar": [MethodImpl(MatchSpec(("clash_fn",), CallForm.FREE), EmitSpec("clash_fn"))],
            },
        )
    )
    with pytest.raises(ValueError, match="Collision"):
        reg.match_call(
            CallNode(callee=VariableNode(name="clash_fn"), arguments=[VariableNode(name="x")]),
            lang="python",
        )
