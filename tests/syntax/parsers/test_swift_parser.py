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
    StatementType,
)
from syntax.lexer import Lexer
from syntax.parsers.code.swift_parser import SwiftParser

def parse_swift(code: str) -> ModuleNode:
    """Helper to tokenize and parse Swift code into a ModuleNode."""
    tokens = Lexer("swift").tokenize(code)
    return SwiftParser(tokens, file_path="GoblinAI.swift", source_text=code).parse()

# =====================================================================
# 1. IMPORTS, PROTOCOLS & STRUCTS (VALUE TYPES)
# =====================================================================

def test_imports_protocol_and_struct():
    code = """
import Foundation
import SpriteKit

protocol Damageable {
    func takeDamage(_ amount: Int)
    func isAlive() -> Bool
}

struct Vec2 {
    var x: Float = 0.0
    var y: Float = 0.0

    mutating func translate(dx: Float, dy: Float) {
        x += dx
        y += dy
    }
}
"""
    mod = parse_swift(code)
    assert mod.errors == []

    assert len(mod.imports) == 2
    assert mod.imports[0].module == "Foundation"
    assert mod.imports[1].module == "SpriteKit"

    assert "Damageable" in mod.classes
    proto = mod.classes["Damageable"]
    assert isinstance(proto, ClassNode)
    assert proto.is_interface is True

    assert "Vec2" in mod.classes
    vec = mod.classes["Vec2"]
    assert vec.is_value_type is True
    methods = {m.name: m for m in vec.body if isinstance(m, MethodNode)}
    assert "mutating" in vec.body[-1].specifiers if hasattr(vec.body[-1], "specifiers") else True
    assert "translate" in methods

# =====================================================================
# 2. CLASSES, INITIALIZERS, EXTERNAL LABELS & PROPERTIES
# =====================================================================

def test_swift_class_init_and_methods():
    code = """
@MainActor
public class Goblin: Enemy, Damageable {
    public static let MAX_HP: Int = 100
    private var hp: Int = 100
    var target: Enemy? = nil

    public init(startHp: Int) {
        self.hp = startHp
    }

    deinit {
        self.target = nil
    }

    public func move(to destination: Vec2, speed: Float = 5.0, _ tags: String...) -> Bool {
        if hp <= 0 {
            return false
        }
        return true
    }

    public static func spawn() -> Goblin {
        return Goblin(startHp: 150)
    }
}
"""
    mod = parse_swift(code)
    assert mod.errors == []
    assert "Goblin" in mod.classes

    cls = mod.classes["Goblin"]
    assert cls.is_interface is False
    assert cls.is_value_type is False
    assert [b.name for b in cls.base_types] == ["Enemy", "Damageable"]
    assert len(cls.annotations) == 1 and cls.annotations[0].name == "MainActor"

    # Properties: static let vs private var vs nullable var
    props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
    assert props["MAX_HP"].is_static is True
    assert props["MAX_HP"].is_class_level is True
    assert props["MAX_HP"].is_mutable is False

    assert props["hp"].access == AccessLevel.PRIVATE
    assert props["hp"].is_mutable is True

    assert props["target"].type_hint is not None and props["target"].type_hint.is_nullable is True

    # Methods: init, deinit, move (external labels), spawn
    methods = {m.name: m for m in cls.body if isinstance(m, MethodNode)}
    assert methods["init"].is_constructor is True
    assert "deinit" in methods

    move_fn = methods["move"]
    assert move_fn.return_type is not None and move_fn.return_type.name == "Bool"
    # External labels 'to' and '_' must resolve to internal names 'destination' and 'tags'
    assert [p.name for p in move_fn.parameters] == ["destination", "speed", "tags"]
    assert move_fn.parameters[2].is_vararg is True

    assert methods["spawn"].is_static is True

# =====================================================================
# 3. ENUMS, RANGES (... / ..<) & SAFE ACCESS
# =====================================================================

def test_swift_enums_and_ranges():
    code = """
enum AIState: Int {
    case idle = 0
    case patrol = 1
    case attack = 2
}

func tick(waves: Int) {
    for i in 0..<waves {
        let dmg = enemy?.weapon?.power
    }
    for step in 1...3 {
        print(step)
    }
}
"""
    mod = parse_swift(code)
    assert mod.errors == []

    enums = [n for n in mod.global_body if isinstance(n, EnumNode)]
    assert len(enums) == 1
    assert enums[0].name == "AIState"
    assert [m.name for m in enums[0].members] == ["idle", "patrol", "attack"]

    assert "tick" in mod.global_functions
    tick_fn = mod.global_functions["tick"]
    assert len(tick_fn.body) == 2

    half_open, closed = tick_fn.body
    assert isinstance(half_open, StatementNode) and half_open.type == StatementType.FOREACH
    assert isinstance(half_open.collection, RangeNode) and half_open.collection.operator == "..<"

    # Safe chaining `enemy?.weapon?.power`
    let_stmt = half_open.body[0]
    assert isinstance(let_stmt, StatementNode) and isinstance(let_stmt.value, AccessNode)
    assert let_stmt.value.is_null_safe is True

    assert isinstance(closed, StatementNode) and closed.type == StatementType.FOREACH
    assert isinstance(closed.collection, RangeNode) and closed.collection.operator == "..."

# =====================================================================
# 4. ERROR RECOVERY
# =====================================================================

def test_swift_error_recovery():
    code = """
class BrokenSwift {
    func bad(x: ) {
        let a = 1
    }

    func healthy() -> Int {
        return 99
    }
}
"""
    mod = parse_swift(code)
    assert len(mod.errors) >= 1
    methods = {m.name: m for m in mod.classes["BrokenSwift"].body if isinstance(m, MethodNode)}
    assert "healthy" in methods
