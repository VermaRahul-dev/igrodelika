import pytest

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.api_schema import ApiDefinition, ApiImpl
from syntax.ast.nodes import (
    AccessNode,
    CallNode,
    LiteralNode,
    ModuleNode,
    StatementNode,
    StatementType,
    VariableNode,
)
from syntax.ast.normalizer import AstNormalizer
from syntax.codegen import generate_code
from syntax.parsers.indented_parser import IndentedParser  

STR_DOMAIN_YAML = """
methods:
  find:
    params:
      - name: s
        type: String
      - name: sub
        type: String
    returns: Int
  upper:
    params:
      - name: s
        type: String
    returns: String
"""

STR_IMPLS_YAML = """
impls:
  - domain: str
    lang: python
    profile: default
    methods:
      find:
        match:
          names: [find]
          form: METHOD
          receiver_param: s
        emit:
          callee: find
          form: METHOD
          receiver_param: s
      upper:
        match:
          names: [upper]
          form: METHOD
          receiver_param: s
        emit:
          callee: upper
          form: METHOD
          receiver_param: s

  - domain: str
    lang: javascript
    profile: default
    methods:
      find:
        match:
          names: [indexOf]
          form: METHOD
          receiver_param: s
        emit:
          callee: indexOf
          form: METHOD
          receiver_param: s
      upper:
        match:
          names: [toUpperCase]
          form: METHOD
          receiver_param: s
        emit:
          callee: toUpperCase
          form: METHOD
          receiver_param: s

  - domain: str
    lang: kotlin
    profile: default
    methods:
      find:
        match:
          names: [indexOf]
          form: METHOD
          receiver_param: s
        emit:
          callee: indexOf
          form: METHOD
          receiver_param: s
      upper:
        match:
          names: [uppercase]
          form: METHOD
          receiver_param: s
        emit:
          callee: uppercase
          form: METHOD
          receiver_param: s
"""

def _load_registry_from_yaml() -> ApiRegistry:
    reg = ApiRegistry(use_builtins=False)
    defn_data = IndentedParser.parse(STR_DOMAIN_YAML)
    reg.register_definition(ApiDefinition.from_dict("str", defn_data))

    impls_data = IndentedParser.parse(STR_IMPLS_YAML)["impls"]
    for impl_data in impls_data:
        reg.register_impl(ApiImpl.from_dict(impl_data), validate=True)
    return reg

def test_yaml_loaded_contracts_normalize_and_emit():
    reg = _load_registry_from_yaml()

    # JS: text.indexOf("abc") -> str.find(text, "abc")
    js_call = CallNode(
        callee=AccessNode(object=VariableNode(name="text"), property="indexOf"),
        arguments=[LiteralNode(value="abc", raw_type="string")],
    )
    # JS: text.toUpperCase() -> str.upper(text)
    js_upper = CallNode(
        callee=AccessNode(object=VariableNode(name="text"), property="toUpperCase"),
        arguments=[],
    )

    mod = ModuleNode(
        global_body=[
            StatementNode(type=StatementType.EXPR, value=js_call),
            StatementNode(type=StatementType.EXPR, value=js_upper),
        ]
    )
    norm = AstNormalizer(api_registry=reg, source_lang="javascript").normalize(mod)

    # Check canonical UAST
    c1 = norm.global_body[0].value
    assert isinstance(c1, CallNode)
    assert c1.callee.object.name == "str"
    assert c1.callee.property == "find"
    assert [a.name if isinstance(a, VariableNode) else a.value for a in c1.arguments] == ["text", "abc"]

    # Emit to Python & Kotlin
    py_out = generate_code(norm, "python", api_registry=reg, normalize=False)
    assert 'text.find("abc")' in py_out
    assert "text.upper()" in py_out

    kt_out = generate_code(norm, "kotlin", api_registry=reg, normalize=False)
    assert 'text.indexOf("abc")' in kt_out
    assert "text.uppercase()" in kt_out

def test_yaml_validation_catches_invalid_param_and_enum():
    reg = _load_registry_from_yaml()

    # Typo in receiver_param (`wrong_param` instead of `s`)
    bad_param_yaml = """
domain: str
lang: java
methods:
  upper:
    match:
      names: [toUpperCase]
      form: METHOD
      receiver_param: wrong_param
    emit:
      callee: toUpperCase
      form: METHOD
"""
    with pytest.raises(ValueError, match="Unknown param 'wrong_param'"):
        reg.register_impl(ApiImpl.from_dict(IndentedParser.parse(bad_param_yaml)), validate=True)

    # Invalid CallForm enum
    bad_enum_yaml = """
domain: str
lang: java
methods:
  upper:
    match:
      names: [toUpperCase]
      form: MAGIC_CALL
    emit:
      callee: toUpperCase
"""
    with pytest.raises(ValueError, match="Invalid form 'MAGIC_CALL'"):
        ApiImpl.from_dict(IndentedParser.parse(bad_enum_yaml))
