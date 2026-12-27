import pytest

from syntax.ast.nodes import (
    AccessLevel,
    ClassNode,
    DirectiveNode,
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
from syntax.parsers.code.cpp_parser import CppParser

def parse_cpp(code: str) -> ModuleNode:
    """Helper to tokenize and parse C++ code into a ModuleNode."""
    tokens = Lexer("cpp").tokenize(code)
    return CppParser(tokens, file_path="enemy_ai.cpp", source_text=code).parse()

# =====================================================================
# 1. DIRECTIVES, INCLUDES & SHADER HEADERS
# =====================================================================

def test_includes_and_shader_directives():
    code = """
#version 330 core
#pragma once
#include <vector>
#include "ai/behavior.h"
using namespace std;
"""
    mod = parse_cpp(code)
    assert mod.errors == []

    assert len(mod.directives) == 2
    assert mod.directives[0] == DirectiveNode(
        name="version", raw_args="330 core", line_number=2, col_offset=1, pos=1, pos_after=18
    )
    assert mod.directives[1].name == "pragma"
    assert mod.directives[1].raw_args == "once"

    assert len(mod.imports) == 3
    inc_sys, inc_loc, using_std = mod.imports
    assert isinstance(inc_sys, ImportNode) and inc_sys.module == "vector" and not inc_sys.is_local
    assert inc_loc.module == "ai/behavior.h" and inc_loc.is_local is True
    assert using_std.module == "std"

# =====================================================================
# 2. NESTED TEMPLATES (>>), POINTERS, REFERENCES & GLOBAL FUNCTIONS
# =====================================================================

def test_nested_templates_and_pointers():
    code = """
template <typename T, typename U>
std::vector<std::pair<T, U*>> merge_buffers(const std::vector<T>& first, int* count = nullptr) {
    return {};
}
"""
    mod = parse_cpp(code)
    assert mod.errors == []
    assert "merge_buffers" in mod.global_functions

    fn = mod.global_functions["merge_buffers"]
    assert isinstance(fn, MethodNode)
    assert fn.is_global is True
    assert [g.name for g in fn.generics] == ["T", "U"]

    # Check return type: std::vector<std::pair<T, U*>>
    ret = fn.return_type
    assert ret is not None and ret.name == "std::vector"
    assert len(ret.arguments) == 1

    pair_type = ret.arguments[0]
    assert pair_type.name == "std::pair"
    assert len(pair_type.arguments) == 2
    assert pair_type.arguments[0].name == "T"
    assert pair_type.arguments[1].name == "U" and pair_type.arguments[1].pointer_depth == 1

    # Check parameters: reference & pointer
    p1, p2 = fn.parameters
    assert p1.name == "first" and p1.type_hint.is_reference is True
    assert p2.name == "count" and p2.type_hint.pointer_depth == 1 and p2.initial_value is not None

# =====================================================================
# 3. CLASSES, ACCESS SPECIFIERS (PUBLIC/PRIVATE), CTORS & METHODS
# =====================================================================

def test_cpp_class_access_and_members():
    code = """
enum class AIState {
    IDLE = 0,
    CHASE = 1,
    ATTACK = 2
};

class Goblin : public Enemy {
private:
    int hp = 100;
    static int total_count;

public:
    Goblin(int start_hp) : hp(start_hp) {
        this->hp = start_hp;
    }

    void update(float dt) override {
        if (hp <= 0) {
            return;
        }
        hp -= 1;
    }

    static Goblin* spawn() {
        return new Goblin(150);
    }
};
"""
    mod = parse_cpp(code)
    assert mod.errors == []

    # Check EnumNode
    enums = [n for n in mod.global_body if isinstance(n, EnumNode)]
    assert len(enums) == 1
    assert enums[0].name == "AIState"
    assert [m.name for m in enums[0].members] == ["IDLE", "CHASE", "ATTACK"]

    # Check ClassNode
    assert "Goblin" in mod.classes
    cls = mod.classes["Goblin"]
    assert isinstance(cls, ClassNode)
    assert cls.is_value_type is False
    assert [b.name for b in cls.base_types] == ["Enemy"]

    props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
    assert props["hp"].access == AccessLevel.PRIVATE
    assert props["hp"].is_instance_level is True
    assert props["total_count"].access == AccessLevel.PRIVATE
    assert props["total_count"].is_static is True
    assert props["total_count"].is_class_level is True

    methods = {m.name: m for m in cls.body if isinstance(m, MethodNode)}
    assert methods["Goblin"].is_constructor is True
    assert methods["Goblin"].access == AccessLevel.PUBLIC

    assert methods["update"].access == AccessLevel.PUBLIC
    assert methods["update"].is_instance_level is True

    assert methods["spawn"].is_static is True
    ret_stmt = methods["spawn"].body[0]
    assert isinstance(ret_stmt, StatementNode) and isinstance(ret_stmt.value, NewNode)

# =====================================================================
# 4. LOOPS (C-STYLE FOR & RANGE-BASED FOR)
# =====================================================================

def test_cpp_loops():
    code = """
void tick_all(std::vector<Enemy*> enemies) {
    for (int i = 0; i < 10; i++) {
        enemies[i]->update(0.16f);
    }
    for (auto& e : enemies) {
        e->render();
    }
}
"""
    mod = parse_cpp(code)
    assert mod.errors == []
    fn = mod.global_functions["tick_all"]
    assert len(fn.body) == 2

    c_for, range_for = fn.body
    assert isinstance(c_for, StatementNode) and c_for.type == StatementType.FOR
    assert isinstance(c_for.target, StatementNode) and c_for.target.type == StatementType.VAR_DECL

    assert isinstance(range_for, StatementNode) and range_for.type == StatementType.FOREACH
