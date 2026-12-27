import pytest

from syntax.ast.nodes import (
    AccessLevel,
    BinaryOpNode,
    ClassNode,
    CommentNode,
    ImportNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
    PropertyNode,
    StatementNode,
    StatementType,
)
from syntax.lexer import Lexer
from syntax.parsers.code.python_parser import PythonParser

def parse_py(code: str) -> ModuleNode:
    """Helper to tokenize and parse Python code into a ModuleNode."""
    tokens = Lexer("py").tokenize(code)
    return PythonParser(tokens, file_path="test_ai.py", source_text=code).parse()

# =====================================================================
# 1. IMPORTS & GLOBAL FUNCTIONS
# =====================================================================

def test_imports():
    code = """
import math as m
from game.entities import Enemy, Player as Hero
from .utils import helper
"""
    mod = parse_py(code)
    assert mod.errors == []
    assert len(mod.imports) == 3

    imp1, imp2, imp3 = mod.imports
    assert isinstance(imp1, ImportNode)
    assert imp1.module == "math" and imp1.alias == "m" and not imp1.is_local

    assert imp2.module == "game.entities"
    assert imp2.items == ["Enemy", "Player as Hero"]

    assert imp3.module == "utils"
    assert imp3.items == ["helper"]
    assert imp3.is_local is True

def test_global_function_with_types_and_docstring():
    code = '''
@ai_entry(priority=5)
def compute_damage(base: int, mult: float = 1.5, *tags: str) -> float:
    """Calculates final hit damage."""
    return base * mult
'''
    mod = parse_py(code)
    assert mod.errors == []
    assert "compute_damage" in mod.global_functions

    fn = mod.global_functions["compute_damage"]
    assert isinstance(fn, MethodNode)
    assert fn.is_global is True
    assert fn.is_instance_level is False
    assert fn.return_type is not None and fn.return_type.name == "float" and fn.return_type.is_primitive

    # Docstring extracted into CommentNode
    assert isinstance(fn.docstring, CommentNode)
    assert fn.docstring.text == "Calculates final hit damage."
    assert fn.docstring.is_doc is True

    # Decorator preserved
    assert len(fn.annotations) == 1
    assert fn.annotations[0].name == "ai_entry"

    # Parameters
    assert len(fn.parameters) == 3
    p_base, p_mult, p_tags = fn.parameters
    assert p_base.name == "base" and p_base.type_hint.name == "int"
    assert p_mult.name == "mult" and isinstance(p_mult.initial_value, LiteralNode)
    assert p_tags.name == "tags" and p_tags.is_vararg is True

# =====================================================================
# 2. CLASSES, PROPERTIES (STATIC VS INSTANCE) & METHODS
# =====================================================================

def test_class_properties_and_methods():
    code = '''
@dataclass
class Goblin(Enemy, Movable):
    """Basic melee AI enemy."""
    MAX_RAGE: int = 100
    faction = "horde"

    def __init__(self, hp: int):
        self.hp = hp
        self.target = None

    @staticmethod
    def get_race() -> str:
        return "Goblin"

    def _update_ai(self, dt: float):
        if self.hp <= 0:
            return
        self.hp -= 1
'''
    mod = parse_py(code)
    assert mod.errors == []
    assert "Goblin" in mod.classes

    cls = mod.classes["Goblin"]
    assert isinstance(cls, ClassNode)
    assert cls.is_frozen is True
    assert [b.name for b in cls.base_types] == ["Enemy", "Movable"]
    assert cls.docstring is not None and cls.docstring.text == "Basic melee AI enemy."

    # Check properties: 2 class-level + 2 promoted from __init__
    props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
    assert set(props.keys()) == {"MAX_RAGE", "faction", "hp", "target"}

    assert props["MAX_RAGE"].is_class_level is True
    assert props["MAX_RAGE"].is_instance_level is False
    assert props["MAX_RAGE"].type_hint.name == "int"

    assert props["hp"].is_class_level is False
    assert props["hp"].is_instance_level is True

    # Check methods
    methods = {m.name: m for m in cls.body if isinstance(m, MethodNode)}
    assert methods["__init__"].is_constructor is True
    assert methods["__init__"].first_param_is_this is True

    assert methods["get_race"].is_static is True
    assert methods["get_race"].is_instance_level is False

    assert methods["_update_ai"].access == AccessLevel.PROTECTED
    assert methods["_update_ai"].is_instance_level is True

# =====================================================================
# 3. CONTROL FLOW (IF / ELIF / ELSE, FOR, WHILE) & ERROR RECOVERY
# =====================================================================

def test_control_flow_statements():
    code = """
def decide(hp, enemies):
    if hp < 20:
        flee()
    elif hp < 50:
        defend()
    else:
        for e in enemies:
            attack(e)
    while hp > 0:
        hp -= 10
"""
    mod = parse_py(code)
    assert mod.errors == []
    fn = mod.global_functions["decide"]
    assert len(fn.body) == 2

    if_stmt, while_stmt = fn.body
    assert isinstance(if_stmt, StatementNode) and if_stmt.type == StatementType.IF
    assert isinstance(if_stmt.condition, BinaryOpNode) and if_stmt.condition.op == "<"

    # elif is nested inside else_body as another IF StatementNode
    assert len(if_stmt.else_body) == 1
    elif_stmt = if_stmt.else_body[0]
    assert isinstance(elif_stmt, StatementNode) and elif_stmt.type == StatementType.IF

    # else branch of elif contains the FOREACH loop
    assert len(elif_stmt.else_body) == 1
    for_stmt = elif_stmt.else_body[0]
    assert isinstance(for_stmt, StatementNode) and for_stmt.type == StatementType.FOREACH

    assert isinstance(while_stmt, StatementNode) and while_stmt.type == StatementType.WHILE

def test_error_recovery_does_not_crash():
    """Broken syntax in one function should record an ErrorNode and still parse the next function."""
    code = """
def broken(:
    x = 1

def valid_after_error():
    return 42
"""
    mod = parse_py(code)
    assert len(mod.errors) >= 1
    assert "valid_after_error" in mod.global_functions
