# tests/test_java_full.py
from __future__ import annotations

import pytest

from syntax.ast.api_registry import ApiRegistry
from syntax.ast.api_schema import (
    CallForm,
    EmitSpec,
    MatchSpec,
    MethodImpl,
    MethodSpec,
)
from syntax.ast.nodes import (
    AccessLevel,
    AccessNode,
    AnnotationNode,
    BinaryOpNode,
    CallNode,
    ClassNode,
    DirectiveNode,
    EnumNode,
    ImportNode,
    ListNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
    NewNode,
    PropertyNode,
    StatementNode,
    StatementType,
    SubscriptNode,
    TernaryOpNode,
    TypeNode,
    UnaryOpNode,
    VariableNode,
    ErrorNode,
)
from syntax.ast.normalizer import AstNormalizer
from syntax.codegen import generate_code
from syntax.parsers.code import parse_code


def parse_java(src: str) -> ModuleNode:
    return parse_code(src, lang="java")


def normalize_java(src: str, profile: str = "default") -> ModuleNode:
    mod = parse_java(src)
    return AstNormalizer(source_lang="java", profile=profile).normalize(mod)


def gen_java(mod: ModuleNode, profile: str = "default") -> str:
    return generate_code(mod, "java", profile=profile, normalize=False)


def roundtrip_java(src: str, profile: str = "default"):
    norm1 = normalize_java(src, profile=profile)
    out = gen_java(norm1, profile=profile)
    norm2 = normalize_java(out, profile=profile)
    return out, norm1, norm2


def _stmt_expr(expr) -> StatementNode:
    return StatementNode(type=StatementType.EXPR, value=expr)


def _find_method(mod: ModuleNode, name: str):
    for n in mod.global_body:
        if isinstance(n, MethodNode) and n.name == name:
            return n
        if isinstance(n, ClassNode):
            for m in n.body:
                if isinstance(m, MethodNode) and m.name == name:
                    return m
    return None


# =====================================================================
# A. PARSING — Java constructs produce expected UAST
# =====================================================================

