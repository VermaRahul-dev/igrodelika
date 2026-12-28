from __future__ import annotations

from typing import Dict, List, Optional

from syntax.ast.nodes import (
    AccessLevel,
    ASTNode,
    BaseExpression,
    BinaryOpNode,
    ClassNode,
    EnumNode,
    ImportNode,
    LiteralNode,
    MethodNode,
    PropertyNode,
    StatementNode,
    StatementType,
    TypeNode,
    UnaryOpNode,
    VariableNode,
    CallNode
)
from syntax.lexer.base_lexer import Token, TokenType
from syntax.parsers.code.base_code_parser import BaseCodeParser, ParseError, Scope

PASCAL_PRECEDENCE: Dict[str, int] = {
    "or": 2,
    "xor": 2,
    "and": 3,
    "not": 4,
    "=": 5,
    "<>": 5,
    "<": 5,
    ">": 5,
    "<=": 5,
    ">=": 5,
    "in": 5,
    "is": 5,
    "+": 10,
    "-": 10,
    "*": 12,
    "/": 12,
    "div": 12,
    "mod": 12,
    "as": 13,
}

PASCAL_PRIMITIVES = {
    "integer", "longint", "int64", "shortint", "byte", "word", "cardinal",
    "real", "single", "double", "extended", "boolean", "char", "string", "pointer",
}


