import pytest

from syntax.ast.nodes import (
    AccessLevel,
    ClassNode,
    ImportNode,
    MethodNode,
    ModuleNode,
    NewNode,
    PropertyNode,
    StatementNode,
    StatementType,
    UnaryOpNode,DictNode, ListNode
)
from syntax.lexer import Lexer
from syntax.parsers.code.js_parser import JsParser

def parse_js(code: str) -> ModuleNode:
    """Helper to tokenize and parse JavaScript code into a ModuleNode."""
    tokens = Lexer("js").tokenize(code)
    return JsParser(tokens, file_path="goblin_ai.js", source_text=code).parse()

# =====================================================================
# 1. ES6 IMPORTS & EXPORTS
# =====================================================================

def test_js_es6_imports():
    code = """
import Goblin from './goblin.js';
import { Enemy, Player as Hero } from './entities.js';
import * as MathUtils from 'math-lib';
"""
    mod = parse_js(code)
    assert mod.errors == []
    assert len(mod.imports) == 3

    imp1, imp2, imp3 = mod.imports
    assert isinstance(imp1, ImportNode)
    assert imp1.module == "./goblin.js" and imp1.alias == "Goblin" and imp1.is_local is True

    assert imp2.module == "./entities.js"
    assert imp2.items == ["Enemy", "Player as Hero"] and imp2.is_local is True

    assert imp3.module == "math-lib" and imp3.alias == "MathUtils" and imp3.is_local is False

# =====================================================================
# 2. CLASSES, PRIVATE FIELDS (#), CONSTRUCTOR & STATIC METHODS
# =====================================================================

def test_js_class_fields_and_methods():
    code = """
export class Goblin extends Enemy {
    static MAX_HP = 100;
    hp = 100;
    #rage = 0;

    constructor(startHp) {
        super(startHp);
        this.hp = startHp;
    }

    async attack(target, ...tags) {
        if (this.hp <= 0) {
            return false;
        }
        await target.hit(15);
        return true;
    }

    static spawn() {
        return new Goblin(150);
    }
}
"""
    mod = parse_js(code)
    assert mod.errors == []
    assert "Goblin" in mod.classes

    cls = mod.classes["Goblin"]
    assert isinstance(cls, ClassNode)
    assert [b.name for b in cls.base_types] == ["Enemy"]
    assert "export" in cls.specifiers

    # Properties: static MAX_HP, public hp, private #rage
    props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
    assert set(props.keys()) == {"MAX_HP", "hp", "rage"}

    assert props["MAX_HP"].is_static is True and props["MAX_HP"].is_class_level is True
    assert props["hp"].access == AccessLevel.PUBLIC and props["hp"].is_instance_level is True
    assert props["rage"].access == AccessLevel.PRIVATE and props["rage"].is_instance_level is True

    # Methods: constructor, async attack, static spawn
    methods = {m.name: m for m in cls.body if isinstance(m, MethodNode)}
    assert methods["constructor"].is_constructor is True

    attack_fn = methods["attack"]
    assert len(attack_fn.parameters) == 2
    assert attack_fn.parameters[1].name == "tags" and attack_fn.parameters[1].is_vararg is True

    spawn_fn = methods["spawn"]
    assert spawn_fn.is_static is True
    ret_stmt = spawn_fn.body[0]
    assert isinstance(ret_stmt, StatementNode) and isinstance(ret_stmt.value, NewNode)

# =====================================================================
# 3. GLOBAL FUNCTIONS, LOOPS (FOR / FOR..OF) & UNARY OPERATORS
# =====================================================================

def test_js_functions_loops_and_operators():
    code = """
const DEFAULT_SPEED = 5.5;

function updateSquad(enemies) {
    let aliveCount = 0;
    for (let i = 0; i < enemies.length; i++) {
        enemies[i].tick();
    }
    for (const e of enemies) {
        if (typeof e !== 'undefined') {
            aliveCount += 1;
        }
    }
    return aliveCount;
}
"""
    mod = parse_js(code)
    assert mod.errors == []

    # Top-level const
    const_stmt = mod.global_body[0]
    assert isinstance(const_stmt, StatementNode) and const_stmt.type == StatementType.VAR_DECL
    assert const_stmt.target.is_mutable is False

    assert "updateSquad" in mod.global_functions
    fn = mod.global_functions["updateSquad"]
    assert fn.is_global is True

    c_for, for_of = fn.body[1], fn.body[2]
    assert isinstance(c_for, StatementNode) and c_for.type == StatementType.FOR
    assert isinstance(for_of, StatementNode) and for_of.type == StatementType.FOREACH

    # Check `typeof e` inside `for..of`
    if_stmt = for_of.body[0]
    assert isinstance(if_stmt, StatementNode) and isinstance(if_stmt.condition.left, UnaryOpNode)
    assert if_stmt.condition.left.op == "typeof"

# =====================================================================
# 4. ERROR RECOVERY
# =====================================================================

def test_js_error_recovery():
    code = """
class BrokenJS {
    badMethod(a, = 1) {
        let x = 1;
    }

    healthyMethod() {
        return 42;
    }
}
"""
    mod = parse_js(code)
    assert len(mod.errors) >= 1
    methods = {m.name: m for m in mod.classes["BrokenJS"].body if isinstance(m, MethodNode)}
    assert "healthyMethod" in methods

# =====================================================================
# 5. DESTRUCTURING & MULTI-VARIABLE DECLARATIONS
# =====================================================================

def test_js_destructuring_and_multi_decl():
    code = """
function setup(enemy) {
    const [x, y] = getPos();
    const { hp, speed: spd } = enemy;
    let a = 1, b = 2, c;
}
"""
    mod = parse_js(code)
    assert mod.errors == []

    fn = mod.global_functions["setup"]
    assert len(fn.body) == 3

    arr_stmt, obj_stmt, multi_stmt = fn.body

    # 1. Array destructuring: const [x, y] = getPos()
    assert isinstance(arr_stmt, StatementNode) and arr_stmt.type == StatementType.VAR_DECL
    assert isinstance(arr_stmt.target, ListNode)
    assert [el.name for el in arr_stmt.target.elements] == ["x", "y"]
    assert all(el.is_mutable is False for el in arr_stmt.target.elements)

    # 2. Object destructuring: const { hp, speed: spd } = enemy
    assert isinstance(obj_stmt, StatementNode) and obj_stmt.type == StatementType.VAR_DECL
    assert isinstance(obj_stmt.target, DictNode)
    assert [(k.name, v.name) for k, v in zip(obj_stmt.target.keys, obj_stmt.target.values)] == [
        ("hp", "hp"),
        ("speed", "spd"),
    ]
    # 3. Comma-separated declarations: let a = 1, b = 2, c
    assert isinstance(multi_stmt, StatementNode) and multi_stmt.type == StatementType.VAR_DECL
    assert len(multi_stmt.inits) == 3
    assert [sub.target.name for sub in multi_stmt.inits] == ["a", "b", "c"]
    assert all(sub.target.is_mutable is True for sub in multi_stmt.inits)