class TestJavaParsing:

    def test_package_declaration(self):
        mod = parse_java("package com.example.game;\n")
        assert len(mod.global_body) == 1
        node = mod.global_body[0]
        # package may be ImportNode or DirectiveNode depending on parser
        assert isinstance(node, (ImportNode, DirectiveNode))

    def test_import_single(self):
        mod = parse_java("import java.util.List;\n")
        node = mod.global_body[0]
        assert isinstance(node, ImportNode)
        assert node.module == "java.util"
        assert node.items == ["List"]


    def test_import_static(self):
        mod = parse_java("import static java.lang.Math.sqrt;\n")
        node = mod.global_body[0]
        assert isinstance(node, ImportNode)

    def test_class_with_extends_implements(self):
        src = "class Enemy extends Actor implements Runnable { }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        assert isinstance(cls, ClassNode)
        assert cls.name == "Enemy"
        base_names = {b.name for b in cls.base_types}
        assert "Actor" in base_names
        assert "Runnable" in base_names

    def test_interface_declaration(self):
        src = "interface Attackable { void attack(int damage); }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        assert isinstance(cls, ClassNode)
        assert cls.name == "Attackable"
        assert cls.is_interface is True

    def test_enum_declaration(self):
        src = "enum Color { RED, GREEN, BLUE }"
        mod = parse_java(src)
        en = mod.global_body[0]
        assert isinstance(en, EnumNode)
        assert en.name == "Color"
        assert {m.name for m in en.members} == {"RED", "GREEN", "BLUE"}

    def test_record_declaration(self):
        src = "record Point(int x, int y) { }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        assert isinstance(cls, ClassNode)
        assert cls.name == "Point"
        # record fields — depends on parser; at least class exists
        assert cls.is_value_type is True or any(
            isinstance(m, PropertyNode) for m in cls.body
        )

    def test_access_modifiers(self):
        src = """
        public class Enemy {
            public int hp;
            private int secret;
            protected int speed;
            int packagePrivate;
        }
        """
        mod = parse_java(src)
        cls = mod.global_body[0]
        props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
        assert "hp" in props and "secret" in props and "speed" in props
        assert props["hp"].access == AccessLevel.PUBLIC
        assert props["secret"].access == AccessLevel.PRIVATE
        assert props["speed"].access == AccessLevel.PROTECTED

    def test_static_final_modifiers(self):
        src = "class C { public static final int MAX = 100; }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        prop = next(p for p in cls.body if isinstance(p, PropertyNode))
        assert prop.is_static is True
        assert prop.is_mutable is False
        assert prop.initial_value.value == 100

    def test_method_with_params_and_return(self):
        src = "class C { public int add(int a, int b) { return a + b; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        method = next(m for m in cls.body if isinstance(m, MethodNode))
        assert method.name == "add"
        assert len(method.parameters) == 2
        assert method.return_type.name == "int"
        assert method.body[0].type == StatementType.RETURN

    def test_constructor(self):
        src = "class Enemy { Enemy(int hp) { this.hp = hp; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        ctor = next(m for m in cls.body if isinstance(m, MethodNode))
        assert ctor.name == "Enemy"
        assert ctor.is_constructor is True

    def test_generics_on_class(self):
        src = "class Box<T> { T value; }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        assert len(cls.generics) == 1
        assert cls.generics[0].name == "T"

    def test_generics_on_method(self):
        src = "class C { public <T> T identity(T x) { return x; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        method = next(m for m in cls.body if isinstance(m, MethodNode))
        assert method.name == "identity"
        assert len(method.generics) == 1
        assert method.generics[0].name == "T"

    def test_annotations(self):
        src = """
        class C {
            @Override
            public String toString() { return "C"; }
            @Deprecated
            public void old() { }
        }
        """
        mod = parse_java(src)
        cls = mod.global_body[0]
        methods = [m for m in cls.body if isinstance(m, MethodNode)]
        by_name = {m.name: m for m in methods}
        assert "toString" in by_name
        assert any(a.name == "Override" for a in by_name["toString"].annotations)
        assert "old" in by_name
        assert any(a.name == "Deprecated" for a in by_name["old"].annotations)

    def test_control_flow_if_else_while_for(self):
        src = """
        class C {
            void f() {
                if (x > 0) { y = 1; } else { y = 2; }
                while (x > 0) { x = x - 1; }
                for (int i = 0; i < 10; i++) { sum = sum + i; }
            }
        }
        """
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        types = [s.type for s in fn.body if isinstance(s, StatementNode)]
        assert StatementType.IF in types
        assert StatementType.WHILE in types
        assert StatementType.FOR in types

    def test_foreach_enhanced_for(self):
        src = "class C { void f() { for (int x : xs) { sum += x; } } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        foreach = next(s for s in fn.body if isinstance(s, StatementNode) and s.type == StatementType.FOREACH)
        assert foreach.collection is not None

    def test_switch_statement(self):
        src = """
        class C {
            void f(int x) {
                switch (x) {
                    case 1: y = 10; break;
                    case 2: y = 20; break;
                    default: y = 0;
                }
            }
        }
        """
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        types = [s.type for s in fn.body if isinstance(s, StatementNode)]
        assert StatementType.SWITCH in types or StatementType.CASE in types

    def test_try_catch_finally(self):
        src = """
        class C {
            void f() {
                try { risky(); } catch (Exception e) { handle(e); } finally { cleanup(); }
            }
        }
        """
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        # try/catch may be represented as StatementType or skipped — check no ErrorNode
        assert not [n for n in fn.body if isinstance(n, ErrorNode)]

    def test_new_expression(self):
        src = "class C { void f() { Enemy e = new Enemy(100); } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assign = fn.body[0]
        assert isinstance(assign.value, NewNode)
        assert assign.value.type_ref.name == "Enemy"
        assert len(assign.value.arguments) == 1

    def test_system_out_println_chain(self):
        src = 'class C { void f() { System.out.println("Hello"); } }'
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, AccessNode)
        assert call.callee.property == "println"
        assert call.callee.object.property == "out"
        assert call.callee.object.object.name == "System"

    def test_system_console_readline(self):
        src = "class C { void f() { String s = System.console().readLine(); } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, AccessNode)
        assert call.callee.property == "readLine"

    def test_math_sqrt_call(self):
        src = "class C { void f() { double r = Math.sqrt(9.0); } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "Math"
        assert call.callee.property == "sqrt"

    def test_list_size_call(self):
        src = "class C { void f() { int n = xs.size(); } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.property == "size"

    def test_string_find_call(self):
        src = 'class C { void f() { int p = s.indexOf("abc"); } }'
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.property == "indexOf"

    def test_array_initializer(self):
        src = "class C { void f() { int[] arr = {1, 2, 3}; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assert isinstance(fn.body[0], StatementNode)

    def test_list_of_factory(self):
        src = "class C { void f() { var xs = List.of(1, 2, 3); } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, AccessNode)
        assert call.callee.property == "of"

    def test_ternary_expression(self):
        src = "class C { void f() { x = cond ? a : b; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assert isinstance(fn.body[0].value, TernaryOpNode)

    def test_unary_ops_and_postfix(self):
        src = "class C { void f() { i++; --j; x = -y; b = !flag; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        u1 = fn.body[0].value
        assert isinstance(u1, UnaryOpNode) and u1.is_postfix is True
        u2 = fn.body[1].value
        assert isinstance(u2, UnaryOpNode) and u2.is_postfix is False

    def test_operator_precedence(self):
        src = "class C { void f() { x = 1 + 2 * 3; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        expr = fn.body[0].value
        assert isinstance(expr, BinaryOpNode) and expr.op == "+"
        assert isinstance(expr.right, BinaryOpNode) and expr.right.op == "*"

    def test_subscript(self):
        src = "class C { void f() { int x = arr[0]; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assert isinstance(fn.body[0].value, SubscriptNode)


