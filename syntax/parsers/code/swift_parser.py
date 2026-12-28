from __future__ import annotations

from typing import List, Optional

from syntax.ast.nodes import (
    AccessLevel,
    ASTNode,
    BaseExpression,
    ClassNode,
    EnumNode,
    ImportNode,
    MethodNode,
    PropertyNode,
    RangeNode,
    StatementNode,
    StatementType,
    TypeNode,
    VariableNode,BinaryOpNode, CallNode, DictNode, ListNode
)
from syntax.lexer.base_lexer import Token, TokenType
from syntax.parsers.code.base_code_parser import DeclPrefix, ParseError, Scope
from syntax.parsers.code.brace_code_parser import BraceCodeParser

SWIFT_PRIMITIVES = {"Int", "Float", "Double", "Bool", "String", "Character", "Void", "Any", "AnyObject"}

class SwiftParser(BraceCodeParser):
    """Parser for Swift source files producing canonical Igrodelika UAST."""

    PRIMITIVE_TYPES = BraceCodeParser.PRIMITIVE_TYPES | SWIFT_PRIMITIVES
    KEYWORD_ARG_SEP = (":",)

    def parse_top_level(self) -> Optional[ASTNode]:
        return self.parse_block_item()

    def parse_block_item(self) -> Optional[ASTNode]:
        # 1. Imports at module scope: `import Foundation`
        if self.current_scope == Scope.MODULE and self.check(TokenType.KEYWORD, "import"):
            return self._parse_import()

        # 2. Accumulate @Attributes and modifiers (public, private, internal, fileprivate, open, static, final, override)
        prefix = self.collect_prefix()
        if self.match(TokenType.KEYWORD, "mutating"):
            prefix.modifiers.append("mutating")
        tok = self.peek()

        # 3. Declarations: class, struct, protocol, extension, enum, func, init, deinit, let, var
        if tok.type == TokenType.KEYWORD:
            if tok.value in ("class", "struct", "protocol", "extension"):
                return self._parse_type_decl(prefix)
            if tok.value == "enum":
                return self._parse_enum(prefix)
            if tok.value == "func":
                return self._parse_function(prefix)
            if tok.value == "init" and self.current_scope == Scope.CLASS:
                return self._parse_init(prefix)
            if tok.value == "deinit" and self.current_scope == Scope.CLASS:
                return self._parse_deinit()
            if tok.value in ("let", "var"):
                return self._parse_let_or_var(prefix)

        # 4. Control flow statements (if, while, for, return, break, continue)
        if prefix.is_empty():
            ctrl = self.parse_common_statement()
            if ctrl is not None:
                return ctrl

        if not prefix.is_empty():
            raise ParseError(f"Unexpected modifiers {prefix.modifiers} before expression", tok)

        # 5. Assignment or standalone expression
        return self._parse_assign_or_expr()

    # =====================================================================
    # IMPORTS, CLASSES, STRUCTS, PROTOCOLS, EXTENSIONS & ENUMS
    # =====================================================================

    def _parse_import(self) -> ImportNode:
        start_tok = self.expect(TokenType.KEYWORD, "import")
        parts = [self.expect(TokenType.IDENTIFIER).value]
        while self.match(TokenType.SYMBOL, "."):
            parts.append(self.expect(TokenType.IDENTIFIER).value)
        self.match(TokenType.SYMBOL, ";")
        node = ImportNode(module=".".join(parts))
        return self._span(node, start_tok)  # type: ignore

    def _parse_type_decl(self, prefix: DeclPrefix) -> ClassNode:
        start_tok = self.consume()  # 'class', 'struct', 'protocol', or 'extension'
        kind = start_tok.value
        is_interface = kind == "protocol"
        is_value_type = kind == "struct"
        if kind == "extension":
            prefix.modifiers.append("extension")

        name = self.expect(TokenType.IDENTIFIER).value
        generics = self.parse_generic_params()

        base_types: List[TypeNode] = []
        if self.match(TokenType.SYMBOL, ":"):
            while True:
                base_types.append(self.parse_type())
                if not self.match(TokenType.SYMBOL, ","):
                    break

        body = self.parse_brace_block(Scope.CLASS)
        node = ClassNode(
            name=name,
            base_types=base_types,
            is_interface=is_interface,
            is_value_type=is_value_type,
            generics=generics,
            body=body,
            specifiers=prefix.modifiers,
            annotations=prefix.annotations,
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_enum(self, prefix: DeclPrefix) -> EnumNode:
        start_tok = self.expect(TokenType.KEYWORD, "enum")
        name = self.expect(TokenType.IDENTIFIER).value

        base_types: List[TypeNode] = []
        if self.match(TokenType.SYMBOL, ":"):
            while True:
                base_types.append(self.parse_type())
                if not self.match(TokenType.SYMBOL, ","):
                    break

        self.expect(TokenType.SYMBOL, "{")
        members: List[VariableNode] = []
        while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}"):
            if self.match(TokenType.KEYWORD, "case"):
                while True:
                    m_tok = self.expect(TokenType.IDENTIFIER)
                    init_val: Optional[BaseExpression] = None
                    if self.match(TokenType.SYMBOL, "="):
                        init_val = self.parse_expression()
                    elif self.match(TokenType.SYMBOL, "("):
                        # Skip associated value types like `case attack(damage: Int)`
                        while not self.is_at_end() and not self.check(TokenType.SYMBOL, ")"):
                            self.consume()
                        self.expect(TokenType.SYMBOL, ")")
                    m_node = VariableNode(name=m_tok.value, initial_value=init_val, is_mutable=False)
                    self._span(m_node, m_tok)
                    members.append(m_node)
                    if not self.match(TokenType.SYMBOL, ","):
                        break
            else:
                # Skip methods/computed properties inside enum body
                self.consume()
        self.expect(TokenType.SYMBOL, "}")

        node = EnumNode(name=name, members=members, base_types=base_types, annotations=prefix.annotations)
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    # =====================================================================
    # FUNCTIONS, INITIALIZERS & PROPERTIES (LET / VAR)
    # =====================================================================

    def _parse_function(self, prefix: DeclPrefix) -> MethodNode:
        start_tok = self.expect(TokenType.KEYWORD, "func")
        name = self.expect(TokenType.IDENTIFIER).value
        generics = self.parse_generic_params()

        self.expect(TokenType.SYMBOL, "(")
        params: List[VariableNode] = []
        if not self.check(TokenType.SYMBOL, ")"):
            while True:
                params.append(self._parse_param())
                if not self.match(TokenType.SYMBOL, ","):
                    break
                if self.check(TokenType.SYMBOL, ")"):
                    break
        self.expect(TokenType.SYMBOL, ")")

        # Optional `throws` / `rethrows`
        self.match(TokenType.KEYWORD, "throws")
        self.match(TokenType.KEYWORD, "rethrows")

        return_type: Optional[TypeNode] = None
        if self.match(TokenType.SYMBOL, "->"):
            return_type = self.parse_type()

        in_class = self.current_scope == Scope.CLASS
        if self.check(TokenType.SYMBOL, "{"):
            body = self.parse_brace_block(Scope.FUNCTION)
        else:
            # Protocol method requirement without body
            body = []

        is_static = "static" in prefix.modifiers or "class" in prefix.modifiers
        node = MethodNode(
            name=name,
            parameters=params,
            return_type=return_type,
            body=body,
            generics=generics,
            annotations=prefix.annotations,
            access=prefix.resolve_access(AccessLevel.INTERNAL),
            is_static=is_static,
            is_class_level=is_static,
            is_instance_level=(in_class and not is_static),
            is_global=(self.current_scope == Scope.MODULE),
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_init(self, prefix: DeclPrefix) -> MethodNode:
        start_tok = self.expect(TokenType.KEYWORD, "init")
        self.match(TokenType.SYMBOL, "?")  # Failable initializer `init?`

        self.expect(TokenType.SYMBOL, "(")
        params: List[VariableNode] = []
        if not self.check(TokenType.SYMBOL, ")"):
            while True:
                params.append(self._parse_param())
                if not self.match(TokenType.SYMBOL, ","):
                    break
                if self.check(TokenType.SYMBOL, ")"):
                    break
        self.expect(TokenType.SYMBOL, ")")

        body = self.parse_brace_block(Scope.FUNCTION) if self.check(TokenType.SYMBOL, "{") else []
        node = MethodNode(
            name="init",
            parameters=params,
            body=body,
            annotations=prefix.annotations,
            access=prefix.resolve_access(AccessLevel.INTERNAL),
            is_constructor=True,
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_deinit(self) -> MethodNode:
        start_tok = self.expect(TokenType.KEYWORD, "deinit")
        body = self.parse_brace_block(Scope.FUNCTION)
        node = MethodNode(name="deinit", body=body, access=AccessLevel.PRIVATE)
        return self._span(node, start_tok)  # type: ignore

    def _parse_param(self) -> VariableNode:
        """Parses Swift parameters: `to target: Vec2 = .zero`, `_ hp: Int`, `tags: String...`."""
        start_tok = self.peek()

        # External argument label vs internal parameter name
        if self.check(TokenType.IDENTIFIER) and self.peek(1).type == TokenType.IDENTIFIER:
            self.consume()  # Skip external label (e.g. 'to' or '_')
        name_tok = self.expect(TokenType.IDENTIFIER)

        self.expect(TokenType.SYMBOL, ":")
        self.match(TokenType.KEYWORD, "inout")
        p_type = self.parse_type()
        is_vararg = bool(self.match(TokenType.SYMBOL, "..."))
        default_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None

        node = VariableNode(
            name=name_tok.value,
            type_hint=p_type,
            initial_value=default_val,
            is_vararg=is_vararg,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_let_or_var(self, prefix: DeclPrefix) -> ASTNode:
        kw_tok = self.consume()  # 'let' or 'var'
        is_mutable = kw_tok.value == "var"
        name_tok = self.expect(TokenType.IDENTIFIER)

        type_hint: Optional[TypeNode] = None
        if self.match(TokenType.SYMBOL, ":"):
            type_hint = self.parse_type()

        init_val: Optional[BaseExpression] = None
        if self.match(TokenType.SYMBOL, "="):
            init_val = self.parse_expression()

        # Skip computed property getter/setter block `{ get { ... } set { ... } }` if present
        if self.current_scope == Scope.CLASS and init_val is None and self.check(TokenType.SYMBOL, "{"):
            self.parse_brace_block(Scope.FUNCTION)

        self.match(TokenType.SYMBOL, ";")
        is_static = "static" in prefix.modifiers

        if self.current_scope == Scope.CLASS:
            prop = PropertyNode(
                name=name_tok.value,
                type_hint=type_hint,
                initial_value=init_val,
                is_mutable=is_mutable,
                access=prefix.resolve_access(AccessLevel.INTERNAL),
                is_static=is_static,
                is_class_level=is_static,
                is_instance_level=not is_static,
                annotations=prefix.annotations,
            )
            return self._span(prop, prefix.start_token or kw_tok)

        var_node = VariableNode(
            name=name_tok.value,
            type_hint=type_hint,
            initial_value=init_val,
            is_mutable=is_mutable,
        )
        self._span(var_node, prefix.start_token or kw_tok)
        stmt = StatementNode(type=StatementType.VAR_DECL, target=var_node, value=init_val)
        return self._span(stmt, prefix.start_token or kw_tok)

    # =====================================================================
    # SWIFT EXPRESSIONS (RANGES '...' / '..<' & ASSIGNMENTS)
    # =====================================================================

    def _parse_postfix(self) -> BaseExpression:
        expr = super()._parse_postfix()

        if self.check(TokenType.SYMBOL) and self.peek().value in ("...", "..<"):
            op_tok = self.consume()
            right = super()._parse_postfix()
            r_node = RangeNode(left=expr, right=right, operator=op_tok.value)
            r_node.line_number, r_node.col_offset = expr.line_number, expr.col_offset
            r_node.pos, r_node.pos_after = expr.pos, right.pos_after
            return r_node

        return expr

    def _parse_assign_or_expr(self) -> ASTNode:
        start_tok = self.peek()
        expr = self.parse_expression()

        assign_ops = ("=", "+=", "-=", "*=", "/=", "%=")
        if self.check(TokenType.SYMBOL) and self.peek().value in assign_ops:
            op = self.consume().value
            val = self.parse_expression()
            self.match(TokenType.SYMBOL, ";")
            stmt = StatementNode(type=StatementType.ASSIGN, operator=op, target=expr, value=val)
            return self._span(stmt, start_tok)

        self.match(TokenType.SYMBOL, ";")
        stmt = StatementNode(type=StatementType.EXPR, value=expr)
        return self._span(stmt, start_tok)

    def parse_expression(self, min_prec: int = 1) -> BaseExpression:
        expr = super().parse_expression(min_prec=min_prec)
        # Swift nil-coalescing operator: `a ?? b`
        if min_prec <= 1 and self.match(TokenType.SYMBOL, "??"):
            right = self.parse_expression(min_prec=1)
            node = BinaryOpNode(left=expr, op="??", right=right)
            node.line_number, node.col_offset = expr.line_number, expr.col_offset
            node.pos, node.pos_after = expr.pos, right.pos_after
            return node
        return expr

    def _parse_primary(self) -> BaseExpression:
        # Swift closure literal: `{ x in x + 1 }`
        if self.check(TokenType.SYMBOL, "{"):
            start_tok = self.consume()
            depth = 1
            while not self.is_at_end() and depth > 0:
                t = self.consume()
                if t.type == TokenType.SYMBOL and t.value == "{":
                    depth += 1
                elif t.type == TokenType.SYMBOL and t.value == "}":
                    depth -= 1
            call = CallNode(callee=VariableNode(name="closure"), arguments=[])
            return self._span(call, start_tok)  # type: ignore

        # Swift array or dictionary literal: `[1, 2]` or `["a": 1, "b": 2]` or `[:]`
        if self.match(TokenType.SYMBOL, "["):
            start_tok = self.tokens[max(0, self.pos - 1)]
            if self.match(TokenType.SYMBOL, ":"):
                end_tok = self.expect(TokenType.SYMBOL, "]")
                return self._span(DictNode(keys=[], values=[]), start_tok, end_tok)  # type: ignore
            if self.match(TokenType.SYMBOL, "]"):
                end_tok = self.tokens[max(0, self.pos - 1)]
                return self._span(ListNode(elements=[]), start_tok, end_tok)  # type: ignore

            first = self.parse_expression()
            if self.match(TokenType.SYMBOL, ":"):
                keys: List[BaseExpression] = [first]
                values: List[BaseExpression] = [self.parse_expression()]
                while self.match(TokenType.SYMBOL, ","):
                    if self.check(TokenType.SYMBOL, "]"):
                        break
                    keys.append(self.parse_expression())
                    self.expect(TokenType.SYMBOL, ":")
                    values.append(self.parse_expression())
                end_tok = self.expect(TokenType.SYMBOL, "]")
                return self._span(DictNode(keys=keys, values=values), start_tok, end_tok)  # type: ignore

            elements: List[BaseExpression] = [first]
            while self.match(TokenType.SYMBOL, ","):
                if self.check(TokenType.SYMBOL, "]"):
                    break
                elements.append(self.parse_expression())
            end_tok = self.expect(TokenType.SYMBOL, "]")
            return self._span(ListNode(elements=elements), start_tok, end_tok)  # type: ignore

        return super()._parse_primary()
