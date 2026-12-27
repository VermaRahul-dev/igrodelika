import pytest

from syntax.ast.nodes import (
    AccessLevel,
    ClassNode,
    EnumNode,
    ImportNode,
    MethodNode,
    ModuleNode,
    NewNode,
    PropertyNode,
    StatementNode,
    StatementType,
)
from syntax.lexer import Lexer
from syntax.parsers.code.java_parser import JavaParser

def parse_java(code: str) -> ModuleNode:
    """Helper to tokenize and parse Java code into a ModuleNode."""
    tokens = Lexer("java").tokenize(code)
    return JavaParser(tokens, file_path="GoblinAI.java", source_text=code).parse()

# =====================================================================
# 1. PACKAGE, IMPORTS & INTERFACES
# =====================================================================

def test_package_imports_and_interface():
    code = """
package com.igrodelika.ai;

import java.util.List;
import java.util.Map;
import com.igrodelika.core.*;

public interface Damageable {
    void takeDamage(int amount);
    boolean isAlive();
}
"""
    mod = parse_java(code)
    assert mod.errors == []

    assert len(mod.imports) == 4
    pkg, imp_list, imp_map, imp_star = mod.imports
    assert isinstance(pkg, ImportNode) and pkg.module == "com.igrodelika.ai" and pkg.alias == "package"
    assert imp_list.module == "java.util" and imp_list.items == ["List"]
    assert imp_star.module == "com.igrodelika.core" and imp_star.items == ["*"]

    assert "Damageable" in mod.classes
    iface = mod.classes["Damageable"]
    assert isinstance(iface, ClassNode)
    assert iface.is_interface is True
    methods = {m.name: m for m in iface.body if isinstance(m, MethodNode)}
    assert set(methods.keys()) == {"takeDamage", "isAlive"}
    assert methods["takeDamage"].body == []

# =====================================================================
# 2. CLASSES, GENERICS (>>), ANNOTATIONS, CONSTRUCTORS & FIELDS
# =====================================================================

def test_java_class_generics_and_members():
    code = """
@AITask(priority = 10)
public class Goblin<T extends Weapon> extends Enemy implements Damageable, Movable {
    public static final int MAX_HP = 100;
    private int hp = 100;
    private List<Map<String, T>> inventory;

    public Goblin(int startHp) {
        this.hp = startHp;
    }

    @Override
    public void takeDamage(int amount) throws IllegalArgumentException {
        if (amount < 0) {
            return;
        }
        this.hp -= amount;
    }

    public <U> U findComponent(Class<U> type, String... tags) {
        return null;
    }

    public static Goblin spawn() {
        return new Goblin(150);
    }
}
"""
    mod = parse_java(code)
    assert mod.errors == []
    assert "Goblin" in mod.classes

    cls = mod.classes["Goblin"]
    assert cls.is_interface is False
    assert [g.name for g in cls.generics] == ["T"]
    assert cls.generics[0].bound is not None and cls.generics[0].bound.name == "Weapon"
    assert [b.name for b in cls.base_types] == ["Enemy", "Damageable", "Movable"]
    assert len(cls.annotations) == 1 and cls.annotations[0].name == "AITask"

    # Properties: static final vs instance
    props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
    assert props["MAX_HP"].is_static is True
    assert props["MAX_HP"].is_class_level is True
    assert props["MAX_HP"].is_mutable is False

    assert props["hp"].access == AccessLevel.PRIVATE
    assert props["hp"].is_instance_level is True
    assert props["hp"].is_mutable is True

    # Nested generic List<Map<String, T>>
    inv_type = props["inventory"].type_hint
    assert inv_type is not None and inv_type.name == "List"
    assert inv_type.arguments[0].name == "Map"
    assert [a.name for a in inv_type.arguments[0].arguments] == ["String", "T"]

    # Methods
    methods = {m.name: m for m in cls.body if isinstance(m, MethodNode)}
    assert methods["Goblin"].is_constructor is True
    assert methods["takeDamage"].annotations[0].name == "Override"

    # Method-level generic <U> and varargs String...
    find_fn = methods["findComponent"]
    assert [g.name for g in find_fn.generics] == ["U"]
    assert len(find_fn.parameters) == 2
    assert find_fn.parameters[1].name == "tags" and find_fn.parameters[1].is_vararg is True

    # Static factory with `new`
    spawn_fn = methods["spawn"]
    assert spawn_fn.is_static is True
    ret_stmt = spawn_fn.body[0]
    assert isinstance(ret_stmt, StatementNode) and isinstance(ret_stmt.value, NewNode)