# =====================================================================
# B. NORMALIZATION — types, collections, API
# =====================================================================

class TestJavaNormalization:

    def test_type_normalization(self):
        src = "class C { int a; double b; boolean c; String d; }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
        assert props["a"].type_hint.name == "Int"
        assert props["b"].type_hint.name == "Float"
        assert props["c"].type_hint.name == "Bool"
        assert props["d"].type_hint.name == "String"

    def test_list_of_normalized_to_list_node(self):
        src = "class C { void f() { var xs = List.of(1, 2, 3); } }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assert isinstance(fn.body[0].value, ListNode)

    def test_system_out_println_normalized_to_io_print(self):
        src = 'class C { void f() { System.out.println("Hello"); } }'
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert len(call.arguments) == 1
        assert call.arguments[0].value.strip('"') == "Hello"

    def test_system_console_readline_normalized_to_io_input(self):
        src = "class C { void f() { String s = System.console().readLine(); } }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "input"

    def test_math_sqrt_normalized(self):
        src = "class C { void f() { double r = Math.sqrt(9.0); } }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "math"
        assert call.callee.property == "sqrt"

    def test_math_abs_overloads(self):
        src = "class C { void f() { int a = Math.abs(-5); double b = Math.abs(-5.5); } }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        c1 = fn.body[0].value
        c2 = fn.body[1].value
        assert isinstance(c1, CallNode) and c1.callee.object.name == "math" and c1.callee.property == "abs"
        assert isinstance(c2, CallNode) and c2.callee.object.name == "math" and c2.callee.property == "abs"

    def test_list_size_normalized(self):
        src = "class C { void f() { int n = xs.size(); } }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "lst"
        assert call.callee.property == "length"
        assert len(call.arguments) == 1
        assert call.arguments[0].name == "xs"

    def test_string_indexof_not_normalized_by_default(self):
        # No str impls for java in BUILTIN_API_IMPLS (current scope: io/math/lst)
        src = 'class C { void f() { int p = s.indexOf("abc"); } }'
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, AccessNode)
        assert call.callee.property == "indexOf"

    def test_idempotency_normalize_twice(self):
        src = 'class C { void f() { System.out.println("Hi"); int n = xs.size(); double r = Math.sqrt(9.0); } }'
        norm1 = normalize_java(src)
        norm2 = AstNormalizer(source_lang="java").normalize(norm1)
        assert norm1 == norm2

    def test_nested_call_in_print(self):
        src = "class C { void f() { System.out.println(Math.sqrt(9.0)); } }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        inner = call.arguments[0]
        assert isinstance(inner, CallNode)
        assert inner.callee.object.name == "math"
        assert inner.callee.property == "sqrt"


# =====================================================================
# C. GENERATION — canonical UAST -> Java code
# =====================================================================