class PascalParser(BaseCodeParser):
    """Universal Pascal parser supporting Turbo Pascal, Free Pascal, and Delphi."""

    PRECEDENCE = PASCAL_PRECEDENCE
    KEYWORD_ARG_SEP: tuple[str, ...] = ()

    def __init__(self, tokens: List[Token], file_path: str = "", source_text: str = ""):
        super().__init__(tokens, file_path=file_path, source_text=source_text)
        self._pending_nodes: List[ASTNode] = []

    def parse_top_level(self) -> Optional[ASTNode]:
        if self._pending_nodes:
            return self._pending_nodes.pop(0)

        while self.match(TokenType.SYMBOL, ";") or self.match(TokenType.SYMBOL, "."):
            pass
        if self.is_at_end():
            return None

        tok = self.peek()
        kw = tok.value.lower() if tok.type == TokenType.KEYWORD else ""

        if kw in ("program", "unit"):
            self.consume()
            self.expect(TokenType.IDENTIFIER)
            self.expect(TokenType.SYMBOL, ";")
            return None

        if kw in ("interface", "implementation"):
            self.consume()
            return None

        if kw == "end":
            self.consume()
            self.match(TokenType.SYMBOL, ".")
            return None

        if kw == "uses":
            return self._parse_uses()

        if kw == "label":
            self._skip_label_decl()
            return None

        if kw == "const":
            self._parse_const_section()
            return self._pending_nodes.pop(0) if self._pending_nodes else None

        if kw == "type":
            self._parse_type_section()
            return self._pending_nodes.pop(0) if self._pending_nodes else None

        if kw == "var":
            self._parse_var_section()
            return self._pending_nodes.pop(0) if self._pending_nodes else None

        if kw in ("procedure", "function", "constructor", "destructor"):
            return self._parse_subprogram()

        if kw == "begin":
            body = self._parse_compound_block()
            self.match(TokenType.SYMBOL, ".")
            return MethodNode(
                name="main",
                body=body,
                is_global=True,
                line_number=tok.line,
                col_offset=tok.col,
                pos=tok.start,
                pos_after=tok.end,
            )

        return self._parse_statement()

    # =====================================================================
    # USES, CONST, VAR & TYPE SECTIONS
    # =====================================================================

    def _parse_uses(self) -> ImportNode:
        start_tok = self.expect(TokenType.KEYWORD, "uses")
        items: List[str] = []
        while True:
            items.append(self.expect(TokenType.IDENTIFIER).value)
            if not self.match(TokenType.SYMBOL, ","):
                break
        end_tok = self.expect(TokenType.SYMBOL, ";")

        node = ImportNode(module="", items=items)
        return self._span(node, start_tok, end_tok)  # type: ignore

    def _skip_label_decl(self) -> None:
        self.expect(TokenType.KEYWORD, "label")
        while not self.is_at_end() and not self.check(TokenType.SYMBOL, ";"):
            self.consume()
        self.expect(TokenType.SYMBOL, ";")

    def _is_section_keyword(self) -> bool:
        if not self.check(TokenType.KEYWORD):
            return False
        return self.peek().value.lower() in (
            "var", "const", "type", "label", "uses", "begin", "end",
            "procedure", "function", "constructor", "destructor",
            "interface", "implementation",
        )

    def _parse_const_section(self) -> None:
        self.expect(TokenType.KEYWORD, "const")
        while not self.is_at_end() and not self._is_section_keyword():
            start_tok = self.expect(TokenType.IDENTIFIER)
            type_hint: Optional[TypeNode] = None
            if self.match(TokenType.SYMBOL, ":"):
                type_hint = self._parse_type()
            self.expect(TokenType.SYMBOL, "=")
            val = self.parse_expression()
            end_tok = self.expect(TokenType.SYMBOL, ";")

            var_node = VariableNode(
                name=start_tok.value,
                type_hint=type_hint,
                initial_value=val,
                is_mutable=False,
            )
            self._span(var_node, start_tok, end_tok)
            stmt = self._span(
                StatementNode(type=StatementType.VAR_DECL, target=var_node, value=val),
                start_tok,
                end_tok,
            )
            self._pending_nodes.append(stmt)
    def _parse_var_section(self) -> None:
        self.expect(TokenType.KEYWORD, "var")
        while not self.is_at_end() and not self._is_section_keyword():
            names: List[Token] = [self.expect(TokenType.IDENTIFIER)]
            while self.match(TokenType.SYMBOL, ","):
                names.append(self.expect(TokenType.IDENTIFIER))
            self.expect(TokenType.SYMBOL, ":")
            var_type = self._parse_type()
            init_val: Optional[BaseExpression] = None
            if self.match(TokenType.SYMBOL, "="):
                init_val = self.parse_expression()
            end_tok = self.expect(TokenType.SYMBOL, ";")

            for n_tok in names:
                v_node = VariableNode(
                    name=n_tok.value,
                    type_hint=var_type,
                    initial_value=init_val,
                    is_mutable=True,
                )
                self._span(v_node, n_tok, end_tok)
                stmt = self._span(
                    StatementNode(type=StatementType.VAR_DECL, target=v_node, value=init_val),
                    n_tok,
                    end_tok,
                )
                self._pending_nodes.append(stmt)

    def _parse_type_section(self) -> None:
        self.expect(TokenType.KEYWORD, "type")
        while not self.is_at_end() and not self._is_section_keyword():
            name_tok = self.expect(TokenType.IDENTIFIER)
            self.expect(TokenType.SYMBOL, "=")

            if self.check(TokenType.KEYWORD, "record") or self.check(TokenType.KEYWORD, "class"):
                self._pending_nodes.append(self._parse_record_or_class(name_tok))
            elif self.check(TokenType.SYMBOL, "("):
                self._pending_nodes.append(self._parse_enum_type(name_tok))
            else:
                self._parse_type()
                self.expect(TokenType.SYMBOL, ";")

    def _parse_record_or_class(self, name_tok: Token) -> ClassNode:
        kind_tok = self.consume()  # 'record' or 'class'
        is_record = kind_tok.value.lower() == "record"

        base_types: List[TypeNode] = []
        if not is_record and self.match(TokenType.SYMBOL, "("):
            while not self.is_at_end() and not self.check(TokenType.SYMBOL, ")"):
                base_types.append(self._parse_type())
                if not self.match(TokenType.SYMBOL, ","):
                    break
            self.expect(TokenType.SYMBOL, ")")

        body: List[ASTNode] = []
        current_access = AccessLevel.PUBLIC
        access_map = {
            "public": AccessLevel.PUBLIC,
            "private": AccessLevel.PRIVATE,
            "protected": AccessLevel.PROTECTED,
            "published": AccessLevel.PUBLIC,
        }

        while not self.is_at_end() and not self.check(TokenType.KEYWORD, "end"):
            if self.check(TokenType.KEYWORD) and self.peek().value.lower() in access_map:
                current_access = access_map[self.consume().value.lower()]
                continue

            if self.check(TokenType.KEYWORD) and self.peek().value.lower() in (
                "procedure", "function", "constructor", "destructor",
            ):
                method = self._parse_subprogram(default_access=current_access, is_in_class=True)
                body.append(method)
                continue

            # Field declaration: `x, y: Real;`
            field_names: List[Token] = [self.expect(TokenType.IDENTIFIER)]
            while self.match(TokenType.SYMBOL, ","):
                field_names.append(self.expect(TokenType.IDENTIFIER))
            self.expect(TokenType.SYMBOL, ":")
            f_type = self._parse_type()
            end_semi = self.expect(TokenType.SYMBOL, ";")

            for f_tok in field_names:
                prop = PropertyNode(
                    name=f_tok.value,
                    type_hint=f_type,
                    access=current_access,
                    is_instance_level=True,
                    is_class_level=False,
                )
                self._span(prop, f_tok, end_semi)
                body.append(prop)

        end_kw = self.expect(TokenType.KEYWORD, "end")
        end_semi = self.expect(TokenType.SYMBOL, ";")

        node = ClassNode(
            name=name_tok.value,
            base_types=base_types,
            is_value_type=is_record,
            body=body,
            specifiers=[kind_tok.value.lower()],
        )
        return self._span(node, name_tok, end_semi)  # type: ignore

    def _parse_enum_type(self, name_tok: Token) -> EnumNode:
        self.expect(TokenType.SYMBOL, "(")
        members: List[VariableNode] = []
        while not self.is_at_end() and not self.check(TokenType.SYMBOL, ")"):
            m_tok = self.expect(TokenType.IDENTIFIER)
            init_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None
            m_node = VariableNode(name=m_tok.value, initial_value=init_val, is_mutable=False)
            self._span(m_node, m_tok)
            members.append(m_node)
            if not self.match(TokenType.SYMBOL, ","):
                break
        self.expect(TokenType.SYMBOL, ")")
        end_semi = self.expect(TokenType.SYMBOL, ";")
        node = EnumNode(name=name_tok.value, members=members)
        return self._span(node, name_tok, end_semi)  # type: ignore

    def _parse_type(self) -> TypeNode:
        start_tok = self.peek()
        # Array type: `array[1..10] of Integer` or `array of String`
        if self.match(TokenType.KEYWORD, "array"):
            if self.match(TokenType.SYMBOL, "["):
                while not self.is_at_end() and not self.check(TokenType.SYMBOL, "]"):
                    self.consume()
                self.expect(TokenType.SYMBOL, "]")
            self.expect(TokenType.KEYWORD, "of")
            elem_type = self._parse_type()
            return self._span(TypeNode(name="array", arguments=[elem_type]), start_tok)  # type: ignore

        # Set type: `set of Char` or `set of TColor`
        if self.match(TokenType.KEYWORD, "set"):
            self.expect(TokenType.KEYWORD, "of")
            elem_type = self._parse_type()
            return self._span(TypeNode(name="set", arguments=[elem_type]), start_tok)  # type: ignore

        ptr_depth = 1 if self.match(TokenType.SYMBOL, "^") else 0
        ident = self.expect(TokenType.IDENTIFIER)
        is_prim = ident.value.lower() in PASCAL_PRIMITIVES
        return self._span(TypeNode(name=ident.value, is_primitive=is_prim, pointer_depth=ptr_depth), start_tok)  # type: ignore

    # =====================================================================
    # PROCEDURES, FUNCTIONS, CONSTRUCTORS & DESTRUCTORS
    # =====================================================================

    def _parse_subprogram(
        self,
        default_access: AccessLevel = AccessLevel.PUBLIC,
        is_in_class: bool = False,
        is_nested: bool = False,
    ) -> MethodNode:
        kind_tok = self.consume()  # procedure, function, constructor, destructor
        kind = kind_tok.value.lower()

        name_tok = self.expect(TokenType.IDENTIFIER)
        name = name_tok.value
        # Qualified method implementation: `procedure TGoblin.Attack;`
        if self.match(TokenType.SYMBOL, "."):
            method_tok = self.expect(TokenType.IDENTIFIER)
            name = f"{name}.{method_tok.value}"

        params: List[VariableNode] = []
        if self.match(TokenType.SYMBOL, "("):
            if not self.check(TokenType.SYMBOL, ")"):
                while True:
                    # Optional parameter modifier: `var`, `const`, `out`
                    is_mut = True
                    if self.check(TokenType.KEYWORD) and self.peek().value.lower() in ("var", "const"):
                        mod_kw = self.consume().value.lower()
                        is_mut = mod_kw == "var"

                    p_names: List[Token] = [self.expect(TokenType.IDENTIFIER)]
                    while self.match(TokenType.SYMBOL, ","):
                        p_names.append(self.expect(TokenType.IDENTIFIER))
                    self.expect(TokenType.SYMBOL, ":")
                    p_type = self._parse_type()
                    default_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None

                    for pn in p_names:
                        p_node = VariableNode(
                            name=pn.value,
                            type_hint=p_type,
                            initial_value=default_val,
                            is_mutable=is_mut,
                        )
                        self._span(p_node, pn)
                        params.append(p_node)

                    if not self.match(TokenType.SYMBOL, ";"):
                        break
            self.expect(TokenType.SYMBOL, ")")

        ret_type: Optional[TypeNode] = None
        if kind == "function" and self.match(TokenType.SYMBOL, ":"):
            ret_type = self._parse_type()

        self.expect(TokenType.SYMBOL, ";")

        # Skip trailing directives like `virtual;`, `override;`, `overload;`
        while self.check(TokenType.KEYWORD) and self.peek().value.lower() in ("virtual", "override", "static"):
            self.consume()
            self.expect(TokenType.SYMBOL, ";")

        # Interface declaration inside `class` / `unit interface` has no `begin` body
        if is_in_class and not (
            self.check(TokenType.KEYWORD)
            and self.peek().value.lower() in ("var", "const", "type", "label", "begin")
        ):
            node = MethodNode(
                name=name,
                parameters=params,
                return_type=ret_type,
                body=[],
                access=default_access,
                is_instance_level=True,
                is_global=False,
                is_constructor=(kind == "constructor"),
            )
            return self._span(node, kind_tok)  # type: ignore

        # Local declarations (`var`, `const`, `type`, `label`, nested `procedure`/`function`) before `begin`
        local_decls: List[ASTNode] = []
        while not self.is_at_end() and not self.check(TokenType.KEYWORD, "begin"):
            if self.check(TokenType.KEYWORD, "var"):
                self._parse_var_section()
                while self._pending_nodes:
                    local_decls.append(self._pending_nodes.pop(0))
            elif self.check(TokenType.KEYWORD, "const"):
                self._parse_const_section()
                while self._pending_nodes:
                    local_decls.append(self._pending_nodes.pop(0))
            elif self.check(TokenType.KEYWORD, "label"):
                self._skip_label_decl()
            elif self.check(TokenType.KEYWORD) and self.peek().value.lower() in ("procedure", "function"):
                local_decls.append(self._parse_subprogram(is_nested=True))
            else:
                break

        body = local_decls + self._parse_compound_block()
        self.expect(TokenType.SYMBOL, ";")

        node = MethodNode(
            name=name,
            parameters=params,
            return_type=ret_type,
            body=body,
            access=default_access,
            is_instance_level=("." in name),
            is_global=(not is_nested and "." not in name),
            is_constructor=(kind == "constructor"),
        )
        return self._span(node, kind_tok)  # type: ignore


    # =====================================================================
    # COMPOUND BLOCKS (BEGIN..END) & STATEMENTS
    # =====================================================================

    def _parse_compound_block(self) -> List[ASTNode]:
        """Parses `begin stmt1; stmt2; end` with per-statement error recovery."""
        self.expect(TokenType.KEYWORD, "begin")
        self.push_scope(Scope.BLOCK)
        stmts: List[ASTNode] = []
        try:
            while not self.is_at_end() and not self.check(TokenType.KEYWORD, "end"):
                if self.match(TokenType.SYMBOL, ";"):
                    continue
                try:
                    stmt = self._parse_statement()
                    if stmt is not None:
                        stmts.append(stmt)
                except ParseError as e:
                    self.record_error(e.message, e.token)
                    self.synchronize(stop_symbols=(";",))
                self.match(TokenType.SYMBOL, ";")
        finally:
            self.pop_scope()

        self.expect(TokenType.KEYWORD, "end")
        return stmts

    def _parse_statement(self) -> Optional[ASTNode]:
        if self.check(TokenType.KEYWORD, "begin"):
            nested = self._parse_compound_block()
            return StatementNode(type=StatementType.IF, condition=LiteralNode(value=True, raw_type="bool"), body=nested)

        # Label prefix: `10: x := 1;` or `loop_start: x := 1;`
        if (self.check(TokenType.INT) or self.check(TokenType.IDENTIFIER)) and self.peek(1).value == ":":
            lbl_tok = self.consume()
            self.consume()  # ':'
            if lbl_tok.type == TokenType.INT:
                target: ASTNode = LiteralNode(value=int(lbl_tok.value, 0), raw_type="int")
            else:
                target = VariableNode(name=lbl_tok.value)
            self._span(target, lbl_tok)
            return self._span(StatementNode(type=StatementType.LABEL, target=target), lbl_tok)

        tok = self.peek()
        kw = tok.value.lower() if tok.type == TokenType.KEYWORD else ""

        if kw == "if":
            return self._parse_if()
        if kw == "case":
            return self._parse_case()
        if kw == "while":
            return self._parse_while()
        if kw == "for":
            return self._parse_for()
        if kw == "repeat":
            return self._parse_repeat()
        if kw == "goto":
            return self._parse_goto()
        if kw == "exit":
            self.consume()
            val: Optional[BaseExpression] = None
            if self.match(TokenType.SYMBOL, "("):
                if not self.check(TokenType.SYMBOL, ")"):
                    val = self.parse_expression()
                self.expect(TokenType.SYMBOL, ")")
            return self._span(StatementNode(type=StatementType.RETURN, value=val), tok)
        if kw == "break":
            self.consume()
            return self._span(StatementNode(type=StatementType.BREAK), tok)
        if kw == "continue":
            self.consume()
            return self._span(StatementNode(type=StatementType.CONTINUE), tok)

        return self._parse_assign_or_call()

    def _parse_single_or_compound_body(self) -> List[ASTNode]:
        if self.check(TokenType.KEYWORD, "begin"):
            return self._parse_compound_block()
        stmt = self._parse_statement()
        return [stmt] if stmt is not None else []

    def _parse_if(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "if")
        cond = self.parse_expression()
        self.expect(TokenType.KEYWORD, "then")
        body = self._parse_single_or_compound_body()

        else_body: List[ASTNode] = []
        if self.match(TokenType.KEYWORD, "else"):
            else_body = self._parse_single_or_compound_body()

        node = StatementNode(type=StatementType.IF, condition=cond, body=body, else_body=else_body)
        return self._span(node, start_tok)  # type: ignore

    def _parse_case(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "case")
        cond = self.parse_expression()
        self.expect(TokenType.KEYWORD, "of")

        cases: List[StatementNode] = []
        else_body: List[ASTNode] = []
        while not self.is_at_end() and not self.check(TokenType.KEYWORD, "end"):
            if self.match(TokenType.SYMBOL, ";"):
                continue
            if self.match(TokenType.KEYWORD, "else"):
                else_body = self._parse_single_or_compound_body()
                self.match(TokenType.SYMBOL, ";")
                break

            label_tok = self.peek()
            cond_items: List[BaseExpression] = [self.parse_expression()]
            while self.match(TokenType.SYMBOL, ","):
                cond_items.append(self.parse_expression())
            self.expect(TokenType.SYMBOL, ":")
            c_body = self._parse_single_or_compound_body()
            self.match(TokenType.SYMBOL, ";")

            for cv in cond_items:
                c_node = StatementNode(type=StatementType.CASE, condition=cv, body=c_body)
                cases.append(self._span(c_node, label_tok))  # type: ignore

        end_tok = self.expect(TokenType.KEYWORD, "end")
        sw_node = StatementNode(type=StatementType.SWITCH, condition=cond, body=cases, else_body=else_body)
        return self._span(sw_node, start_tok, end_tok)  # type: ignore


    def _parse_while(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "while")
        cond = self.parse_expression()
        self.expect(TokenType.KEYWORD, "do")
        body = self._parse_single_or_compound_body()
        node = StatementNode(type=StatementType.WHILE, condition=cond, body=body)
        return self._span(node, start_tok)  # type: ignore

    def _parse_for(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "for")
        var_tok = self.expect(TokenType.IDENTIFIER)
        self.expect(TokenType.SYMBOL, ":=")
        start_val = self.parse_expression()

        is_downto = bool(self.match(TokenType.KEYWORD, "downto"))
        if not is_downto:
            self.expect(TokenType.KEYWORD, "to")
        end_val = self.parse_expression()
        self.expect(TokenType.KEYWORD, "do")
        body = self._parse_single_or_compound_body()

        var_node = VariableNode(name=var_tok.value, initial_value=start_val)
        self._span(var_node, var_tok)
        init_stmt = StatementNode(type=StatementType.VAR_DECL, target=var_node, value=start_val)
        cmp_op = ">=" if is_downto else "<="
        step_op = "-=" if is_downto else "+="
        cond_expr = BinaryOpNode(op=cmp_op, left=VariableNode(name=var_tok.value), right=end_val)
        step_expr = BinaryOpNode(op=step_op, left=VariableNode(name=var_tok.value), right=LiteralNode(value=1, raw_type="int"))

        node = StatementNode(
            type=StatementType.FOR,
            target=init_stmt,
            condition=cond_expr,
            update=step_expr,
            body=body,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_repeat(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "repeat")
        body: List[ASTNode] = []
        while not self.is_at_end() and not self.check(TokenType.KEYWORD, "until"):
            if self.match(TokenType.SYMBOL, ";"):
                continue
            stmt = self._parse_statement()
            if stmt is not None:
                body.append(stmt)
            self.match(TokenType.SYMBOL, ";")
        self.expect(TokenType.KEYWORD, "until")
        cond = self.parse_expression()
        neg_cond = UnaryOpNode(op="not", operand=cond, is_postfix=False)
        node = StatementNode(type=StatementType.WHILE, condition=neg_cond, body=body)
        return self._span(node, start_tok)  # type: ignore

    def _parse_goto(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "goto")
        if self.check(TokenType.INT):
            lbl_tok = self.consume()
            target: ASTNode = LiteralNode(value=int(lbl_tok.value, 0), raw_type="int")
        else:
            lbl_tok = self.expect(TokenType.IDENTIFIER)
            target = VariableNode(name=lbl_tok.value)
        self._span(target, lbl_tok)
        return self._span(StatementNode(type=StatementType.GOTO, target=target), start_tok)  # type: ignore

    def _parse_postfix(self) -> BaseExpression:
        expr = super()._parse_postfix()
        while self.check(TokenType.SYMBOL) and self.peek().value == "^":
            op_tok = self.consume()
            un = UnaryOpNode(op="^", operand=expr, is_postfix=True)
            expr = self._span(un, op_tok)  # type: ignore
        return expr

    def _parse_unary(self) -> BaseExpression:
        tok = self.peek()
        if tok.type == TokenType.KEYWORD and tok.value.lower() == "not":
            self.consume()
            operand = self.parse_expression(min_prec=5)
            return self._span(UnaryOpNode(op="not", operand=operand, is_postfix=False), tok)  # type: ignore
        if tok.type == TokenType.SYMBOL and tok.value == "@":
            self.consume()
            operand = self._parse_unary()
            return self._span(UnaryOpNode(op="@", operand=operand, is_postfix=False), tok)  # type: ignore
        return super()._parse_unary()

    def _parse_assign_or_call(self) -> StatementNode:
        start_tok = self.peek()
        expr = self.parse_expression()
        if self.match(TokenType.SYMBOL, ":="):
            val = self.parse_expression()
            return self._span(StatementNode(type=StatementType.ASSIGN, operator=":=", target=expr, value=val), start_tok)  # type: ignore
        if isinstance(expr, VariableNode) and expr.name.lower() in (
            "writeln", "write", "readln", "read", "halt", "clrscr", "randomize"
        ):
            args: List[BaseExpression] = []
            while (
                not self.is_at_end()
                and not self.check(TokenType.SYMBOL, ";")
                and not (self.check(TokenType.KEYWORD) and self.peek().value.lower() in ("end", "else"))
            ):
                if self.match(TokenType.SYMBOL, ","):
                    continue
                args.append(self.parse_expression())
            call = CallNode(callee=expr, arguments=args)
            self._span(call, start_tok)
            return self._span(StatementNode(type=StatementType.EXPR, value=call), start_tok)  # type: ignore
        return self._span(StatementNode(type=StatementType.EXPR, value=expr), start_tok)  # type: ignore
