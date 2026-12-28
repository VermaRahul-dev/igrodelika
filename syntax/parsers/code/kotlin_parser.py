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
    TypeNode, CallNode, TernaryOpNode,
    VariableNode,TupleNode, LiteralNode,BinaryOpNode , ListNode, DictNode
)
from syntax.lexer.base_lexer import Token, TokenType
from syntax.parsers.code.base_code_parser import DEFAULT_PRECEDENCE, DeclPrefix, ParseError, Scope
from syntax.parsers.code.brace_code_parser import BraceCodeParser

class KotlinParser(BraceCodeParser):
    """Parser for Kotlin source files producing canonical Igrodelika UAST."""
    PRECEDENCE = {**DEFAULT_PRECEDENCE, "to": 6}

    def parse_top_level(self) -> Optional[ASTNode]:
        return self.parse_block_item()

    def parse_block_item(self) -> Optional[ASTNode]:
        # 1. Package & Imports at module scope
        if self.current_scope == Scope.MODULE:
            if self.check(TokenType.KEYWORD, "package"):
                return self._parse_package()
            if self.check(TokenType.KEYWORD, "import"):
                return self._parse_import()

        # 2. Accumulate @Annotations and modifiers (public, private, data, open, override, internal)
        prefix = self.collect_prefix()
        tok = self.peek()

        if tok.type == TokenType.IDENTIFIER and tok.value == "companion" and self.peek(1).value == "object":
            return self._parse_companion_object(prefix)

        if (
            tok.type in (TokenType.KEYWORD, TokenType.IDENTIFIER)
            and tok.value == "constructor"
            and self.current_scope == Scope.CLASS
        ):
            return self._parse_secondary_constructor(prefix)

        # 3. Declarations: class, interface, object, enum class, fun, val, var, init
        if tok.type == TokenType.KEYWORD:
            if tok.value == "enum" and self.peek(1).value == "class":
                return self._parse_enum(prefix)
            if tok.value in ("class", "interface", "object"):
                return self._parse_class_or_object(prefix)
            if tok.value == "fun":
                return self._parse_function(prefix)
            if tok.value in ("val", "var"):
                return self._parse_val_or_var(prefix)

        if (
            tok.type == TokenType.IDENTIFIER
            and tok.value == "init"
            and self.current_scope == Scope.CLASS
            and self.peek(1).value == "{"
        ):
            return self._parse_init_block()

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
    # PACKAGE & IMPORTS
    # =====================================================================

    def _parse_package(self) -> ImportNode:
        start_tok = self.expect(TokenType.KEYWORD, "package")
        pkg_name = self._parse_dotted_path()
        self.match(TokenType.SYMBOL, ";")
        node = ImportNode(module=pkg_name, alias="package")
        return self._span(node, start_tok)  # type: ignore

    def _parse_import(self) -> ImportNode:
        start_tok = self.expect(TokenType.KEYWORD, "import")
        parts = [self.expect(TokenType.IDENTIFIER).value]
        items: List[str] = []

        while self.match(TokenType.SYMBOL, "."):
            if self.match(TokenType.SYMBOL, "*"):
                items.append("*")
                break
            parts.append(self.expect(TokenType.IDENTIFIER).value)

        alias: Optional[str] = None
        if self.match(TokenType.KEYWORD, "as"):
            alias = self.expect(TokenType.IDENTIFIER).value

        self.match(TokenType.SYMBOL, ";")
        if not items and len(parts) > 1:
            mod_name = ".".join(parts[:-1])
            items = [parts[-1]]
        else:
            mod_name = ".".join(parts)

        node = ImportNode(module=mod_name, items=items, alias=alias)
        return self._span(node, start_tok)  # type: ignore

    def _parse_dotted_path(self) -> str:
        parts = [self.expect(TokenType.IDENTIFIER).value]
        while self.match(TokenType.SYMBOL, "."):
            parts.append(self.expect(TokenType.IDENTIFIER).value)
        return ".".join(parts)

    # =====================================================================
    # CLASSES, OBJECTS, COMPANION OBJECTS & ENUMS
    # =====================================================================

    def _parse_class_or_object(self, prefix: DeclPrefix) -> ClassNode:
        start_tok = self.consume()  # 'class', 'interface', or 'object'
        kind = start_tok.value
        is_interface = kind == "interface"
        is_data = "data" in prefix.modifiers
        if kind == "object":
            prefix.modifiers.append("singleton")

        name = self.expect(TokenType.IDENTIFIER).value
        generics = self.parse_generic_params()

        # Primary constructor: `class Goblin(val hp: Int, var speed: Float = 5.0)`
        primary_ctor_params: List[VariableNode] = []
        primary_props: List[PropertyNode] = []

        self.match(TokenType.KEYWORD, "constructor")
        if kind == "class" and self.match(TokenType.SYMBOL, "("):
            if not self.check(TokenType.SYMBOL, ")"):
                while True:
                    p_prefix = self.collect_prefix()
                    val_or_var = (
                        self.peek().value
                        if self.check(TokenType.KEYWORD) and self.peek().value in ("val", "var")
                        else None
                    )
                    if val_or_var:
                        self.consume()
                    param = self._parse_param()
                    primary_ctor_params.append(param)

                    if val_or_var:
                        prop = PropertyNode(
                            name=param.name,
                            type_hint=param.type_hint,
                            initial_value=param.initial_value,
                            is_mutable=(val_or_var == "var"),
                            access=p_prefix.resolve_access(AccessLevel.PUBLIC),
                            is_instance_level=True,
                            is_class_level=False,
                            annotations=p_prefix.annotations,
                            line_number=param.line_number,
                            col_offset=param.col_offset,
                            pos=param.pos,
                            pos_after=param.pos_after,
                        )
                        primary_props.append(prop)

                    if not self.match(TokenType.SYMBOL, ","):
                        break
                    if self.check(TokenType.SYMBOL, ")"):
                        break
            self.expect(TokenType.SYMBOL, ")")

        # Supertypes: `: Enemy(hp), Damageable`
        base_types: List[TypeNode] = []
        if self.match(TokenType.SYMBOL, ":"):
            while True:
                base_types.append(self.parse_type())
                if self.match(TokenType.SYMBOL, "("):
                    self._parse_call_arguments()
                    self.expect(TokenType.SYMBOL, ")")
                if not self.match(TokenType.SYMBOL, ","):
                    break

        body: List[ASTNode] = []
        if primary_props:
            body.extend(primary_props)
        if primary_ctor_params:
            ctor = MethodNode(
                name=name,
                parameters=primary_ctor_params,
                is_constructor=True,
                access=AccessLevel.PUBLIC,
                line_number=start_tok.line,
                col_offset=start_tok.col,
                pos=start_tok.start,
                pos_after=start_tok.end,
            )
            body.append(ctor)

        if self.check(TokenType.SYMBOL, "{"):
            prev_class = getattr(self, "_current_class_name", "")
            self._current_class_name = name
            try:
                raw_body = self.parse_brace_block(Scope.CLASS)
            finally:
                self._current_class_name = prev_class

            # Flatten `companion object` members into class static members
            for item in raw_body:
                if isinstance(item, ClassNode) and "companion" in item.specifiers:
                    for member in item.body:
                        if isinstance(member, (MethodNode, PropertyNode)):
                            member.is_static = True
                            member.is_class_level = True
                            member.is_instance_level = False
                        body.append(member)
                else:
                    body.append(item)

        node = ClassNode(
            name=name,
            base_types=base_types,
            is_interface=is_interface,
            is_value_type=is_data,
            is_frozen=is_data,
            generics=generics,
            body=body,
            specifiers=prefix.modifiers,
            annotations=prefix.annotations,
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_enum(self, prefix: DeclPrefix) -> EnumNode:
        start_tok = self.expect(TokenType.KEYWORD, "enum")
        self.expect(TokenType.KEYWORD, "class")
        name = self.expect(TokenType.IDENTIFIER).value

        if self.match(TokenType.SYMBOL, "("):
            while not self.is_at_end() and not self.check(TokenType.SYMBOL, ")"):
                self.consume()
            self.expect(TokenType.SYMBOL, ")")

        self.expect(TokenType.SYMBOL, "{")
        members: List[VariableNode] = []
        while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}") and not self.check(TokenType.SYMBOL, ";"):
            m_tok = self.expect(TokenType.IDENTIFIER)
            init_val: Optional[BaseExpression] = None
            if self.match(TokenType.SYMBOL, "("):
                args, _ = self._parse_call_arguments()
                self.expect(TokenType.SYMBOL, ")")
                if len(args) == 1:
                    init_val = args[0]
            m_node = VariableNode(name=m_tok.value, initial_value=init_val, is_mutable=False)
            self._span(m_node, m_tok)
            members.append(m_node)
            if not self.match(TokenType.SYMBOL, ","):
                break

        while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}"):
            self.consume()
        self.expect(TokenType.SYMBOL, "}")

        node = EnumNode(name=name, members=members, annotations=prefix.annotations)
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    # =====================================================================
    # COMPANION OBJECT, FUNCTIONS, CONSTRUCTORS & PROPERTIES
    # =====================================================================

    def _parse_companion_object(self, prefix: DeclPrefix) -> ClassNode:
        """Parses `companion object [Name] { ... }` inside a class."""
        start_tok = self.expect(TokenType.IDENTIFIER, "companion")
        self.expect(TokenType.KEYWORD, "object")
        name = self.consume().value if self.check(TokenType.IDENTIFIER) else "Companion"
        body = self.parse_brace_block(Scope.CLASS)
        prefix.modifiers.append("companion")
        node = ClassNode(
            name=name,
            body=body,
            specifiers=prefix.modifiers,
            annotations=prefix.annotations,
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_function(self, prefix: DeclPrefix) -> MethodNode:
        start_tok = self.expect(TokenType.KEYWORD, "fun")
        generics = self.parse_generic_params()

        # Check for extension receiver: `fun Enemy.heal(amount: Int)`
        receiver_type: Optional[str] = None
        first_ident = self.expect(TokenType.IDENTIFIER).value
        if self.match(TokenType.SYMBOL, "."):
            receiver_type = first_ident
            name = self.expect(TokenType.IDENTIFIER).value
        else:
            name = first_ident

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

        return_type: Optional[TypeNode] = None
        if self.match(TokenType.SYMBOL, ":"):
            return_type = self.parse_type()

        # Body: either `{ ... }` or single-expression `= expr`
        if self.match(TokenType.SYMBOL, "="):
            expr = self.parse_expression()
            self.match(TokenType.SYMBOL, ";")
            ret = StatementNode(
                type=StatementType.RETURN,
                value=expr,
                line_number=expr.line_number,
                col_offset=expr.col_offset,
                pos=expr.pos,
                pos_after=expr.pos_after,
            )
            body: List[ASTNode] = [ret]
        elif self.check(TokenType.SYMBOL, "{"):
            body = self.parse_brace_block(Scope.FUNCTION)
        else:
            # Abstract / interface method without body
            self.match(TokenType.SYMBOL, ";")
            body = []

        if receiver_type:
            # Prepend implicit receiver parameter or mark first_param_is_this
            params.insert(
                0,
                VariableNode(
                    name="this",
                    type_hint=TypeNode(name=receiver_type),
                    line_number=start_tok.line,
                    col_offset=start_tok.col,
                    pos=start_tok.start,
                    pos_after=start_tok.end,
                ),
            )

        in_class = self.current_scope == Scope.CLASS
        is_static = "static" in prefix.modifiers or "JvmStatic" in {a.name for a in prefix.annotations}

        node = MethodNode(
            name=name,
            parameters=params,
            return_type=return_type,
            body=body,
            generics=generics,
            annotations=prefix.annotations,
            access=prefix.resolve_access(AccessLevel.PUBLIC),
            is_static=is_static,
            is_class_level=is_static,
            is_instance_level=(in_class and not is_static),
            is_global=(self.current_scope == Scope.MODULE and receiver_type is None),
            first_param_is_this=(receiver_type is not None),
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_secondary_constructor(self, prefix: DeclPrefix) -> MethodNode:
        start_tok = self.consume()  # 'constructor' (KEYWORD or IDENTIFIER)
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

        # Skip optional delegation call `: this(...)` or `: super(...)`
        if self.match(TokenType.SYMBOL, ":"):
            if self.check(TokenType.KEYWORD) and self.peek().value in ("this", "super"):
                self.consume()
                if self.match(TokenType.SYMBOL, "("):
                    self._parse_call_arguments()
                    self.expect(TokenType.SYMBOL, ")")

        body = self.parse_brace_block(Scope.FUNCTION) if self.check(TokenType.SYMBOL, "{") else []
        node = MethodNode(
            name="constructor",
            parameters=params,
            body=body,
            annotations=prefix.annotations,
            access=prefix.resolve_access(AccessLevel.PUBLIC),
            is_constructor=True,
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_init_block(self) -> MethodNode:
        start_tok = self.expect(TokenType.IDENTIFIER, "init")
        body = self.parse_brace_block(Scope.FUNCTION)
        node = MethodNode(name="init", body=body, is_constructor=True, access=AccessLevel.PUBLIC)
        return self._span(node, start_tok)  # type: ignore

    def _parse_param(self) -> VariableNode:
        start_tok = self.peek()
        is_vararg = bool(self.match(TokenType.IDENTIFIER, "vararg"))
        name_tok = self.expect(TokenType.IDENTIFIER)
        self.expect(TokenType.SYMBOL, ":")
        p_type = self.parse_type()
        default_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None

        node = VariableNode(
            name=name_tok.value,
            type_hint=p_type,
            initial_value=default_val,
            is_vararg=is_vararg,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_val_or_var(self, prefix: DeclPrefix) -> ASTNode:
        kw_tok = self.consume()  # 'val' or 'var'
        is_mutable = kw_tok.value == "var"
        is_const = "const" in prefix.modifiers

        # Destructuring declaration: `val (x, y) = getPos()`
        if self.match(TokenType.SYMBOL, "("):
            elements: List[BaseExpression] = []
            while not self.is_at_end() and not self.check(TokenType.SYMBOL, ")"):
                elem_tok = self.expect(TokenType.IDENTIFIER)
                elem_type: Optional[TypeNode] = None
                if self.match(TokenType.SYMBOL, ":"):
                    elem_type = self.parse_type()
                v_elem = VariableNode(
                    name=elem_tok.value,
                    type_hint=elem_type,
                    is_mutable=(is_mutable and not is_const),
                )
                self._span(v_elem, elem_tok)
                elements.append(v_elem)
                if not self.match(TokenType.SYMBOL, ","):
                    break
            self.expect(TokenType.SYMBOL, ")")
            self.expect(TokenType.SYMBOL, "=")
            init_val = self.parse_expression()
            self.match(TokenType.SYMBOL, ";")

            tup = TupleNode(elements=elements)
            self._span(tup, prefix.start_token or kw_tok)
            stmt = StatementNode(type=StatementType.VAR_DECL, target=tup, value=init_val)
            return self._span(stmt, prefix.start_token or kw_tok)

        name_tok = self.expect(TokenType.IDENTIFIER)

        type_hint: Optional[TypeNode] = None
        if self.match(TokenType.SYMBOL, ":"):
            type_hint = self.parse_type()

        init_val = None
        if self.match(TokenType.SYMBOL, "="):
            init_val = self.parse_expression()

        self.match(TokenType.SYMBOL, ";")

        if self.current_scope == Scope.CLASS:
            prop = PropertyNode(
                name=name_tok.value,
                type_hint=type_hint,
                initial_value=init_val,
                is_mutable=(is_mutable and not is_const),
                access=prefix.resolve_access(AccessLevel.PUBLIC),
                is_static=is_const,
                is_class_level=is_const,
                is_instance_level=not is_const,
                annotations=prefix.annotations,
            )
            return self._span(prop, prefix.start_token or kw_tok)

        var_node = VariableNode(
            name=name_tok.value,
            type_hint=type_hint,
            initial_value=init_val,
            is_mutable=(is_mutable and not is_const),
        )
        self._span(var_node, prefix.start_token or kw_tok)
        stmt = StatementNode(type=StatementType.VAR_DECL, target=var_node, value=init_val)
        return self._span(stmt, prefix.start_token or kw_tok)


    # =====================================================================
    # KOTLIN EXPRESSIONS (RANGES '..' & ELVIS '?:')
    # =====================================================================

    def parse_expression(self, min_prec: int = 1) -> BaseExpression:
        expr = super().parse_expression(min_prec=min_prec)

        # Elvis operator: `a ?: b` (either single '?:' symbol or '?' followed by ':')
        if min_prec <= 1:
            if self.match(TokenType.SYMBOL, "?:"):
                right = self.parse_expression(min_prec=1)
                node = BinaryOpNode(left=expr, op="?:", right=right)
                node.line_number, node.col_offset = expr.line_number, expr.col_offset
                node.pos, node.pos_after = expr.pos, right.pos_after
                return node
            if self.check(TokenType.SYMBOL, "?") and self.peek(1).value == ":":
                self.consume()
                self.consume()
                right = self.parse_expression(min_prec=1)
                node = BinaryOpNode(left=expr, op="?:", right=right)
                node.line_number, node.col_offset = expr.line_number, expr.col_offset
                node.pos, node.pos_after = expr.pos, right.pos_after
                return node

        # Kotlin infix pair operator: `"a" to 1`
        if min_prec <= 6 and self.check(TokenType.IDENTIFIER, "to"):
            self.consume()
            right = self.parse_expression(min_prec=7)
            node = BinaryOpNode(left=expr, op="to", right=right)
            node.line_number, node.col_offset = expr.line_number, expr.col_offset
            node.pos, node.pos_after = expr.pos, right.pos_after
            return node

        return expr

    def _parse_assign_or_expr(self) -> ASTNode:
        start_tok = self.peek()
        expr = self.parse_expression()

        assign_ops = ("=", "+=", "-=", "-=", "*=", "/=", "%=")
        if self.check(TokenType.SYMBOL) and self.peek().value in assign_ops:
            op = self.consume().value
            val = self.parse_expression()
            self.match(TokenType.SYMBOL, ";")
            stmt = StatementNode(type=StatementType.ASSIGN, operator=op, target=expr, value=val)
            return self._span(stmt, start_tok)

        self.match(TokenType.SYMBOL, ";")
        stmt = StatementNode(type=StatementType.EXPR, value=expr)
        return self._span(stmt, start_tok)


    def _parse_postfix(self) -> BaseExpression:
        expr = super()._parse_postfix()

        # Range operator: `1..10`
        if self.check(TokenType.SYMBOL, ".."):
            op_tok = self.consume()
            right = super()._parse_postfix()
            r_node = RangeNode(left=expr, right=right, operator=op_tok.value)
            r_node.line_number, r_node.col_offset = expr.line_number, expr.col_offset
            r_node.pos, r_node.pos_after = expr.pos, right.pos_after
            return r_node

        return expr

    def _parse_primary(self) -> BaseExpression:
        # Kotlin `if (cond) trueExpr else falseExpr` used as an expression
        if self.check(TokenType.KEYWORD, "if"):
            start_tok = self.consume()
            self.expect(TokenType.SYMBOL, "(")
            cond = self.parse_expression()
            self.expect(TokenType.SYMBOL, ")")
            if self.check(TokenType.SYMBOL, "{"):
                true_body = self.parse_brace_block(Scope.BLOCK)
                true_expr: BaseExpression = (
                    true_body[-1].value
                    if true_body and isinstance(true_body[-1], StatementNode) and true_body[-1].value is not None
                    else LiteralNode(value=None, raw_type="null")
                )
            else:
                true_expr = self.parse_expression()
            self.expect(TokenType.KEYWORD, "else")
            if self.check(TokenType.SYMBOL, "{"):
                false_body = self.parse_brace_block(Scope.BLOCK)
                false_expr: BaseExpression = (
                    false_body[-1].value
                    if false_body and isinstance(false_body[-1], StatementNode) and false_body[-1].value is not None
                    else LiteralNode(value=None, raw_type="null")
                )
            else:
                false_expr = self.parse_expression()
            tern = TernaryOpNode(condition=cond, true_expr=true_expr, false_expr=false_expr)
            return self._span(tern, start_tok)  # type: ignore

        # Kotlin lambda literal `{ x: Int -> x + 1 }`
        if self.check(TokenType.SYMBOL, "{"):
            start_tok = self.consume()
            depth = 1
            while not self.is_at_end() and depth > 0:
                t = self.consume()
                if t.type == TokenType.SYMBOL and t.value == "{":
                    depth += 1
                elif t.type == TokenType.SYMBOL and t.value == "}":
                    depth -= 1
            call = CallNode(callee=VariableNode(name="lambda"), arguments=[])
            return self._span(call, start_tok)  # type: ignore

        return super()._parse_primary()