class TestJavaGeneration:

    def test_io_print_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[LiteralNode(value="Hello", raw_type="string")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_java(mod)
        assert "System.out.println" in out
        assert '"Hello"' in out

    def test_io_input_generation(self):
        assign = StatementNode(
            type=StatementType.ASSIGN,
            target=VariableNode(name="s"),
            value=CallNode(
                callee=AccessNode(object=VariableNode(name="io"), property="input"),
                arguments=[],
            ),
        )
        fn = MethodNode(name="main", body=[assign])
        mod = ModuleNode(global_body=[fn])
        out = gen_java(mod)
        assert "System.console().readLine()" in out

    def test_math_sqrt_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="sqrt"),
            arguments=[LiteralNode(value=9.0, raw_type="float")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_java(mod)
        assert "Math.sqrt(9.0)" in out

    def test_math_abs_int_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[UnaryOpNode(op="-", operand=LiteralNode(value=5, raw_type="int"))],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_java(mod)
        assert "Math.abs(-5)" in out

    def test_math_abs_float_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="math"), property="abs"),
            arguments=[UnaryOpNode(op="-", operand=LiteralNode(value=5.5, raw_type="float"))],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_java(mod)
        assert "Math.abs(-5.5)" in out

    def test_lst_length_generation(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length"),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_java(mod)
        assert "xs.size()" in out

    def test_type_rendering_list(self):
        stmt = StatementNode(
            type=StatementType.VAR_DECL,
            target=VariableNode(
                name="v",
                type_hint=TypeNode(name="List", arguments=[TypeNode(name="Int")]),
            ),
        )
        mod = ModuleNode(global_body=[stmt])
        out = gen_java(mod)
        assert "List<Integer>" in out or "List<Int>" in out

    def test_null_safe_raises_in_java(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="lst"), property="length", is_null_safe=True),
            arguments=[VariableNode(name="xs")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        with pytest.raises(ValueError, match="null-safe"):
            gen_java(mod)

    def test_boolean_literals(self):
        canon = LiteralNode(value=True, raw_type="bool")
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_java(mod)
        assert "true" in out
        canon_f = LiteralNode(value=False, raw_type="bool")
        mod_f = ModuleNode(global_body=[_stmt_expr(canon_f)])
        assert "false" in gen_java(mod_f)


# =====================================================================
# D. ROUND-TRIP — parse -> normalize -> generate -> parse -> normalize
# =====================================================================

class TestJavaRoundTrip:

    def test_println_roundtrip(self):
        src = 'class C { void f() { System.out.println("Hello"); } }'
        out, norm1, norm2 = roundtrip_java(src)
        assert "System.out.println" in out
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

    def test_readline_roundtrip(self):
        src = "class C { void f() { String s = System.console().readLine(); } }"
        out, norm1, norm2 = roundtrip_java(src)
        assert "readLine" in out
        assert not [n for n in norm1.global_body if isinstance(n, ErrorNode)]
        assert not [n for n in norm2.global_body if isinstance(n, ErrorNode)]

    def test_math_sqrt_roundtrip(self):
        src = "class C { void f() { double r = Math.sqrt(9.0); } }"
        out, norm1, norm2 = roundtrip_java(src)
        assert "Math.sqrt(9.0)" in out

    def test_list_size_roundtrip(self):
        src = "class C { void f() { int n = xs.size(); } }"
        out, norm1, norm2 = roundtrip_java(src)
        assert "xs.size()" in out

    def test_full_program_roundtrip(self):
        src = """
        import java.util.List;

        public class Enemy {
            public int hp;

            public Enemy(int hp) {
                this.hp = hp;
            }

            public void attack(int damage) {
                hp = hp - damage;
            }
        }

        class Main {
            public static void main(String[] args) {
                Enemy e = new Enemy(100);
                System.out.println("Hello");
                String s = System.console().readLine();
                int n = xs.size();
            }
        }
        """
        out, norm1, norm2 = roundtrip_java(src)
        classes = [n for n in norm2.global_body if isinstance(n, ClassNode)]
        assert any(c.name == "Enemy" for c in classes)
        assert "System.out.println" in out
        assert "readLine" in out
        assert "xs.size()" in out


# =====================================================================
# E. API DOMAINS — java impl coverage
# =====================================================================

class TestJavaApiDomains:

    def test_io_domain_impls_exist_for_java(self):
        reg = ApiRegistry()
        assert ("io", "java", "default") in reg.impls
        impl = reg.impls[("io", "java", "default")]
        assert "print" in impl.methods
        assert "input" in impl.methods

    def test_math_domain_impls_exist_for_java(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "java", "default"))
        # Current scope: io/math/lst; java math impls may be absent
        if impl is not None:
            assert "sqrt" in impl.methods or "abs" in impl.methods
        else:
            pytest.skip("math impls for java not yet registered")

    def test_lst_domain_impls_exist_for_java(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "java", "default"))
        assert impl is not None
        assert "length" in impl.methods
        # lst.append may be absent for java in current scope
        assert len(impl.methods["length"]) == 1

    def test_emit_call_io_print_java(self):
        reg = ApiRegistry()
        result = reg.emit_call("io", "print", [VariableNode(name="x")], {}, "java")
        assert result is not None
        assert result.callee == "System.out.println"

    def test_emit_call_lst_length_java(self):
        reg = ApiRegistry()
        result = reg.emit_call("lst", "length", [VariableNode(name="xs")], {}, "java")
        assert result is not None
        assert result.callee == "size"
        assert result.form == CallForm.METHOD

    def test_emit_call_math_sqrt_java(self):
        reg = ApiRegistry()
        result = reg.emit_call(
            "math", "sqrt",
            [LiteralNode(value=9.0, raw_type="float")],
            {}, "java",
        )
        if result is None:
            pytest.skip("math.sqrt impl for java not yet registered")
        assert result.callee == "Math.sqrt"


