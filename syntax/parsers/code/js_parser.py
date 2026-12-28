from __future__ import annotations

from typing import List, Optional

from syntax.ast.nodes import (
    AccessLevel,
    ASTNode,
    BaseExpression,
    ClassNode,
    ImportNode,
    MethodNode,
    NewNode,
    PropertyNode,
    StatementNode,
    StatementType,
    TypeNode,
    UnaryOpNode,
    VariableNode,DictNode, ListNode,BinaryOpNode, CallNode, LiteralNode
)
from syntax.lexer.base_lexer import Token, TokenType
from syntax.parsers.code.base_code_parser import DeclPrefix, ParseError, Scope
from syntax.parsers.code.brace_code_parser import BraceCodeParser

class JsParser(BraceCodeParser):
    """Parser for JavaScript (ES6+) source files producing canonical Igrodelika UAST."""

    MODIFIER_KEYWORDS = {"export", "static", "async"}
    KEYWORD_ARG_SEP: tuple[str, ...] = ()

    def parse_top_level(self) -> Optional[ASTNode]:
        return self.parse_block_item()

    def parse_block_item(self) -> Optional[ASTNode]:
        # 1. ES6 Imports at module scope
        if self.current_scope == Scope.MODULE and self.check(TokenType.KEYWORD, "import"):
            return self._parse_import()

        # 2. Accumulate modifiers: `export`, `default`, `static`, `async`
        prefix = self.collect_prefix()
        if self.match(TokenType.KEYWORD, "default"):
            prefix.modifiers.append("default")

        tok = self.peek()

        # 3. Class declaration: `class Goblin extends Enemy { ... }`
        if tok.type == TokenType.KEYWORD and tok.value == "class":
            return self._parse_class(prefix)

        # 4. Standalone function declaration: `async function update(dt) { ... }`
        if tok.type == TokenType.KEYWORD and tok.value == "function":
            return self._parse_function(prefix)

        # 5. Variable declarations: `const`, `let`, `var`
        if tok.type == TokenType.KEYWORD and tok.value in ("const", "let", "var"):
            return self._parse_var_decl(prefix)

        # 6. Class body members (methods, constructor, fields, `#privateField`)
        if self.current_scope == Scope.CLASS:
            return self._parse_class_member(prefix)

        # 7. Control flow statements (if, while, for, return, break, continue)
        if prefix.is_empty():
            ctrl = self.parse_common_statement()
            if ctrl is not None:
                return ctrl

        if not prefix.is_empty():
            raise ParseError(f"Unexpected modifiers {prefix.modifiers} before expression", tok)

        # 8. Assignment or standalone expression statement
        return self._parse_assign_or_expr()

    # =====================================================================
    # IMPORTS & CLASSES
    # =====================================================================

    def _parse_import(self) -> ImportNode:
        start_tok = self.expect(TokenType.KEYWORD, "import")
        items: List[str] = []
        alias: Optional[str] = None

        # Side-effect import: `import './init.js';`
        if self.check(TokenType.STRING):
            mod_str = self.consume().value.strip("\"'`")
            self.match(TokenType.SYMBOL, ";")
            node = ImportNode(module=mod_str, is_local=mod_str.startswith("."))
            return self._span(node, start_tok)  # type: ignore

        # Default import: `import Goblin from './goblin.js'`
        if self.check(TokenType.IDENTIFIER):
            alias = self.consume().value
            self.match(TokenType.SYMBOL, ",")

        # Namespace import: `import * as Utils from './utils.js'`
        if self.match(TokenType.SYMBOL, "*"):
            self.expect(TokenType.KEYWORD, "as")
            alias = self.expect(TokenType.IDENTIFIER).value
        # Named imports: `import { A, B as C } from './mod.js'`
        elif self.match(TokenType.SYMBOL, "{"):
            while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}"):
                item_name = self.expect(TokenType.IDENTIFIER).value
                if self.match(TokenType.KEYWORD, "as"):
                    as_name = self.expect(TokenType.IDENTIFIER).value
                    items.append(f"{item_name} as {as_name}")
                else:
                    items.append(item_name)
                if not self.match(TokenType.SYMBOL, ","):
                    break
            self.expect(TokenType.SYMBOL, "}")

        self.expect(TokenType.KEYWORD, "from")
        mod_tok = self.expect(TokenType.STRING)
        mod_name = mod_tok.value.strip("\"'`")
        self.match(TokenType.SYMBOL, ";")

        node = ImportNode(
            module=mod_name,
            items=items,
            alias=alias,
            is_local=mod_name.startswith("."),
        )
        return self._span(node, start_tok, mod_tok)  # type: ignore

    def _parse_class(self, prefix: DeclPrefix) -> ClassNode:
        start_tok = self.expect(TokenType.KEYWORD, "class")
        name = self.expect(TokenType.IDENTIFIER).value

        base_types: List[TypeNode] = []
        if self.match(TokenType.KEYWORD, "extends"):
            base_types.append(self.parse_type())

        body = self.parse_brace_block(Scope.CLASS)
        node = ClassNode(
            name=name,
            base_types=base_types,
            body=body,
            specifiers=prefix.modifiers,
            annotations=prefix.annotations,
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_class_member(self, prefix: DeclPrefix) -> ASTNode:
        """Parses JS class methods, `constructor(...)`, and class fields (`hp = 100`, `#secret = 1`)."""
        start_tok = prefix.start_token or self.peek()
        is_private = bool(self.match(TokenType.SYMBOL, "#"))
        access = AccessLevel.PRIVATE if is_private else AccessLevel.PUBLIC
        is_static = "static" in prefix.modifiers

        # Method or constructor name (`constructor` can be IDENTIFIER or KEYWORD)
        if self.check(TokenType.IDENTIFIER) or self.check(TokenType.KEYWORD, "constructor"):
            name_tok = self.consume()
        else:
            raise ParseError(f"Expected class member name, got '{self.peek().value}'", self.peek())

        name = name_tok.value

        # Method / constructor: `name(...) { ... }`
        if self.check(TokenType.SYMBOL, "("):
            params = self._parse_param_list()
            body = self.parse_brace_block(Scope.FUNCTION)
            is_ctor = name == "constructor"
            node = MethodNode(
                name=name,
                parameters=params,
                body=body,
                annotations=prefix.annotations,
                access=access,
                is_static=is_static,
                is_class_level=is_static,
                is_instance_level=(not is_static),
                is_constructor=is_ctor,
            )
            return self._span(node, start_tok)  # type: ignore

        # Class field: `hp = 100;` or `static MAX_HP = 200;`
        init_val: Optional[BaseExpression] = None
        if self.match(TokenType.SYMBOL, "="):
            init_val = self.parse_expression()
        self.match(TokenType.SYMBOL, ";")

        prop = PropertyNode(
            name=name,
            initial_value=init_val,
            access=access,
            is_static=is_static,
            is_class_level=is_static,
            is_instance_level=(not is_static),
            annotations=prefix.annotations,
        )
        return self._span(prop, start_tok)  # type: ignore

    # =====================================================================
    # FUNCTIONS, PARAMETERS & VARIABLES (CONST / LET / VAR)
    # =====================================================================

    def _parse_function(self, prefix: DeclPrefix) -> MethodNode:
        start_tok = self.expect(TokenType.KEYWORD, "function")
        self.match(TokenType.SYMBOL, "*")  # Optional generator `function*`
        name = self.expect(TokenType.IDENTIFIER).value
        params = self._parse_param_list()
        return_type: Optional[TypeNode] = None
        if self.match(TokenType.SYMBOL, ":"):
            return_type = self.parse_type()
        body = self.parse_brace_block(Scope.FUNCTION)

        node = MethodNode(
            name=name,
            parameters=params,
            return_type=return_type,
            body=body,
            annotations=prefix.annotations,
            access=AccessLevel.PUBLIC,
            is_static="static" in prefix.modifiers,
            is_instance_level=False,
            is_global=(self.current_scope == Scope.MODULE),
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore
    
    def _parse_param_list(self) -> List[VariableNode]:
        self.expect(TokenType.SYMBOL, "(")
        params: List[VariableNode] = []
        if not self.check(TokenType.SYMBOL, ")"):
            while True:
                p_start = self.peek()
                is_vararg = bool(self.match(TokenType.SYMBOL, "..."))
                name_tok = self.expect(TokenType.IDENTIFIER)
                self.match(TokenType.SYMBOL, "?")  # Optional TS param `x?: number`
                type_hint: Optional[TypeNode] = None
                if self.match(TokenType.SYMBOL, ":"):
                    type_hint = self.parse_type()
                default_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None

                p_node = VariableNode(
                    name=name_tok.value,
                    type_hint=type_hint,
                    initial_value=default_val,
                    is_vararg=is_vararg,
                )
                self._span(p_node, p_start)
                params.append(p_node)

                if not self.match(TokenType.SYMBOL, ","):
                    break
                if self.check(TokenType.SYMBOL, ")"):
                    break
        self.expect(TokenType.SYMBOL, ")")
        return params

    def _parse_var_decl(self, prefix: DeclPrefix) -> StatementNode:
        kw_tok = self.consume()  # 'const', 'let', or 'var'
        is_mutable = kw_tok.value != "const"
        start_tok = prefix.start_token or kw_tok

        # 1. Array destructuring: `const [a, b] = arr;`
        if self.match(TokenType.SYMBOL, "["):
            elements: List[BaseExpression] = []
            while not self.is_at_end() and not self.check(TokenType.SYMBOL, "]"):
                if self.match(TokenType.SYMBOL, ","):
                    continue
                self.match(TokenType.SYMBOL, "...")
                elem_tok = self.expect(TokenType.IDENTIFIER)
                v_elem = VariableNode(name=elem_tok.value, is_mutable=is_mutable)
                self._span(v_elem, elem_tok)
                elements.append(v_elem)
                if not self.match(TokenType.SYMBOL, ","):
                    break
            self.expect(TokenType.SYMBOL, "]")
            self.expect(TokenType.SYMBOL, "=")
            init_val = self.parse_expression()
            self.match(TokenType.SYMBOL, ";")

            lst = ListNode(elements=elements)
            self._span(lst, start_tok)
            stmt = StatementNode(type=StatementType.VAR_DECL, target=lst, value=init_val)
            return self._span(stmt, start_tok)  # type: ignore

        # 2. Object destructuring: `const { x, y: posY } = obj;`
        if self.match(TokenType.SYMBOL, "{"):
            entries: List[tuple[BaseExpression, BaseExpression]] = []
            while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}"):
                self.match(TokenType.SYMBOL, "...")
                key_tok = self.expect(TokenType.IDENTIFIER)
                key_var = VariableNode(name=key_tok.value, is_mutable=is_mutable)
                self._span(key_var, key_tok)
                if self.match(TokenType.SYMBOL, ":"):
                    alias_tok = self.expect(TokenType.IDENTIFIER)
                    val_var = VariableNode(name=alias_tok.value, is_mutable=is_mutable)
                    self._span(val_var, alias_tok)
                else:
                    val_var = key_var
                entries.append((key_var, val_var))
                if not self.match(TokenType.SYMBOL, ","):
                    break
            self.expect(TokenType.SYMBOL, "}")
            self.expect(TokenType.SYMBOL, "=")
            init_val = self.parse_expression()
            self.match(TokenType.SYMBOL, ";")

            dct = DictNode(keys=[k for k, _ in entries], values=[v for _, v in entries])
            self._span(dct, start_tok)
            stmt = StatementNode(type=StatementType.VAR_DECL, target=dct, value=init_val)
            return self._span(stmt, start_tok)  # type: ignore

        # 3. Single or comma-separated variables: `let a = 1, b = 2, c;`
        items: List[VariableNode] = []
        while True:
            name_tok = self.expect(TokenType.IDENTIFIER)
            type_hint: Optional[TypeNode] = None
            if self.match(TokenType.SYMBOL, ":"):
                type_hint = self.parse_type()
            init_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None
            v_node = VariableNode(
                name=name_tok.value,
                type_hint=type_hint,
                initial_value=init_val,
                is_mutable=is_mutable,
            )
            self._span(v_node, name_tok)
            items.append(v_node)
            if not self.match(TokenType.SYMBOL, ","):
                break

        end_tok = self.peek() if self.check(TokenType.SYMBOL, ";") else None
        self.match(TokenType.SYMBOL, ";")
        return self.build_var_decl(items, start_tok, end_tok)


    # =====================================================================
    # JS HOOKS: FOR-INIT, NEW, TYPEOF / AWAIT & ASSIGNMENTS
    # =====================================================================

    def parse_for_init(self) -> Optional[ASTNode]:
        """Handles `for (let i = 0; ...)` and `for (const item of items)`."""
        if self.check(TokenType.KEYWORD) and self.peek().value in ("const", "let", "var"):
            kw_tok = self.consume()
            is_mutable = kw_tok.value != "const"
            name_tok = self.expect(TokenType.IDENTIFIER)
            init_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None
            var_node = VariableNode(name=name_tok.value, initial_value=init_val, is_mutable=is_mutable)
            self._span(var_node, kw_tok)
            return self._span(StatementNode(type=StatementType.VAR_DECL, target=var_node, value=init_val), kw_tok)
        return super().parse_for_init()

    def _parse_unary(self) -> BaseExpression:
        tok = self.peek()
        if tok.type == TokenType.KEYWORD and tok.value in ("typeof", "await", "delete", "void"):
            self.consume()
            operand = self._parse_unary()
            node = UnaryOpNode(op=tok.value, operand=operand, is_postfix=False)
            return self._span(node, tok)  # type: ignore
        return super()._parse_unary()

    def _parse_primary(self) -> BaseExpression:
        if self.check(TokenType.KEYWORD, "new"):
            start_tok = self.consume()
            type_ref = self.parse_type()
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

        assign_ops = ("=", "+=", "-=", "*=", "/=", "%=", "**=", "<<=", ">>=", "&=", "|=", "^=")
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
        # Nullish coalescing operator: `a ?? b`
        if min_prec <= 1 and self.match(TokenType.SYMBOL, "??"):
            right = self.parse_expression(min_prec=1)
            node = BinaryOpNode(left=expr, op="??", right=right)
            node.line_number, node.col_offset = expr.line_number, expr.col_offset
            node.pos, node.pos_after = expr.pos, right.pos_after
            return node
        # Arrow function: `x => expr` or `(a, b) => { ... }`
        if min_prec <= 1 and self.match(TokenType.SYMBOL, "=>"):
            if self.check(TokenType.SYMBOL, "{"):
                self.parse_brace_block(Scope.FUNCTION)
            else:
                _ = self.parse_expression(min_prec=1)
            call = CallNode(callee=VariableNode(name="arrow"), arguments=[])
            call.line_number, call.col_offset = expr.line_number, expr.col_offset
            call.pos, call.pos_after = expr.pos, self.tokens[max(0, self.pos - 1)].end
            return call
        return expr

    def parse_type(self) -> TypeNode:
        if self.check(TokenType.KEYWORD) and self.peek().value in ("null", "undefined"):
            tok = self.consume()
            node = TypeNode(name=tok.value, is_primitive=True, is_nullable=True)
            return self._span(node, tok)  # type: ignore

        t = super().parse_type()
        while self.match(TokenType.SYMBOL, "|"):
            other = self.parse_type()
            if other.name in ("null", "undefined", "None"):
                t.is_nullable = True
            else:
                t.name = f"{t.name} | {other.name}"
        return t
