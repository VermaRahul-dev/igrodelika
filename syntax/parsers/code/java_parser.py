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
    ListNode,
    NewNode,
    PropertyNode,
    StatementNode,
    StatementType,
    TypeNode,
    VariableNode,
)
from syntax.lexer.base_lexer import Token, TokenType
from syntax.parsers.code.base_code_parser import DeclPrefix, ParseError, Scope
from syntax.parsers.code.brace_code_parser import BraceCodeParser

class JavaParser(BraceCodeParser):
    """Parser for Java source files producing canonical Igrodelika UAST."""

    KEYWORD_ARG_SEP = ()

    def __init__(self, tokens: List[Token], file_path: str = "", source_text: str = ""):
        super().__init__(tokens, file_path=file_path, source_text=source_text)
        self._current_class_name: Optional[str] = None
        self._pending_items: List[ASTNode] = []

    def parse_top_level(self) -> Optional[ASTNode]:
        return self.parse_block_item()

    def parse_block_item(self) -> Optional[ASTNode]:
        if self._pending_items:
            return self._pending_items.pop(0)

        # 1. Package & Imports (module scope)
        if self.current_scope == Scope.MODULE:
            if self.check(TokenType.KEYWORD, "package"):
                return self._parse_package()
            if self.check(TokenType.KEYWORD, "import"):
                return self._parse_import()

        # 2. Accumulate @Annotations and modifiers (public, private, static, final, abstract)
        prefix = self.collect_prefix()
        tok = self.peek()

        # 3. Type declarations: class, interface, enum, record
        if tok.value in ("class", "interface") and tok.type == TokenType.KEYWORD:
            return self._parse_class_or_interface(prefix)
        if tok.value == "enum" and tok.type == TokenType.KEYWORD:
            return self._parse_enum(prefix)
        if tok.value == "record" and self.peek(1).type == TokenType.IDENTIFIER:
            return self._parse_record(prefix)

        # 4. Control flow statements (switch, if, while, for, return, break, continue)
        if prefix.is_empty():
            if self.check(TokenType.KEYWORD, "switch"):
                return self._parse_switch()
            ctrl = self.parse_common_statement()
            if ctrl is not None:
                return ctrl

        # 5. Constructor inside a class: `public Goblin(int hp) { ... }`
        if (
            self.current_scope == Scope.CLASS
            and self._current_class_name
            and self.check(TokenType.IDENTIFIER, self._current_class_name)
            and self.peek(1).value == "("
        ):
            ctor_tok = self.consume()
            return self._parse_method_tail(prefix, return_type=None, name=ctor_tok.value, start_tok=ctor_tok, is_ctor=True)

        # 6. Speculative method or variable/field declaration: `<T> ReturnType name(...)` or `Type field = val;`
        decl = self.try_parse(lambda: self._parse_typed_declaration(prefix))
        if decl is not None:
            return decl

        if not prefix.is_empty():
            raise ParseError(f"Unexpected modifiers {prefix.modifiers} before expression", tok)

        # 7. Assignment or standalone expression statement
        return self._parse_assign_or_expr()

    # =====================================================================
    # PACKAGE, IMPORTS, CLASSES, INTERFACES & ENUMS
    # =====================================================================

    def _parse_record(self, prefix: DeclPrefix) -> ClassNode:
        start_tok = self.consume()  # 'record'
        name = self.expect(TokenType.IDENTIFIER).value
        generics = self.parse_generic_params()

        self.expect(TokenType.SYMBOL, "(")
        components: List[PropertyNode] = []
        if not self.check(TokenType.SYMBOL, ")"):
            while True:
                p = self._parse_param()
                components.append(
                    PropertyNode(
                        name=p.name,
                        type_hint=p.type_hint,
                        is_mutable=False,
                        access=AccessLevel.PUBLIC,
                        is_instance_level=True,
                        line_number=p.line_number,
                        col_offset=p.col_offset,
                    )
                )
                if not self.match(TokenType.SYMBOL, ","):
                    break
        self.expect(TokenType.SYMBOL, ")")

        base_types: List[TypeNode] = []
        if self.match(TokenType.KEYWORD, "implements"):
            while True:
                base_types.append(self.parse_type())
                if not self.match(TokenType.SYMBOL, ","):
                    break

        prev_class = self._current_class_name
        self._current_class_name = name
        try:
            body = self.parse_brace_block(Scope.CLASS)
        finally:
            self._current_class_name = prev_class

        node = ClassNode(
            name=name,
            base_types=base_types,
            is_value_type=True,
            generics=generics,
            body=[*components, *body],
            specifiers=[*prefix.modifiers, "record"],
            annotations=prefix.annotations,
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_package(self) -> ImportNode:
        start_tok = self.expect(TokenType.KEYWORD, "package")
        pkg_name = self._parse_dotted_path()
        end_tok = self.expect(TokenType.SYMBOL, ";")
        node = ImportNode(module=pkg_name, alias="package")
        return self._span(node, start_tok, end_tok)  # type: ignore

    def _parse_import(self) -> ImportNode:
        start_tok = self.expect(TokenType.KEYWORD, "import")
        is_static = bool(self.match(TokenType.KEYWORD, "static"))
        parts = [self.expect(TokenType.IDENTIFIER).value]
        items: List[str] = []

        while self.match(TokenType.SYMBOL, "."):
            if self.match(TokenType.SYMBOL, "*"):
                items.append("*")
                break
            parts.append(self.expect(TokenType.IDENTIFIER).value)

        end_tok = self.expect(TokenType.SYMBOL, ";")
        full_path = ".".join(parts)
        if not items and len(parts) > 1:
            mod_name = ".".join(parts[:-1])
            items = [parts[-1]]
        else:
            mod_name = full_path

        _ = is_static
        node = ImportNode(module=mod_name, items=items)
        return self._span(node, start_tok, end_tok)  # type: ignore

    def _parse_dotted_path(self) -> str:
        parts = [self.expect(TokenType.IDENTIFIER).value]
        while self.match(TokenType.SYMBOL, "."):
            parts.append(self.expect(TokenType.IDENTIFIER).value)
        return ".".join(parts)

    def _parse_class_or_interface(self, prefix: DeclPrefix) -> ClassNode:
        start_tok = self.consume()  # 'class' or 'interface'
        is_interface = start_tok.value == "interface"
        name = self.expect(TokenType.IDENTIFIER).value
        generics = self.parse_generic_params()

        base_types: List[TypeNode] = []
        if self.match(TokenType.KEYWORD, "extends"):
            while True:
                base_types.append(self.parse_type())
                if not self.match(TokenType.SYMBOL, ","):
                    break

        if self.match(TokenType.KEYWORD, "implements"):
            while True:
                base_types.append(self.parse_type())
                if not self.match(TokenType.SYMBOL, ","):
                    break

        prev_class = self._current_class_name
        self._current_class_name = name
        try:
            body = self.parse_brace_block(Scope.CLASS)
        finally:
            self._current_class_name = prev_class

        node = ClassNode(
            name=name,
            base_types=base_types,
            is_interface=is_interface,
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
        if self.match(TokenType.KEYWORD, "implements"):
            while True:
                base_types.append(self.parse_type())
                if not self.match(TokenType.SYMBOL, ","):
                    break

        self.expect(TokenType.SYMBOL, "{")
        members: List[VariableNode] = []
        while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}") and not self.check(TokenType.SYMBOL, ";"):
            m_tok = self.expect(TokenType.IDENTIFIER)
            # Enum constant with constructor args: `GOBLIN(100, "melee")`
            init_val: Optional[BaseExpression] = None
            if self.match(TokenType.SYMBOL, "("):
                args, _ = self._parse_call_arguments()
                end_paren = self.expect(TokenType.SYMBOL, ")")
                init_val = NewNode(
                    type_ref=TypeNode(name=name),
                    arguments=args,
                    line_number=m_tok.line,
                    col_offset=m_tok.col,
                    pos=m_tok.start,
                    pos_after=end_paren.end,
                )
            m_node = VariableNode(name=m_tok.value, initial_value=init_val, is_mutable=False)
            self._span(m_node, m_tok)
            members.append(m_node)
            if not self.match(TokenType.SYMBOL, ","):
                break

        # Skip optional enum methods/fields after ';' inside enum body
        while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}"):
            self.consume()
        self.expect(TokenType.SYMBOL, "}")

        node = EnumNode(name=name, members=members, base_types=base_types, annotations=prefix.annotations)
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    # =====================================================================
    # METHODS, FIELDS & VARIABLES
    # =====================================================================

    def _parse_typed_declaration(self, prefix: DeclPrefix) -> ASTNode:
        """Parses `<T> ReturnType method(...)` or `Type a = 1, b = 2;`."""
        start_tok = prefix.start_token or self.peek()

        if self.check(TokenType.SYMBOL, "<"):
            prefix.generics.extend(self.parse_generic_params())

        var_type = self.parse_type()
        while self.match(TokenType.SYMBOL, "["):
            self.expect(TokenType.SYMBOL, "]")
            var_type.name = f"{var_type.name}[]"

        name_tok = self.expect(TokenType.IDENTIFIER)
        name = name_tok.value

        if self.check(TokenType.SYMBOL, "("):
            return self._parse_method_tail(prefix, return_type=var_type, name=name, start_tok=start_tok)

        is_final = "final" in prefix.modifiers
        is_static = "static" in prefix.modifiers
        items: List[VariableNode] = []

        curr_tok = name_tok
        curr_name = name
        while True:
            while self.match(TokenType.SYMBOL, "["):
                self.expect(TokenType.SYMBOL, "]")

            init_val: Optional[BaseExpression] = None
            if self.match(TokenType.SYMBOL, "="):
                init_val = self.parse_expression()

            v_node = VariableNode(
                name=curr_name,
                type_hint=var_type,
                initial_value=init_val,
                is_mutable=not is_final,
            )
            self._span(v_node, curr_tok)
            items.append(v_node)

            if not self.match(TokenType.SYMBOL, ","):
                break
            curr_tok = self.expect(TokenType.IDENTIFIER)
            curr_name = curr_tok.value

        end_tok = self.expect(TokenType.SYMBOL, ";")

        if self.current_scope == Scope.CLASS:
            props: List[PropertyNode] = []
            for v in items:
                p = PropertyNode(
                    name=v.name,
                    type_hint=v.type_hint,
                    initial_value=v.initial_value,
                    is_mutable=v.is_mutable,
                    access=prefix.resolve_access(AccessLevel.INTERNAL),
                    is_static=is_static,
                    is_class_level=is_static,
                    is_instance_level=not is_static,
                    annotations=prefix.annotations,
                    line_number=v.line_number,
                    col_offset=v.col_offset,
                    pos=v.pos,
                    pos_after=end_tok.end,
                )
                props.append(p)
            self._pending_items.extend(props[1:])
            return props[0]

        return self.build_var_decl(items, start_tok, end_tok)

    def _parse_method_tail(
        self,
        prefix: DeclPrefix,
        return_type: Optional[TypeNode],
        name: str,
        start_tok: Token,
        is_ctor: bool = False,
    ) -> MethodNode:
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

        # Skip optional `throws IOException, Exception` clause
        if self.match(TokenType.KEYWORD, "throws"):
            while True:
                self.parse_type()
                if not self.match(TokenType.SYMBOL, ","):
                    break

        in_class = self.current_scope == Scope.CLASS
        if self.check(TokenType.SYMBOL, "{"):
            body = self.parse_brace_block(Scope.FUNCTION)
        else:
            # Abstract or interface method without body: `void attack();`
            self.expect(TokenType.SYMBOL, ";")
            body = []

        is_static = "static" in prefix.modifiers
        node = MethodNode(
            name=name,
            parameters=params,
            return_type=return_type,
            body=body,
            generics=prefix.generics,
            annotations=prefix.annotations,
            access=prefix.resolve_access(AccessLevel.INTERNAL if in_class else AccessLevel.PUBLIC),
            is_static=is_static,
            is_class_level=is_static,
            is_instance_level=(in_class and not is_static),
            is_global=(self.current_scope == Scope.MODULE),
            is_constructor=is_ctor,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_param(self) -> VariableNode:
        start_tok = self.peek()
        is_final = bool(self.match(TokenType.KEYWORD, "final"))
        p_type = self.parse_type()

        while self.match(TokenType.SYMBOL, "["):
            self.expect(TokenType.SYMBOL, "]")
            p_type.name = f"{p_type.name}[]"

        is_vararg = bool(self.match(TokenType.SYMBOL, "..."))
        name_tok = self.expect(TokenType.IDENTIFIER)

        node = VariableNode(
            name=name_tok.value,
            type_hint=p_type,
            is_mutable=not is_final,
            is_vararg=is_vararg,
        )
        return self._span(node, start_tok)  # type: ignore

    # =====================================================================
    # JAVA SPECIFIC HOOKS (FOR-LOOP INIT, NEW OPERATOR, ASSIGNMENTS)
    # =====================================================================

    def parse_for_init(self) -> Optional[ASTNode]:
        """Handles typed declarations inside `for (int i = 0; ...)` and `for (Enemy e : list)`."""
        def _typed_init() -> StatementNode:
            start_tok = self.peek()
            self.match(TokenType.KEYWORD, "final")
            var_type = self.parse_type()
            name_tok = self.expect(TokenType.IDENTIFIER)
            init_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None
            var_node = VariableNode(name=name_tok.value, type_hint=var_type, initial_value=init_val)
            self._span(var_node, start_tok)
            return self._span(StatementNode(type=StatementType.VAR_DECL, target=var_node, value=init_val), start_tok)  # type: ignore

        typed = self.try_parse(_typed_init)
        if typed is not None:
            return typed
        return super().parse_for_init()

    def _parse_switch(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "switch")
        self.expect(TokenType.SYMBOL, "(")
        cond = self.parse_expression()
        self.expect(TokenType.SYMBOL, ")")
        self.expect(TokenType.SYMBOL, "{")

        cases: List[StatementNode] = []
        while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}"):
            if self.check(TokenType.KEYWORD, "case"):
                case_tok = self.consume()
                case_val = self.parse_expression()
                self.expect(TokenType.SYMBOL, ":")
                body: List[ASTNode] = []
                while (
                    not self.is_at_end()
                    and not self.check(TokenType.SYMBOL, "}")
                    and not self.check(TokenType.KEYWORD, "case")
                    and not self.check(TokenType.KEYWORD, "default")
                ):
                    item = self.parse_block_item()
                    if item is not None:
                        body.append(item)
                case_node = StatementNode(type=StatementType.CASE, condition=case_val, body=body)
                cases.append(self._span(case_node, case_tok))  # type: ignore
            elif self.check(TokenType.KEYWORD, "default"):
                def_tok = self.consume()
                self.expect(TokenType.SYMBOL, ":")
                body = []
                while (
                    not self.is_at_end()
                    and not self.check(TokenType.SYMBOL, "}")
                    and not self.check(TokenType.KEYWORD, "case")
                    and not self.check(TokenType.KEYWORD, "default")
                ):
                    item = self.parse_block_item()
                    if item is not None:
                        body.append(item)
                def_node = StatementNode(type=StatementType.CASE, condition=None, body=body)
                cases.append(self._span(def_node, def_tok))  # type: ignore
            else:
                self.consume()

        end_tok = self.expect(TokenType.SYMBOL, "}")
        sw_node = StatementNode(type=StatementType.SWITCH, condition=cond, body=cases)
        return self._span(sw_node, start_tok, end_tok)  # type: ignore

    def _parse_primary(self) -> BaseExpression:
        # Support Java array initializer `{1, 2, 3}`
        if self.check(TokenType.SYMBOL, "{"):
            start_tok = self.consume()
            elements: List[BaseExpression] = []
            while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}"):
                elements.append(self.parse_expression())
                if not self.match(TokenType.SYMBOL, ","):
                    break
            end_tok = self.expect(TokenType.SYMBOL, "}")
            node = ListNode(elements=elements)
            return self._span(node, start_tok, end_tok)  # type: ignore

        # Support Java `new Enemy(100)` or `new int[]{1, 2, 3}`
        if self.check(TokenType.KEYWORD, "new"):
            start_tok = self.consume()
            type_ref = self.parse_type()
            while self.match(TokenType.SYMBOL, "["):
                if not self.check(TokenType.SYMBOL, "]"):
                    self.parse_expression()
                self.expect(TokenType.SYMBOL, "]")
                type_ref.name = f"{type_ref.name}[]"
            if self.check(TokenType.SYMBOL, "{"):
                return self._parse_primary()
            args: List[BaseExpression] = []
            if self.match(TokenType.SYMBOL, "("):
                args, _ = self._parse_call_arguments()
                self.expect(TokenType.SYMBOL, ")")
            node = NewNode(type_ref=type_ref, arguments=args)
            return self._span(node, start_tok)  # type: ignore
        return super()._parse_primary()



    def _parse_assign_or_expr(self) -> ASTNode:
        start_tok = self.peek()
        expr = self.parse_expression()

        assign_ops = ("=", "+=", "-=", "*=", "/=", "%=", "<<=", ">>=", "&=", "|=", "^=")
        if self.check(TokenType.SYMBOL) and self.peek().value in assign_ops:
            op = self.consume().value
            val = self.parse_expression()
            end_tok = self.expect(TokenType.SYMBOL, ";")
            stmt = StatementNode(type=StatementType.ASSIGN, operator=op, target=expr, value=val)
            return self._span(stmt, start_tok, end_tok)

        end_tok = self.expect(TokenType.SYMBOL, ";")
        stmt = StatementNode(type=StatementType.EXPR, value=expr)
        return self._span(stmt, start_tok, end_tok)