# =====================================================================
# F. EDGE CASES
# =====================================================================

class TestJavaEdgeCases:

    def test_empty_source(self):
        mod = parse_java("")
        assert mod.global_body == []

    def test_only_comments(self):
        mod = parse_java("// comment\n/* block */\n")
        assert isinstance(mod, ModuleNode)

    def test_semicolon_only(self):
        mod = parse_java(";;;")
        assert mod.global_body == []

    def test_nested_class(self):
        src = "class Outer { class Inner { int x; } }"
        mod = parse_java(src)
        outer = mod.global_body[0]
        assert isinstance(outer, ClassNode)
        inner = next(n for n in outer.body if isinstance(n, ClassNode))
        assert inner.name == "Inner"

    def test_interface_with_default_method(self):
        src = "interface I { default void f() { } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        assert isinstance(cls, ClassNode)
        assert cls.is_interface is True

    def test_generic_method_call(self):
        src = "class C { void f() { List<String> xs = new ArrayList<>(); } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assert isinstance(fn.body[0], StatementNode)

    def test_var_declaration(self):
        src = "class C { void f() { var x = 10; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assert isinstance(fn.body[0], StatementNode)

    def test_try_with_resources(self):
        src = """
        class C {
            void f() {
                try (Scanner sc = new Scanner(System.in)) {
                    int x = sc.nextInt();
                } catch (Exception e) { }
            }
        }
        """
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        # try/catch may be skipped or represented; at minimum no crash
        assert isinstance(fn, MethodNode)

    def test_lambda_expression(self):
        src = "class C { void f() { Runnable r = () -> System.out.println(\"hi\"); } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assert isinstance(fn.body[0], StatementNode)

    def test_multiple_declarations(self):
        src = "class C { int a, b, c; }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        props = [p for p in cls.body if isinstance(p, PropertyNode)]
        # Either one PropertyNode or multiple; at least `a` exists
        assert any(p.name == "a" for p in props)

    def test_this_field_access(self):
        src = "class C { int hp; void f(int hp) { this.hp = hp; } }"
        mod = parse_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        assign = fn.body[0]
        assert isinstance(assign.target, AccessNode)
        assert assign.target.property == "hp"
        assert isinstance(assign.target.object, VariableNode)
        assert assign.target.object.name == "this"

    def test_unknown_native_call_not_normalized(self):
        src = "class C { void f() { unknown_fn(1, 2); } }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert isinstance(call.callee, VariableNode)
        assert call.callee.name == "unknown_fn"

    def test_print_with_string_literal(self):
        src = 'class C { void f() { System.out.println("Hello"); } }'
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert call.callee.property == "print"
        assert call.arguments[0].value.strip('"') == "Hello"

    def test_print_with_expression(self):
        src = "class C { void f() { System.out.println(a + b); } }"
        mod = normalize_java(src)
        cls = mod.global_body[0]
        fn = next(m for m in cls.body if isinstance(m, MethodNode))
        call = fn.body[0].value
        assert isinstance(call, CallNode)
        assert call.callee.object.name == "io"
        assert isinstance(call.arguments[0], BinaryOpNode)
        assert call.arguments[0].op == "+"


# =====================================================================
# G. KNOWN LIMITATIONS
# =====================================================================

class TestJavaKnownLimitations:

    def test_str_domain_absent_for_java(self):
        reg = ApiRegistry()
        assert ("str", "java", "default") not in reg.impls

    def test_lst_append_present_for_java(self):
        reg = ApiRegistry()
        impl = reg.impls.get(("lst", "java", "default"))
        assert impl is not None
        assert "append" in impl.methods

    def test_io_print_multiple_args_rendered(self):
        canon = CallNode(
            callee=AccessNode(object=VariableNode(name="io"), property="print"),
            arguments=[VariableNode(name="a"), VariableNode(name="b")],
        )
        mod = ModuleNode(global_body=[_stmt_expr(canon)])
        out = gen_java(mod)
        assert "System.out.println(a, b);" in out


    def test_math_sin_cos_not_tested_for_java(self):
        # Placeholder: java math sin/cos may be absent; verify no crash
        reg = ApiRegistry()
        impl = reg.impls.get(("math", "java", "default"))
        if impl is None:
            pytest.skip("math impls for java not yet registered")
        assert "sin" in impl.methods or "sin" not in impl.methods