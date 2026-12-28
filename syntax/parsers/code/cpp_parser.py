from __future__ import annotations

from typing import List, Optional

from syntax.ast.nodes import (
    AccessLevel,
    AccessSpecifierNode,
    ASTNode,
    BaseExpression,
    ClassNode,
    DirectiveNode,
    EnumNode,
    ImportNode,
    MethodNode,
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

class CppParser(BraceCodeParser):
    """Parser for C++ and C-like shader scripts producing canonical Igrodelika UAST."""

    KEYWORD_ARG_SEP = ()

    def __init__(self, tokens: List[Token], file_path: str = "", source_text: str = ""):
        super().__init__(tokens, file_path=file_path, source_text=source_text)
        self._current_class_name: Optional[str] = None
        self._current_access: AccessLevel = AccessLevel.PUBLIC
        self._pending_items: List[ASTNode] = []

    def parse_top_level(self) -> Optional[ASTNode]:
        return self.parse_block_item()

    def parse_block_item(self) -> Optional[ASTNode]:
        if self._pending_items:
            return self._pending_items.pop(0)

        # 1. Preprocessor / shader directives: #include, #version, #pragma, #define
        if self.check(TokenType.SYMBOL, "#"):
            return self._parse_directive()

        # 2. C++ access labels inside a class/struct body: `public:`, `private:`, `protected:`
        if (
            self.current_scope == Scope.CLASS
            and self.check(TokenType.KEYWORD)
            and self.peek().value in ("public", "private", "protected")
            and self.peek(1).value == ":"
        ):
            tok = self.consume()
            self.consume()  # ':'
            level_map = {
                "public": AccessLevel.PUBLIC,
                "private": AccessLevel.PRIVATE,
                "protected": AccessLevel.PROTECTED,
            }
            self._current_access = level_map[tok.value]
            node = AccessSpecifierNode(access=self._current_access)
            return self._span(node, tok)

        # 2.5. C/C++ goto and statement labels (`goto end;` / `end:`)
        if (
            self.current_scope in (Scope.FUNCTION, Scope.BLOCK)
            and self.peek().value == "goto"
            and self.peek(1).type == TokenType.IDENTIFIER
        ):
            goto_tok = self.consume()
            lbl_tok = self.consume()
            end_tok = self.expect(TokenType.SYMBOL, ";")
            lbl_node = VariableNode(name=lbl_tok.value)
            self._span(lbl_node, lbl_tok)
            stmt = StatementNode(type=StatementType.GOTO, target=lbl_node)
            return self._span(stmt, goto_tok, end_tok)

        if (
            self.current_scope == Scope.FUNCTION
            and self.check(TokenType.IDENTIFIER)
            and self.peek(1).value == ":"
        ):
            lbl_tok = self.consume()
            colon_tok = self.consume()
            lbl_node = VariableNode(name=lbl_tok.value)
            self._span(lbl_node, lbl_tok)
            stmt = StatementNode(type=StatementType.LABEL, target=lbl_node)
            return self._span(stmt, lbl_tok, colon_tok)

        # 3. Accumulate prefix: @annotations, `template <...>`, modifiers (`static`, `virtual`, `const`)
        prefix = self.collect_prefix()
        if self.match(TokenType.KEYWORD, "template"):
            prefix.generics = self.parse_generic_params()
            extra = self.collect_prefix()
            prefix.modifiers.extend(extra.modifiers)
            prefix.annotations.extend(extra.annotations)

        tok = self.peek()

        # 4. Namespace / using / class / struct / enum
        if tok.type == TokenType.KEYWORD:
            if tok.value == "namespace":
                return self._parse_namespace()
            if tok.value == "using":
                return self._parse_using()
            if tok.value in ("class", "struct"):
                return self._parse_class(prefix)
            if tok.value == "enum":
                return self._parse_enum(prefix)

        # 5. Control flow statements (if, while, for, return, break, continue)
        if prefix.is_empty():
            ctrl = self.parse_common_statement()
            if ctrl is not None:
                return ctrl

        # 6. Constructor or destructor inside a class: `Enemy(int hp) { ... }` or `~Enemy() { ... }`
        if self.current_scope == Scope.CLASS and self._current_class_name:
            if self.match(TokenType.SYMBOL, "~"):
                dtor_name = "~" + self.expect(TokenType.IDENTIFIER).value
                return self._parse_function_tail(prefix, return_type=None, name=dtor_name, start_tok=tok)
            if self.check(TokenType.IDENTIFIER, self._current_class_name) and self.peek(1).value == "(":
                ctor_tok = self.consume()
                return self._parse_function_tail(
                    prefix, return_type=None, name=ctor_tok.value, start_tok=ctor_tok, is_ctor=True
                )

        # 7. Speculative declaration (Function/Method or Variable/Property): `Type Name(...)` or `Type Name = ...;`
        decl = self.try_parse(lambda: self._parse_typed_declaration(prefix))
        if decl is not None:
            return decl

        if not prefix.is_empty():
            raise ParseError(f"Unexpected modifiers {prefix.modifiers} before expression", tok)

        # 8. Assignment or standalone expression statement
        return self._parse_assign_or_expr()


    # =====================================================================
    # DIRECTIVES, NAMESPACES, CLASSES & ENUMS
    # =====================================================================

    def _parse_directive(self) -> ASTNode:
        hash_tok = self.consume()  # '#'
        name_tok = self.consume()  # 'include', 'version', 'pragma', 'if', etc.
        directive_name = name_tok.value

        # Special handling for `#include <header>` and `#include "local.h"` -> ImportNode
        if directive_name == "include":
            if self.check(TokenType.STRING):
                str_tok = self.consume()
                mod_name = str_tok.value.strip('"')
                node = ImportNode(module=mod_name, is_local=True)
                return self._span(node, hash_tok, str_tok)
            if self.match(TokenType.SYMBOL, "<"):
                parts: List[str] = []
                end_tok = hash_tok
                while not self.is_at_end() and not self.check(TokenType.SYMBOL, ">") and self.peek().line == hash_tok.line:
                    end_tok = self.consume()
                    parts.append(end_tok.value)
                if self.check(TokenType.SYMBOL, ">"):
                    end_tok = self.consume()
                node = ImportNode(module="".join(parts), is_local=False)
                return self._span(node, hash_tok, end_tok)

        # Generic directive (#version 330 core, #define MAX_HP 100, #pragma once)
        arg_tokens: List[Token] = []
        while not self.is_at_end() and self.peek().line == hash_tok.line:
            arg_tokens.append(self.consume())

        raw_args = " ".join(t.value for t in arg_tokens)
        end_tok = arg_tokens[-1] if arg_tokens else name_tok
        d_node = DirectiveNode(name=directive_name, raw_args=raw_args)
        return self._span(d_node, hash_tok, end_tok)

    def _parse_namespace(self) -> ClassNode:
        start_tok = self.expect(TokenType.KEYWORD, "namespace")
        name = self.expect(TokenType.IDENTIFIER).value
        body = self.parse_brace_block(Scope.MODULE)
        node = ClassNode(name=name, body=body, specifiers=["namespace"])
        return self._span(node, start_tok)  # type: ignore

    def _parse_using(self) -> ImportNode:
        start_tok = self.expect(TokenType.KEYWORD, "using")
        self.match(TokenType.KEYWORD, "namespace")
        parts = [self.expect(TokenType.IDENTIFIER).value]
        while self.match(TokenType.SYMBOL, "::"):
            parts.append(self.expect(TokenType.IDENTIFIER).value)
        end_tok = self.expect(TokenType.SYMBOL, ";")
        node = ImportNode(module="::".join(parts))
        return self._span(node, start_tok, end_tok)  # type: ignore

    def _parse_class(self, prefix: DeclPrefix) -> ClassNode:
        start_tok = self.consume()  # 'class' or 'struct'
        is_struct = start_tok.value == "struct"
        name = self.expect(TokenType.IDENTIFIER).value

        base_types: List[TypeNode] = []
        if self.match(TokenType.SYMBOL, ":"):
            while True:
                # Skip optional inheritance access specifier: `public BaseClass`
                if self.check(TokenType.KEYWORD) and self.peek().value in ("public", "private", "protected", "virtual"):
                    self.consume()
                base_types.append(self.parse_type())
                if not self.match(TokenType.SYMBOL, ","):
                    break

        prev_class = self._current_class_name
        prev_access = self._current_access
        self._current_class_name = name
        self._current_access = AccessLevel.PUBLIC if is_struct else AccessLevel.PRIVATE

        try:
            body = self.parse_brace_block(Scope.CLASS)
        finally:
            self._current_class_name = prev_class
            self._current_access = prev_access

        self.match(TokenType.SYMBOL, ";")  # C++ requires trailing ';' after class/struct definition
        node = ClassNode(
            name=name,
            base_types=base_types,
            is_value_type=is_struct,
            generics=prefix.generics,
            body=body,
            specifiers=prefix.modifiers,
            annotations=prefix.annotations,
        )
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    def _parse_enum(self, prefix: DeclPrefix) -> EnumNode:
        start_tok = self.expect(TokenType.KEYWORD, "enum")
        self.match(TokenType.KEYWORD, "class")  # Support `enum class Color`
        name = self.expect(TokenType.IDENTIFIER).value

        base_types: List[TypeNode] = []
        if self.match(TokenType.SYMBOL, ":"):
            base_types.append(self.parse_type())

        self.expect(TokenType.SYMBOL, "{")
        members: List[VariableNode] = []
        while not self.is_at_end() and not self.check(TokenType.SYMBOL, "}"):
            m_tok = self.expect(TokenType.IDENTIFIER)
            init_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None
            m_node = VariableNode(name=m_tok.value, initial_value=init_val, is_mutable=False)
            self._span(m_node, m_tok)
            members.append(m_node)
            if not self.match(TokenType.SYMBOL, ","):
                break
        self.expect(TokenType.SYMBOL, "}")
        self.match(TokenType.SYMBOL, ";")

        node = EnumNode(name=name, members=members, base_types=base_types, annotations=prefix.annotations)
        return self._span(node, prefix.start_token or start_tok)  # type: ignore

    # =====================================================================
    # FUNCTIONS, METHODS, FIELDS & VARIABLES
    # =====================================================================

    def _parse_typed_declaration(self, prefix: DeclPrefix) -> ASTNode:
        """Speculatively parses `Type Name(...)` or `Type a = 1, b = 2;`."""
        start_tok = prefix.start_token or self.peek()
        var_type = self.parse_type()
        name_tok = self.expect(TokenType.IDENTIFIER)
        name = name_tok.value

        while self.match(TokenType.SYMBOL, "::"):
            part = self.expect(TokenType.IDENTIFIER)
            name = f"{name}::{part.value}"

        # C++ operator overloading: `Vec operator+(...)`, `int operator[](...)`, `void operator()(...)`
        if name == "operator" or name.endswith("::operator"):
            op_tok = self.consume()
            op = op_tok.value
            if op == "(":
                self.expect(TokenType.SYMBOL, ")")
                name = f"{name}()"
            elif op == "[":
                self.expect(TokenType.SYMBOL, "]")
                name = f"{name}[]"
            elif op in ("new", "delete"):
                if self.match(TokenType.SYMBOL, "["):
                    self.expect(TokenType.SYMBOL, "]")
                    name = f"{name} {op}[]"
                else:
                    name = f"{name} {op}"
            else:
                name = f"{name}{op}"

        if self.check(TokenType.SYMBOL, "("):
            fn = self.try_parse(
                lambda: self._parse_function_tail(prefix, return_type=var_type, name=name, start_tok=start_tok)
            )
            if fn is not None:
                return fn
            # Direct-initialized variable with constructor args: `Enemy e(100);`
            self.expect(TokenType.SYMBOL, "(")
            args, _ = self._parse_call_arguments()
            self.expect(TokenType.SYMBOL, ")")
            end_tok = self.expect(TokenType.SYMBOL, ";")
            init_val = NewNode(type_ref=var_type, arguments=args)
            v_node = VariableNode(name=name, type_hint=var_type, initial_value=init_val, is_mutable=True)
            return self.build_var_decl([v_node], start_tok, end_tok)

        # Otherwise -> one or more variables/fields separated by ','
        is_const = "const" in prefix.modifiers or "constexpr" in prefix.modifiers
        is_static = "static" in prefix.modifiers
        items: List[VariableNode] = []

        curr_tok = name_tok
        curr_name = name
        while True:
            init_val: Optional[BaseExpression] = None
            if self.match(TokenType.SYMBOL, "="):
                init_val = self.parse_expression()
            elif self.match(TokenType.SYMBOL, "{"):
                if not self.check(TokenType.SYMBOL, "}"):
                    init_val = self.parse_expression()
                self.expect(TokenType.SYMBOL, "}")

            v_node = VariableNode(
                name=curr_name,
                type_hint=var_type,
                initial_value=init_val,
                is_mutable=not is_const,
            )
            self._span(v_node, curr_tok)
            items.append(v_node)

            if not self.match(TokenType.SYMBOL, ","):
                break
            # Skip optional pointer/ref stars on subsequent vars: `int *a, *b;`
            while self.match(TokenType.SYMBOL, "*") or self.match(TokenType.SYMBOL, "&"):
                pass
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
                    access=prefix.resolve_access(self._current_access),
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



    def _parse_function_tail(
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
            # Handle C-style `void foo(void)`
            if self.check(TokenType.KEYWORD, "void") and self.peek(1).value == ")":
                self.consume()
            else:
                while True:
                    params.append(self._parse_param())
                    if not self.match(TokenType.SYMBOL, ","):
                        break
                    if self.check(TokenType.SYMBOL, ")"):
                        break
        self.expect(TokenType.SYMBOL, ")")

        # Trailing C++ qualifiers: `const`, `override`, `final`, `= 0`
        while not self.is_at_end():
            if self.check(TokenType.KEYWORD) and self.peek().value in ("const", "override", "final", "noexcept"):
                prefix.modifiers.append(self.consume().value)
            elif self.match(TokenType.SYMBOL, "="):
                # Pure virtual `= 0` or `= default` / `= delete`
                self.consume()
            else:
                break

        # Skip constructor member initializer list `: hp(100), speed(5.0)`
        if is_ctor and self.match(TokenType.SYMBOL, ":"):
            while not self.is_at_end() and not self.check(TokenType.SYMBOL, "{"):
                self.consume()

        # Body `{ ... }` or forward declaration `;`
        in_class = self.current_scope == Scope.CLASS
        if self.check(TokenType.SYMBOL, "{"):
            body = self.parse_brace_block(Scope.FUNCTION)
        else:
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
            access=prefix.resolve_access(self._current_access if in_class else AccessLevel.PUBLIC),
            is_static=is_static,
            is_class_level=is_static,
            is_instance_level=(in_class and not is_static),
            is_global=(self.current_scope == Scope.MODULE and "::" not in name),
            is_constructor=is_ctor,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_param(self) -> VariableNode:
        start_tok = self.peek()
        is_const = bool(self.match(TokenType.KEYWORD, "const"))
        p_type = self.parse_type()
        name = self.expect(TokenType.IDENTIFIER).value if self.check(TokenType.IDENTIFIER) else ""
        default_val = self.parse_expression() if self.match(TokenType.SYMBOL, "=") else None

        node = VariableNode(
            name=name,
            type_hint=p_type,
            initial_value=default_val,
            is_mutable=not is_const,
        )
        return self._span(node, start_tok)  # type: ignore

    # =====================================================================
    # C++ SPECIFIC HOOKS (FOR-LOOP INIT, NEW OPERATOR, ASSIGNMENTS)
    # =====================================================================

    def parse_for_init(self) -> Optional[ASTNode]:
        """Handles typed declarations inside `for (int i = 0; ...)` and `for (auto& x : vec)`."""
        def _typed_init() -> StatementNode:
            start_tok = self.peek()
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

    def _parse_primary(self) -> BaseExpression:
        # Support C++ `new Enemy(100)`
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
