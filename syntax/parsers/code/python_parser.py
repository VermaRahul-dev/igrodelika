from __future__ import annotations

from typing import List, Optional

from syntax.ast.nodes import (
    AccessLevel,
    AccessNode,
    AnnotationNode,
    ASTNode,
    BaseExpression,
    ClassNode,
    CommentNode,
    ImportNode,
    LiteralNode,
    MethodNode,
    PropertyNode,
    StatementNode,
    StatementType,
    TypeNode,
    VariableNode,TupleNode, TernaryOpNode
)
from syntax.lexer.base_lexer import Token, TokenType
from syntax.parsers.code.base_code_parser import BaseCodeParser, ParseError, Scope


PYTHON_PRIMITIVES = {"int", "float", "str", "bool", "bytes", "None", "Any", "object"}

class PythonParser(BaseCodeParser):
    """Parser for Python scripts producing canonical Igrodelika UAST."""

    def parse_top_level(self) -> Optional[ASTNode]:
        return self._parse_statement_or_decl()

    # =====================================================================
    # BLOCKS & DOCSTRINGS
    # =====================================================================

    def _parse_block(self, scope: Scope) -> List[ASTNode]:
        """Parses an indented Python suite: ':' NEWLINE INDENT ... DEDENT."""
        self.expect(TokenType.SYMBOL, ":")
        while self.match(TokenType.NEWLINE):
            pass
        self.expect(TokenType.INDENT, error_msg="Expected an indented block")

        self.push_scope(scope)
        statements: List[ASTNode] = []
        try:
            while not self.is_at_end() and not self.check(TokenType.DEDENT):
                if self.match(TokenType.NEWLINE):
                    continue
                try:
                    stmt = self._parse_statement_or_decl()
                    if stmt is not None:
                        statements.append(stmt)
                except ParseError as e:
                    self.record_error(e.message, e.token)
                    while not self.is_at_end() and self.peek().type not in (TokenType.NEWLINE, TokenType.DEDENT):
                        self.consume()
                while self.match(TokenType.NEWLINE):
                    pass
        finally:
            self.pop_scope()

        self.expect(TokenType.DEDENT)
        return statements


    def _extract_docstring(self, body: List[ASTNode]) -> Optional[CommentNode]:
        """Extracts leading string literal in module/class/function body as a CommentNode."""
        if not body:
            return None
        first = body[0]
        if (
            isinstance(first, StatementNode)
            and first.type == StatementType.EXPR
            and isinstance(first.value, LiteralNode)
            and first.value.raw_type == "string"
        ):
            body.pop(0)
            raw = str(first.value.value)
            # Strip quotes ("""...""" or '...' or "...")
            if raw.startswith(('"""', "'''")) and len(raw) >= 6:
                clean = raw[3:-3].strip()
                doc_type = "block"
            else:
                clean = raw[1:-1].strip()
                doc_type = "inline"
            return CommentNode(
                text=clean,
                type=doc_type,
                is_doc=True,
                line_number=first.line_number,
                col_offset=first.col_offset,
                pos=first.pos,
                pos_after=first.pos_after,
            )
        return None

    # =====================================================================
    # DECLARATIONS: IMPORTS, CLASSES, FUNCTIONS
    # =====================================================================

    def _parse_statement_or_decl(self) -> Optional[ASTNode]:
        annotations: List[AnnotationNode] = []
        if self.check(TokenType.SYMBOL, "@"):
            annotations = self.parse_annotations()

        tok = self.peek()

        if tok.type == TokenType.KEYWORD:
            if tok.value in ("import", "from"):
                if annotations:
                    self.record_error("Decorators cannot be applied to import statements", tok)
                return self._parse_import()

            if tok.value == "class":
                return self._parse_class(annotations)

            if tok.value == "def":
                return self._parse_function(annotations)

            if annotations:
                self.record_error(f"Decorators cannot be applied to '{tok.value}'", tok)

            if tok.value == "if":
                return self._parse_if()
            if tok.value == "while":
                return self._parse_while()
            if tok.value == "for":
                return self._parse_for()
            if tok.value == "return":
                return self._parse_return()
            if tok.value == "pass":
                self.consume()
                self.match(TokenType.NEWLINE)
                return self._span(StatementNode(type=StatementType.PASS), tok)
            if tok.value == "break":
                self.consume()
                self.match(TokenType.NEWLINE)
                return self._span(StatementNode(type=StatementType.BREAK), tok)
            if tok.value == "continue":
                self.consume()
                self.match(TokenType.NEWLINE)
                return self._span(StatementNode(type=StatementType.CONTINUE), tok)

        if annotations:
            self.record_error("Unexpected decorator before statement", tok)

        return self._parse_assign_or_expr()

    def _parse_import(self) -> ImportNode:
        start_tok = self.consume()  # 'import' or 'from'
        if start_tok.value == "import":
            mod_name = self._parse_dotted_name()
            alias = None
            if self.match(TokenType.KEYWORD, "as"):
                alias = self.expect(TokenType.IDENTIFIER).value
            self.match(TokenType.NEWLINE)
            node = ImportNode(module=mod_name, alias=alias)
            return self._span(node, start_tok)  # type: ignore

        # 'from module import a, b as c'
        is_local = False
        while self.match(TokenType.SYMBOL, "."):
            is_local = True
        mod_name = self._parse_dotted_name() if self.check(TokenType.IDENTIFIER) else ""
        self.expect(TokenType.KEYWORD, "import")

        items: List[str] = []
        single_alias: Optional[str] = None
        if self.match(TokenType.SYMBOL, "*"):
            items.append("*")
        else:
            while True:
                item_name = self.expect(TokenType.IDENTIFIER).value
                if self.match(TokenType.KEYWORD, "as"):
                    as_name = self.expect(TokenType.IDENTIFIER).value
                    items.append(item_name)
                    if len(items) == 1:
                        single_alias = as_name
                else:
                    items.append(item_name)
                if not self.match(TokenType.SYMBOL, ","):
                    break
        self.match(TokenType.NEWLINE)
        node = ImportNode(module=mod_name, items=items, alias=single_alias, is_local=is_local)
        return self._span(node, start_tok)  # type: ignore


    def _parse_dotted_name(self) -> str:
        parts = [self.expect(TokenType.IDENTIFIER).value]
        while self.match(TokenType.SYMBOL, "."):
            parts.append(self.expect(TokenType.IDENTIFIER).value)
        return ".".join(parts)

    def _parse_class(self, annotations: List[AnnotationNode]) -> ClassNode:
        start_tok = self.expect(TokenType.KEYWORD, "class")
        name = self.expect(TokenType.IDENTIFIER).value

        base_types: List[TypeNode] = []
        if self.match(TokenType.SYMBOL, "("):
            if not self.check(TokenType.SYMBOL, ")"):
                while True:
                    base_types.append(self._parse_type_hint())
                    if not self.match(TokenType.SYMBOL, ","):
                        break
                    if self.check(TokenType.SYMBOL, ")"):
                        break
            self.expect(TokenType.SYMBOL, ")")

        body = self._parse_block(Scope.CLASS)
        docstring = self._extract_docstring(body)
        is_frozen = any("dataclass" in a.name for a in annotations)
        self._collect_instance_properties(body)

        node = ClassNode(
            name=name,
            base_types=base_types,
            body=body,
            is_frozen=is_frozen,
            docstring=docstring,
            annotations=annotations,
        )

        return self._span(node, start_tok)  # type: ignore

    def _parse_function(self, annotations: List[AnnotationNode]) -> MethodNode:
        start_tok = self.expect(TokenType.KEYWORD, "def")
        name = self.expect(TokenType.IDENTIFIER).value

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
        if self.match(TokenType.SYMBOL, "->"):
            return_type = self._parse_type_hint()

        in_class = self.current_scope == Scope.CLASS
        body = self._parse_block(Scope.FUNCTION)
        docstring = self._extract_docstring(body)

        ann_names = {a.name for a in annotations}
        is_static = "staticmethod" in ann_names
        is_class_level = "classmethod" in ann_names
        is_instance_level = in_class and not is_static and not is_class_level
        first_is_this = bool(params and params[0].name in ("self", "cls"))

        access = AccessLevel.PUBLIC
        if name.startswith("__") and not name.endswith("__"):
            access = AccessLevel.PRIVATE
        elif name.startswith("_"):
            access = AccessLevel.PROTECTED

        node = MethodNode(
            name=name,
            parameters=params,
            return_type=return_type,
            body=body,
            docstring=docstring,
            annotations=annotations,
            access=access,
            is_static=is_static,
            is_class_level=is_class_level,
            is_instance_level=is_instance_level,
            is_global=(self.current_scope == Scope.MODULE),
            is_constructor=(in_class and name == "__init__"),
            first_param_is_this=first_is_this,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_param(self) -> VariableNode:
        start_tok = self.peek()
        is_vararg = False
        is_kwarg = False

        if self.match(TokenType.SYMBOL, "**"):
            is_kwarg = True
        elif self.match(TokenType.SYMBOL, "*"):
            is_vararg = True

        name_tok = self.expect(TokenType.IDENTIFIER)
        type_hint: Optional[TypeNode] = None
        if self.match(TokenType.SYMBOL, ":"):
            type_hint = self._parse_type_hint()

        default_val: Optional[BaseExpression] = None
        if self.match(TokenType.SYMBOL, "="):
            default_val = self.parse_expression()

        node = VariableNode(
            name=name_tok.value,
            type_hint=type_hint,
            initial_value=default_val,
            is_vararg=is_vararg,
            is_kwarg=is_kwarg,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_type_hint(self) -> TypeNode:
        """Parses Python type annotations like int, list[str], dict[str, Any], Optional[int]."""
        start_tok = self.peek()
        if self.match(TokenType.KEYWORD, "None"):
            return self._span(TypeNode(name="None", is_primitive=True), start_tok)  # type: ignore

        name = self._parse_dotted_name()
        args: List[TypeNode] = []
        if self.match(TokenType.SYMBOL, "["):
            if not self.check(TokenType.SYMBOL, "]"):
                while True:
                    args.append(self._parse_type_hint())
                    if not self.match(TokenType.SYMBOL, ","):
                        break
                    if self.check(TokenType.SYMBOL, "]"):
                        break
            self.expect(TokenType.SYMBOL, "]")

        node = TypeNode(
            name=name,
            arguments=args,
            is_primitive=(name in PYTHON_PRIMITIVES),
        )
        return self._span(node, start_tok)  # type: ignore

    # =====================================================================
    # CONTROL FLOW & STATEMENTS
    # =====================================================================

    def _parse_if(self) -> StatementNode:
        start_tok = self.consume()  # 'if' or 'elif'
        cond = self.parse_expression()
        body = self._parse_block(Scope.BLOCK)

        while self.match(TokenType.NEWLINE):
            pass

        else_body: List[ASTNode] = []
        if self.check(TokenType.KEYWORD, "elif"):
            else_body = [self._parse_if()]
        elif self.match(TokenType.KEYWORD, "else"):
            else_body = self._parse_block(Scope.BLOCK)

        node = StatementNode(
            type=StatementType.IF,
            condition=cond,
            body=body,
            else_body=else_body,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_while(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "while")
        cond = self.parse_expression()
        body = self._parse_block(Scope.BLOCK)
        node = StatementNode(type=StatementType.WHILE, condition=cond, body=body)
        return self._span(node, start_tok)  # type: ignore

    def _parse_for(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "for")
        target = self.parse_expression(min_prec=8)  # Stop before 'in' (precedence 7)
        self.expect(TokenType.KEYWORD, "in")
        collection = self.parse_expression()
        body = self._parse_block(Scope.BLOCK)

        node = StatementNode(
            type=StatementType.FOREACH,
            target=target,
            collection=collection,
            body=body,
        )
        return self._span(node, start_tok)  # type: ignore


    def _parse_return(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "return")
        val: Optional[BaseExpression] = None
        if not self.check(TokenType.NEWLINE) and not self.is_at_end():
            val = self.parse_expression()
        self.match(TokenType.NEWLINE)
        node = StatementNode(type=StatementType.RETURN, value=val)
        return self._span(node, start_tok)  # type: ignore

    def _parse_assign_or_expr(self) -> ASTNode:
        start_tok = self.peek()
        expr = self.parse_expression()

        # Tuple unpacking on the left side: `x, y = 10, 20`
        if self.match(TokenType.SYMBOL, ","):
            elements: List[BaseExpression] = [expr]
            while not self.is_at_end() and not self.check(TokenType.NEWLINE):
                if self.check(TokenType.SYMBOL) and self.peek().value in ("=", ":"):
                    break
                elements.append(self.parse_expression())
                if not self.match(TokenType.SYMBOL, ","):
                    break
            tup = TupleNode(elements=elements)
            self._span(tup, start_tok)
            expr = tup

        # Type-annotated variable/field declaration: x: int = 10 or hp: int
        if isinstance(expr, VariableNode) and self.match(TokenType.SYMBOL, ":"):
            type_hint = self._parse_type_hint()
            init_val: Optional[BaseExpression] = None
            if self.match(TokenType.SYMBOL, "="):
                init_val = self.parse_expression()
            self.match(TokenType.NEWLINE)

            if self.current_scope == Scope.CLASS:
                prop = PropertyNode(
                    name=expr.name,
                    type_hint=type_hint,
                    initial_value=init_val,
                    is_class_level=True,
                    is_instance_level=False,
                )
                return self._span(prop, start_tok)

            var_node = VariableNode(
                name=expr.name,
                type_hint=type_hint,
                initial_value=init_val,
            )
            self._span(var_node, start_tok)
            stmt = StatementNode(type=StatementType.VAR_DECL, target=var_node, value=init_val)
            return self._span(stmt, start_tok)

        # Standard or augmented assignment: x = 10, x, y = 10, 20, self.hp -= damage
        assign_ops = ("=", "+=", "-=", "*=", "/=", "%=", "//=", "**=", "&=", "|=", "^=", "<<=", ">>=")
        if self.check(TokenType.SYMBOL) and self.peek().value in assign_ops:
            op = self.consume().value
            val = self.parse_expression()

            # Implicit tuple on the right side: `x, y = 10, 20`
            if self.match(TokenType.SYMBOL, ","):
                rhs_elems: List[BaseExpression] = [val]
                while not self.is_at_end() and not self.check(TokenType.NEWLINE):
                    rhs_elems.append(self.parse_expression())
                    if not self.match(TokenType.SYMBOL, ","):
                        break
                rhs_tup = TupleNode(elements=rhs_elems)
                rhs_tup.line_number, rhs_tup.col_offset = val.line_number, val.col_offset
                rhs_tup.pos, rhs_tup.pos_after = val.pos, rhs_elems[-1].pos_after
                val = rhs_tup

            self.match(TokenType.NEWLINE)

            if self.current_scope == Scope.CLASS and isinstance(expr, VariableNode):
                prop = PropertyNode(
                    name=expr.name,
                    initial_value=val,
                    is_class_level=True,
                    is_instance_level=False,
                )
                return self._span(prop, start_tok)

            stmt = StatementNode(
                type=StatementType.ASSIGN,
                operator=op,
                target=expr,
                value=val,
            )
            return self._span(stmt, start_tok)

        self.match(TokenType.NEWLINE)
        stmt = StatementNode(type=StatementType.EXPR, value=expr)
        return self._span(stmt, start_tok)

    def _collect_instance_properties(self, body: List[ASTNode]) -> None:
        """Promotes `self.field = val` inside `__init__` into instance-level PropertyNodes on the class."""
        existing_props = {node.name for node in body if isinstance(node, PropertyNode)}
        init_method = next(
            (node for node in body if isinstance(node, MethodNode) and node.is_constructor),
            None,
        )
        if not init_method:
            return

        new_props: List[PropertyNode] = []
        for stmt in init_method.body:
            if not isinstance(stmt, StatementNode):
                continue
            # Case 1: self.hp = 100
            if (
                stmt.type == StatementType.ASSIGN
                and isinstance(stmt.target, AccessNode)
                and isinstance(stmt.target.object, VariableNode)
                and stmt.target.object.name == "self"
            ):
                prop_name = stmt.target.property
                if prop_name not in existing_props:
                    existing_props.add(prop_name)
                    new_props.append(
                        PropertyNode(
                            name=prop_name,
                            initial_value=stmt.value,
                            is_class_level=False,
                            is_instance_level=True,
                            line_number=stmt.line_number,
                            col_offset=stmt.col_offset,
                            pos=stmt.pos,
                            pos_after=stmt.pos_after,
                        )
                    )

        # Insert collected instance properties right before __init__
        if new_props:
            init_idx = body.index(init_method)
            body[init_idx:init_idx] = new_props


    def synchronize(self, stop_symbols: tuple[str, ...] = (";", "}")) -> None:
        """Python-aware error recovery: skips broken indented blocks back to module/top-level keywords."""
        top_keywords = {"def", "class", "import", "from", "if", "while", "for", "return"}
        while not self.is_at_end():
            tok = self.peek()
            # Stop at top-level structural keywords when at module/class indent boundary
            if tok.type == TokenType.KEYWORD and tok.value in top_keywords and self.current_scope == Scope.MODULE:
                return
            if tok.type == TokenType.DEDENT:
                self.consume()
                if self.current_scope == Scope.MODULE:
                    return
            self.consume()

    def _parse_primary(self) -> BaseExpression:
        # Поддержка Python `lambda a, b=1, *args, **kwargs: expr`
        tok = self.peek()
        if tok.type in (TokenType.KEYWORD, TokenType.IDENTIFIER) and tok.value == "lambda":
            start_tok = self.consume()
            params: List[VariableNode] = []
            if not self.check(TokenType.SYMBOL, ":"):
                while True:
                    p_tok = self.peek()
                    is_kwarg = bool(self.match(TokenType.SYMBOL, "**"))
                    is_vararg = False if is_kwarg else bool(self.match(TokenType.SYMBOL, "*"))
                    name_tok = self.expect(TokenType.IDENTIFIER)
                    default_val: Optional[BaseExpression] = None
                    if self.match(TokenType.SYMBOL, "="):
                        default_val = self.parse_expression()
                    p_node = VariableNode(
                        name=name_tok.value,
                        initial_value=default_val,
                        is_vararg=is_vararg,
                        is_kwarg=is_kwarg,
                    )
                    self._span(p_node, p_tok)
                    params.append(p_node)
                    if not self.match(TokenType.SYMBOL, ","):
                        break
                    if self.check(TokenType.SYMBOL, ":"):
                        break
            colon_tok = self.expect(TokenType.SYMBOL, ":")
            body_expr = self.parse_expression()
            ret_stmt = StatementNode(type=StatementType.RETURN, value=body_expr)
            self._span(ret_stmt, colon_tok)
            fn_node = MethodNode(
                name="lambda",
                parameters=params,
                body=[ret_stmt],
                is_global=False,
            )
            return self._span(fn_node, start_tok)  # type: ignore

        return super()._parse_primary()





    def parse_expression(self, min_prec: int = 1) -> BaseExpression:
        expr = super().parse_expression(min_prec=min_prec)
        # Python postfix conditional expression: `true_expr if cond else false_expr`
        if min_prec <= 1 and self.match(TokenType.KEYWORD, "if"):
            cond = self.parse_expression(min_prec=1)
            self.expect(TokenType.KEYWORD, "else")
            false_expr = self.parse_expression(min_prec=1)
            node = TernaryOpNode(condition=cond, true_expr=expr, false_expr=false_expr)
            node.line_number, node.col_offset = expr.line_number, expr.col_offset
            node.pos, node.pos_after = expr.pos, false_expr.pos_after
            return node
        return expr
