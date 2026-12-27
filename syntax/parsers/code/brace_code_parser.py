from __future__ import annotations

from typing import List, Optional, Set

from syntax.ast.nodes import (
    ASTNode,
    BaseExpression,
    GenericNode,
    StatementNode,
    StatementType,
    TypeNode,
    VariableNode
)
from syntax.lexer.base_lexer import Token, TokenType
from syntax.parsers.code.base_code_parser import BaseCodeParser, DeclPrefix, ParseError, Scope

class BraceCodeParser(BaseCodeParser):
    """Shared base parser for C-family curly-brace languages (C++, Java, Kotlin, Swift, JS)."""

    MODIFIER_KEYWORDS: Set[str] = {
        "public", "private", "protected", "internal", "fileprivate", "open",
        "static", "final", "const", "abstract", "virtual", "override",
        "async", "export", "extern", "inline", "constexpr", "data", "sealed",
    }

    PRIMITIVE_TYPES: Set[str] = {
        "void", "int", "float", "double", "char", "bool", "boolean",
        "byte", "short", "long", "unsigned", "signed", "auto", "var", "let",
        "String", "Int", "Float", "Double", "Boolean", "Unit", "Any",
    }

    def __init__(self, tokens: List[Token], file_path: str = "", source_text: str = ""):
        super().__init__(tokens, file_path=file_path, source_text=source_text)
        # Counter for splitting '>>' tokens when closing nested generics like List<List<Int>>
        self._pending_gt: int = 0

    # =====================================================================
    # ANGLE BRACKET HELPERS (SOLVING '>>' IN NESTED TEMPLATES/GENERICS)
    # =====================================================================

    def _check_closing_angle(self) -> bool:
        """True if the next token is '>' or '>>' (or we have a buffered '>')."""
        if self._pending_gt > 0:
            return True
        return self.check(TokenType.SYMBOL, ">") or self.check(TokenType.SYMBOL, ">>")

    def _consume_closing_angle(self) -> Token:
        """Consumes a single '>'; splits '>>' into two virtual '>' tokens."""
        if self._pending_gt > 0:
            self._pending_gt -= 1
            return self.tokens[max(0, self.pos - 1)]

        tok = self.peek()
        if tok.type == TokenType.SYMBOL and tok.value == ">":
            return self.consume()
        if tok.type == TokenType.SYMBOL and tok.value == ">>":
            self.consume()
            self._pending_gt = 1
            return tok

        raise ParseError(f"Expected '>' to close generic arguments, got '{tok.value}'", tok)

    # =====================================================================
    # PREFIX ACCUMULATION (ANNOTATIONS, MODIFIERS, GENERICS)
    # =====================================================================

    def collect_prefix(self) -> DeclPrefix:
        """Accumulates @Annotations and access/storage modifiers before a declaration."""
        prefix = DeclPrefix(start_token=self.peek())
        if self.check(TokenType.SYMBOL, "@"):
            prefix.annotations = self.parse_annotations()

        while not self.is_at_end():
            tok = self.peek()
            if tok.type == TokenType.KEYWORD and tok.value in self.MODIFIER_KEYWORDS:
                prefix.modifiers.append(self.consume().value)
            else:
                break
        return prefix

    def parse_generic_params(self) -> List[GenericNode]:
        """Parses generic type parameters like <T, K : Comparable>."""
        generics: List[GenericNode] = []
        if not self.match(TokenType.SYMBOL, "<"):
            return generics

        if not self._check_closing_angle():
            while True:
                start_tok = self.peek()
                # Skip optional C++ 'typename' / 'class' or Kotlin 'in' / 'out'
                if self.check(TokenType.KEYWORD) and self.peek().value in ("typename", "class", "in", "out"):
                    self.consume()

                name_tok = self.expect(TokenType.IDENTIFIER, error_msg="Expected generic parameter name")
                bound: Optional[TypeNode] = None
                if self.match(TokenType.SYMBOL, ":") or self.match(TokenType.KEYWORD, "extends"):
                    bound = self.parse_type()

                gen = GenericNode(name=name_tok.value, bound=bound)
                self._span(gen, start_tok)
                generics.append(gen)

                if not self.match(TokenType.SYMBOL, ","):
                    break
                if self._check_closing_angle():
                    break

        self._consume_closing_angle()
        return generics

    def parse_type(self) -> TypeNode:
        """Parses types with namespaces, nested generics <A, B<C>>, pointers *, refs &, and ?."""
        start_tok = self.peek()

        # Handle C++ multi-word primitives like 'unsigned long long' or 'const int'
        is_const = bool(self.match(TokenType.KEYWORD, "const"))
        name_parts: List[str] = []

        if self.check(TokenType.KEYWORD) and self.peek().value in self.PRIMITIVE_TYPES:
            name_parts.append(self.consume().value)
            while self.check(TokenType.KEYWORD) and self.peek().value in ("int", "long", "short", "char", "double"):
                name_parts.append(self.consume().value)
        else:
            first_ident = self.expect(TokenType.IDENTIFIER, error_msg="Expected type name")
            name_parts.append(first_ident.value)
            # Support dotted or :: qualified types: std::vector, java.util.List
            while self.check(TokenType.SYMBOL) and self.peek().value in (".", "::"):
                sep = self.consume().value
                part = self.expect(TokenType.IDENTIFIER)
                name_parts.append(f"{sep}{part.value}")

        full_name = "".join(name_parts) if any(s in "".join(name_parts) for s in (".", "::")) else " ".join(name_parts)

        # Nested generic type arguments: <int, std::vector<float>>
        type_args: List[TypeNode] = []
        if self.match(TokenType.SYMBOL, "<"):
            if not self._check_closing_angle():
                while True:
                    type_args.append(self.parse_type())
                    if not self.match(TokenType.SYMBOL, ","):
                        break
                    if self._check_closing_angle():
                        break
            self._consume_closing_angle()

        # C++ pointers (*), references (&), and Kotlin/Swift nullability (?)
        pointer_depth = 0
        is_reference = False
        is_nullable = False

        while not self.is_at_end():
            if self.match(TokenType.SYMBOL, "*"):
                pointer_depth += 1
            elif self.match(TokenType.SYMBOL, "&"):
                is_reference = True
            elif self.match(TokenType.SYMBOL, "?"):
                is_nullable = True
            elif self.match(TokenType.KEYWORD, "const"):
                is_const = True
            else:
                break

        _ = is_const  # Reserved for future const-qualifier metadata
        node = TypeNode(
            name=full_name,
            arguments=type_args,
            is_primitive=(full_name in self.PRIMITIVE_TYPES),
            is_nullable=is_nullable,
            pointer_depth=pointer_depth,
            is_reference=is_reference,
        )
        return self._span(node, start_tok)  # type: ignore

    # =====================================================================
    # BRACE BLOCKS & SHARED CONTROL FLOW (IF, WHILE, FOR, RETURN)
    # =====================================================================

    def parse_brace_block(self, scope: Scope) -> List[ASTNode]:
        """Parses a '{ ... }' block with per-statement error recovery."""
        self.expect(TokenType.SYMBOL, "{", error_msg="Expected '{' to start block")
        self.push_scope(scope)
        statements: List[ASTNode] = []
        try:
            while not self.is_at_end() and (not self.check(TokenType.SYMBOL, "}") or getattr(self, "_pending_items", None)):
                if not getattr(self, "_pending_items", None) and self.match(TokenType.SYMBOL, ";"):
                    continue
                try:
                    stmt = self.parse_block_item()
                    if stmt is not None:
                        statements.append(stmt)
                except ParseError as e:
                    self.record_error(e.message, e.token)
                    self.synchronize(stop_symbols=(";", "}"))
        finally:
            self.pop_scope()

        self.expect(TokenType.SYMBOL, "}", error_msg="Expected '}' to close block")
        return statements


    def parse_block_item(self) -> Optional[ASTNode]:
        """Override in language subclasses to parse declarations or statements inside a block."""
        return self.parse_common_statement()

    def parse_common_statement(self) -> Optional[ASTNode]:
        """Parses control-flow statements shared across C++, Java, Kotlin, Swift, and JS."""
        tok = self.peek()

        # Labeled statement inside a function/block: `loop_start:` (C++/Java) or `loop_start@` (Kotlin)
        if (
            self.current_scope in (Scope.FUNCTION, Scope.BLOCK)
            and tok.type == TokenType.IDENTIFIER
            and self.peek(1).type == TokenType.SYMBOL
            and self.peek(1).value in (":", "@")
        ):
            label_tok = self.consume()
            self.consume()  # ':' or '@'
            lbl = VariableNode(name=label_tok.value)
            self._span(lbl, label_tok)
            return self._span(StatementNode(type=StatementType.LABEL, target=lbl), label_tok)

        if tok.type == TokenType.KEYWORD:
            if tok.value == "if":
                return self.parse_if()
            if tok.value == "while":
                return self.parse_while()
            if tok.value == "for":
                return self.parse_for()
            if tok.value == "return":
                return self.parse_return()
            if tok.value == "goto":
                self.consume()
                target_tok = self.expect(TokenType.IDENTIFIER)
                self.match(TokenType.SYMBOL, ";")
                target_var = VariableNode(name=target_tok.value)
                self._span(target_var, target_tok)
                return self._span(StatementNode(type=StatementType.GOTO, target=target_var), tok)
            if tok.value in ("break", "continue"):
                self.consume()
                target_label: Optional[VariableNode] = None
                # Support Kotlin `break@outer` or Java `break outer;`
                if self.match(TokenType.SYMBOL, "@") or (
                    self.check(TokenType.IDENTIFIER) and self.peek().line == tok.line
                ):
                    lbl_tok = self.expect(TokenType.IDENTIFIER)
                    target_label = VariableNode(name=lbl_tok.value)
                    self._span(target_label, lbl_tok)
                self.match(TokenType.SYMBOL, ";")
                st_type = StatementType.BREAK if tok.value == "break" else StatementType.CONTINUE
                return self._span(StatementNode(type=st_type, target=target_label), tok)

        return None


    def _parse_condition_and_body(self, scope: Scope = Scope.BLOCK) -> tuple[BaseExpression, List[ASTNode]]:
        """Parses '(cond) { ... }' or 'cond { ... }' (supports both C-style and Swift/Kotlin)."""
        has_parens = bool(self.match(TokenType.SYMBOL, "("))
        cond = self.parse_expression()
        if has_parens:
            self.expect(TokenType.SYMBOL, ")")

        if self.check(TokenType.SYMBOL, "{"):
            body = self.parse_brace_block(scope)
        else:
            # Single-statement body without braces (e.g. `if (x > 0) return x;`)
            single = self.parse_block_item()
            body = [single] if single is not None else []
        return cond, body

    def parse_if(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "if")
        cond, body = self._parse_condition_and_body(Scope.BLOCK)

        else_body: List[ASTNode] = []
        if self.match(TokenType.KEYWORD, "else"):
            if self.check(TokenType.KEYWORD, "if"):
                else_body = [self.parse_if()]
            elif self.check(TokenType.SYMBOL, "{"):
                else_body = self.parse_brace_block(Scope.BLOCK)
            else:
                single = self.parse_block_item()
                else_body = [single] if single is not None else []

        node = StatementNode(
            type=StatementType.IF,
            condition=cond,
            body=body,
            else_body=else_body,
        )
        return self._span(node, start_tok)  # type: ignore

    def parse_while(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "while")
        cond, body = self._parse_condition_and_body(Scope.BLOCK)
        node = StatementNode(type=StatementType.WHILE, condition=cond, body=body)
        return self._span(node, start_tok)  # type: ignore

    def parse_for(self) -> StatementNode:
        """Supports both foreach (`for (x in list)` / `for (int x : list)`) and C-style `for (init; cond; step)`."""
        start_tok = self.expect(TokenType.KEYWORD, "for")
        has_parens = bool(self.match(TokenType.SYMBOL, "("))

        # Check for foreach vs C-style for
        init_stmt = self.parse_for_init() if not self.check(TokenType.SYMBOL, ";") else None

        # Foreach loop: `for (item in collection)` or `for (item : collection)` or `for (item of collection)`
        if self.check(TokenType.KEYWORD, "in") or self.check(TokenType.KEYWORD, "of") or self.check(TokenType.SYMBOL, ":"):
            self.consume()
            collection = self.parse_expression()
            if has_parens:
                self.expect(TokenType.SYMBOL, ")")
            body = self.parse_brace_block(Scope.BLOCK) if self.check(TokenType.SYMBOL, "{") else []
            node = StatementNode(
                type=StatementType.FOREACH,
                target=init_stmt,  # type: ignore
                collection=collection,
                body=body,
            )
            return self._span(node, start_tok)  # type: ignore

        # C-style for(init; cond; update)
        self.expect(TokenType.SYMBOL, ";")
        cond = self.parse_expression() if not self.check(TokenType.SYMBOL, ";") else None
        self.expect(TokenType.SYMBOL, ";")
        update = self.parse_expression() if not self.check(TokenType.SYMBOL, ")") else None
        if has_parens:
            self.expect(TokenType.SYMBOL, ")")

        if self.check(TokenType.SYMBOL, "{"):
            body = self.parse_brace_block(Scope.BLOCK)
        else:
            single = self.parse_block_item()
            body = [single] if single is not None else []

        node = StatementNode(
            type=StatementType.FOR,
            target=init_stmt,  # type: ignore
            condition=cond,
            update=update,
            body=body,
        )
        return self._span(node, start_tok)  # type: ignore

    def parse_for_init(self) -> Optional[ASTNode]:
        """Hook for subclasses to parse typed variable declarations in `for (int i = 0; ...)`."""
        return self.parse_expression(min_prec=8)

    def parse_return(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "return")
        val: Optional[BaseExpression] = None
        if not self.check(TokenType.SYMBOL, ";") and not self.check(TokenType.SYMBOL, "}") and not self.is_at_end():
            val = self.parse_expression()
        self.match(TokenType.SYMBOL, ";")
        node = StatementNode(type=StatementType.RETURN, value=val)
        return self._span(node, start_tok)  # type: ignore