# =====================================================================
# 3. ENUMS & LOOPS (C-STYLE FOR & ENHANCED FOREACH)
# =====================================================================

def test_java_enum_and_loops():
    code = """
public enum AIState {
    IDLE(0),
    PATROL(1),
    ATTACK(2);

    private final int code;
}

class Squad {
    void updateAll(List<Enemy> enemies) {
        for (int i = 0; i < enemies.size(); i++) {
            enemies.get(i).tick();
        }
        for (Enemy e : enemies) {
            e.render();
        }
    }
}
"""
    mod = parse_java(code)
    assert mod.errors == []

    enums = [n for n in mod.global_body if isinstance(n, EnumNode)]
    assert len(enums) == 1
    assert enums[0].name == "AIState"
    assert [m.name for m in enums[0].members] == ["IDLE", "PATROL", "ATTACK"]
    assert isinstance(enums[0].members[0].initial_value, NewNode)

    squad = mod.classes["Squad"]
    update_fn = next(m for m in squad.body if isinstance(m, MethodNode) and m.name == "updateAll")
    assert len(update_fn.body) == 2

    c_for, foreach_loop = update_fn.body
    assert isinstance(c_for, StatementNode) and c_for.type == StatementType.FOR
    assert isinstance(c_for.target, StatementNode) and c_for.target.type == StatementType.VAR_DECL
    assert isinstance(foreach_loop, StatementNode) and foreach_loop.type == StatementType.FOREACH

# =====================================================================
# 4. ARRAYS & ERROR RECOVERY
# =====================================================================

def test_java_arrays_and_control_flow():
    code = """
class Grid {
    int[] rows;
    String[] labels = new String[10];

    int sum(int[] values) {
        int total = 0;
        int i = 0;
        while (i < values.length) {
            if (values[i] < 0) {
                i++;
                continue;
            }
            total += values[i];
            i++;
        }
        return total;
    }
}
"""
    mod = parse_java(code)
    assert mod.errors == []

    grid = mod.classes["Grid"]
    props = {p.name: p for p in grid.body if isinstance(p, PropertyNode)}
    assert props["rows"].type_hint.name == "int[]"
    assert props["labels"].type_hint.name == "String[]"

    sum_fn = next(m for m in grid.body if isinstance(m, MethodNode) and m.name == "sum")
    assert sum_fn.parameters[0].type_hint.name == "int[]"
    assert len(sum_fn.body) == 4  # total, i, while, return

def test_java_error_recovery():
    """Broken method syntax should record ErrorNode without losing the rest of the class."""
    code = """
public class BrokenAI {
    public void brokenMethod(int ) {
        int x = 1;
    }

    public int healthyMethod() {
        return 42;
    }
}
"""
    mod = parse_java(code)
    assert len(mod.errors) >= 1
    assert "BrokenAI" in mod.classes

    methods = {m.name: m for m in mod.classes["BrokenAI"].body if isinstance(m, MethodNode)}
    assert "healthyMethod" in methods


# =====================================================================
# 5. MULTI-VARIABLE & MULTI-FIELD DECLARATIONS
# =====================================================================

def test_java_multi_declarations():
    code = """
public class Vector3D {
    private float x = 1.0f, y = 2.0f, z;

    public void reset() {
        int a = 10, b = 20, c;
    }
}
"""
    mod = parse_java(code)
    assert mod.errors == []

    cls = mod.classes["Vector3D"]
    props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
    assert set(props.keys()) == {"x", "y", "z"}
    assert props["x"].type_hint.name == "float"
    assert props["y"].type_hint.name == "float"
    assert props["z"].type_hint.name == "float"
    assert props["z"].initial_value is None

    reset_fn = next(m for m in cls.body if isinstance(m, MethodNode) and m.name == "reset")
    assert len(reset_fn.body) == 1
    multi_decl = reset_fn.body[0]
    assert isinstance(multi_decl, StatementNode) and multi_decl.type == StatementType.VAR_DECL
    assert len(multi_decl.inits) == 3
    assert [sub.target.name for sub in multi_decl.inits] == ["a", "b", "c"]
