import pytest

from syntax.ast.nodes import (
    AccessLevel,
    AccessNode,
    ClassNode,
    EnumNode,
    ImportNode,
    MethodNode,
    ModuleNode,
    PropertyNode,
    RangeNode,
    StatementNode,
    StatementType,TupleNode
)
from syntax.lexer import Lexer
from syntax.parsers.code.kotlin_parser import KotlinParser

def parse_kt(code: str) -> ModuleNode:
    """Helper to tokenize and parse Kotlin code into a ModuleNode."""
    tokens = Lexer("kt").tokenize(code)
    return KotlinParser(tokens, file_path="GoblinAI.kt", source_text=code).parse()

# =====================================================================
# 1. PACKAGE, IMPORTS & SINGLETON OBJECT
# =====================================================================

def test_package_imports_and_object():
    code = """
package com.igrodelika.ai

import com.igrodelika.core.Entity
import com.igrodelika.math.Vector2 as Vec2

object GameRules {
    const val MAX_ENEMIES: Int = 50
    fun reset() {
        return
    }
}
"""
    mod = parse_kt(code)
    assert mod.errors == []

    assert len(mod.imports) == 3
    pkg, imp_ent, imp_vec = mod.imports
    assert isinstance(pkg, ImportNode) and pkg.module == "com.igrodelika.ai" and pkg.alias == "package"
    assert imp_ent.module == "com.igrodelika.core" and imp_ent.items == ["Entity"]
    assert imp_vec.module == "com.igrodelika.math" and imp_vec.items == ["Vector2"] and imp_vec.alias == "Vec2"

    assert "GameRules" in mod.classes
    obj = mod.classes["GameRules"]
    assert "singleton" in obj.specifiers

# =====================================================================
# 2. DATA CLASS, PRIMARY CONSTRUCTOR, COMPANION OBJECT & PROPERTIES
# =====================================================================

def test_data_class_primary_ctor_and_companion():
    code = """
@AITask(priority = 5)
data class Goblin(val id: Int, var hp: Int = 100, tag: String) : Enemy(hp), Damageable {
    var target: Enemy? = null

    companion object {
        const val DEFAULT_HP = 100

        fun spawn(id: Int): Goblin {
            return Goblin(id, DEFAULT_HP, "grunt")
        }
    }

    fun isAlive(): Boolean = hp > 0

    override fun takeDamage(amount: Int) {
        hp -= amount
    }
}
"""
    mod = parse_kt(code)
    assert mod.errors == []
    assert "Goblin" in mod.classes

    cls = mod.classes["Goblin"]
    assert isinstance(cls, ClassNode)
    assert cls.is_value_type is True
    assert cls.is_frozen is True
    assert [b.name for b in cls.base_types] == ["Enemy", "Damageable"]
    assert len(cls.annotations) == 1 and cls.annotations[0].name == "AITask"

    # Properties: `id`, `hp` from primary ctor + `target` from body + `DEFAULT_HP` from companion
    props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
    assert set(props.keys()) == {"id", "hp", "target", "DEFAULT_HP"}
    assert "tag" not in props  # `tag` had no val/var, so it's only a constructor param

    assert props["id"].is_mutable is False and props["id"].is_instance_level is True
    assert props["hp"].is_mutable is True
    assert props["target"].type_hint is not None and props["target"].type_hint.is_nullable is True
    assert props["DEFAULT_HP"].is_static is True and props["DEFAULT_HP"].is_class_level is True

    # Methods: primary ctor + `spawn` (flattened from companion) + `isAlive` + `takeDamage`
    methods = {m.name: m for m in cls.body if isinstance(m, MethodNode)}
    assert methods["Goblin"].is_constructor is True
    assert len(methods["Goblin"].parameters) == 3

    assert methods["spawn"].is_static is True
    assert methods["isAlive"].return_type is not None and methods["isAlive"].return_type.name == "Boolean"
    assert len(methods["isAlive"].body) == 1 and methods["isAlive"].body[0].type == StatementType.RETURN

# =====================================================================
# 3. EXTENSION FUNCTIONS, ENUMS, RANGES & NULL-SAFETY
# =====================================================================

def test_extensions_enums_ranges_and_null_safety():
    code = """
enum class AIState(val code: Int) {
    IDLE(0),
    PATROL(1),
    ATTACK(2)
}

fun Enemy.heal(amount: Int) {
    for (i in 1..amount) {
        this.hp += 1
    }
    val dmg = this.weapon?.damage
}
"""
    mod = parse_kt(code)
    assert mod.errors == []

    enums = [n for n in mod.global_body if isinstance(n, EnumNode)]
    assert len(enums) == 1
    assert enums[0].name == "AIState"
    assert [m.name for m in enums[0].members] == ["IDLE", "PATROL", "ATTACK"]

    # Extension function `Enemy.heal`
    assert "heal" in mod.global_functions
    heal_fn = mod.global_functions["heal"]
    assert heal_fn.first_param_is_this is True
    assert heal_fn.parameters[0].name == "this"
    assert heal_fn.parameters[0].type_hint is not None and heal_fn.parameters[0].type_hint.name == "Enemy"
    assert heal_fn.parameters[1].name == "amount"

    # Foreach with RangeNode `1..amount`
    for_stmt = heal_fn.body[0]
    assert isinstance(for_stmt, StatementNode) and for_stmt.type == StatementType.FOREACH
    assert isinstance(for_stmt.collection, RangeNode) and for_stmt.collection.operator == ".."

    # Safe call `this.weapon?.damage`
    val_stmt = heal_fn.body[1]
    assert isinstance(val_stmt, StatementNode) and isinstance(val_stmt.value, AccessNode)
    assert val_stmt.value.is_null_safe is True

# =====================================================================
# 4. ERROR RECOVERY
# =====================================================================

def test_kotlin_error_recovery():
    code = """
class BrokenKotlin {
    fun badFunc(x: ) {
        val a = 1
    }

    fun goodFunc(): Int {
        return 7
    }
}
"""
    mod = parse_kt(code)
    assert len(mod.errors) >= 1
    methods = {m.name: m for m in mod.classes["BrokenKotlin"].body if isinstance(m, MethodNode)}
    assert "goodFunc" in methods


# =====================================================================
# 5. DESTRUCTURING DECLARATIONS
# =====================================================================

def test_kotlin_destructuring():
    code = """
fun updatePosition() {
    val (x, y) = getPos()
    var (hp: Int, speed: Float) = getStats()
}
"""
    mod = parse_kt(code)
    assert mod.errors == []

    fn = mod.global_functions["updatePosition"]
    assert len(fn.body) == 2

    stmt1, stmt2 = fn.body
    assert isinstance(stmt1, StatementNode) and stmt1.type == StatementType.VAR_DECL
    assert isinstance(stmt1.target, TupleNode)
    assert [el.name for el in stmt1.target.elements] == ["x", "y"]
    assert all(el.is_mutable is False for el in stmt1.target.elements)

    assert isinstance(stmt2, StatementNode) and stmt2.type == StatementType.VAR_DECL
    assert isinstance(stmt2.target, TupleNode)
    assert [el.name for el in stmt2.target.elements] == ["hp", "speed"]
    assert stmt2.target.elements[0].type_hint.name == "Int"
    assert stmt2.target.elements[1].type_hint.name == "Float"
    assert all(el.is_mutable is True for el in stmt2.target.elements)

