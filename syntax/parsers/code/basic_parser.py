from __future__ import annotations

from typing import Dict, List, Optional

from syntax.ast.nodes import (
    ASTNode,
    BaseExpression,
    BinaryOpNode,
    CallNode,
    LiteralNode,
    MethodNode,
    StatementNode,
    StatementType,
    TypeNode,
    UnaryOpNode,
    VariableNode,
)
from syntax.lexer.base_lexer import Token, TokenType
from syntax.parsers.code.base_code_parser import BaseCodeParser, ParseError, Scope

BASIC_PRECEDENCE: Dict[str, int] = {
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
    "+": 10,
    "-": 10,
    "mod": 11,
    "*": 12,
    "/": 12,
    "\\": 12,
    "^": 14,
}


# Built-in graphics/IO commands parsed as CallNode for easy game runtime binding
BASIC_IO_COMMANDS = {
    "print", "input", "cls", "locate", "color", "ink", "paper", "border",
    "plot", "draw", "circle", "pset", "line", "beep", "sound", "poke", "pause",
    "data", "read", "restore", "randomize",
}

class BasicParser(BaseCodeParser):
    """Universal BASIC parser supporting ZX Spectrum, GW-BASIC, QBasic, and FreeBASIC."""

    PRECEDENCE = BASIC_PRECEDENCE
    KEYWORD_ARG_SEP: tuple[str, ...] = ()

    def __init__(self, tokens: List[Token], file_path: str = "", source_text: str = ""):
        super().__init__(tokens, file_path=file_path, source_text=source_text)
        self._at_line_start: bool = True

    def _is_stmt_end(self) -> bool:
        """True at newline, colon ':', ELSE, or EOF."""
        if self.is_at_end():
            return True
        tok = self.peek()
        if tok.type == TokenType.NEWLINE:
            return True
        if tok.type == TokenType.SYMBOL and tok.value == ":":
            return True
        if tok.type == TokenType.KEYWORD and tok.value in ("else", "elseif", "endif"):
            return True
        return False

    def _consume_stmt_sep(self) -> None:
        while not self.is_at_end():
            if self.match(TokenType.NEWLINE):
                self._at_line_start = True
            elif self.match(TokenType.SYMBOL, ":"):
                self._at_line_start = False
            else:
                break

    def parse_top_level(self) -> Optional[ASTNode]:
        return self._parse_line_or_statement()

    def _parse_line_or_statement(self) -> Optional[ASTNode]:
        self._consume_stmt_sep()
        if self.is_at_end():
            return None

        # Classic BASIC line number at column 1: `10 PRINT "HI"`
        if self.peek().col == 1 and self.check(TokenType.INT):
            num_tok = self.consume()
            lbl = LiteralNode(value=int(num_tok.value, 0), raw_type="int")
            self._span(lbl, num_tok)
            return self._span(StatementNode(type=StatementType.LABEL, target=lbl), num_tok)

        tok = self.peek()
        kw = tok.value.lower() if tok.type == TokenType.KEYWORD else ""

        if kw in ("sub", "function"):
            return self._parse_sub_or_function()
        if kw == "def" and self.peek(1).type == TokenType.KEYWORD and self.peek(1).value.lower() == "fn":
            return self._parse_def_fn()
        if kw in ("dim", "const"):
            return self._parse_dim_or_const()
        if kw == "if":
            return self._parse_if()
        if kw == "for":
            return self._parse_for()
        if kw == "while":
            return self._parse_while()
        if kw == "do":
            return self._parse_do_loop()
        if kw == "select":
            return self._parse_select()
        if kw == "goto":
            return self._parse_jump(StatementType.GOTO)
        if kw == "gosub":
            return self._parse_jump(StatementType.GOSUB)
        if kw == "return":
            self.consume()
            val = self.parse_expression() if not self._is_stmt_end() else None
            return self._span(StatementNode(type=StatementType.RETURN, value=val), tok)
        if kw == "exit":
            self.consume()
            exit_kind = ""
            if not self._is_stmt_end():
                exit_kind = self.consume().value.lower()
            if exit_kind in ("function", "sub", "def"):
                return self._span(StatementNode(type=StatementType.RETURN), tok)
            return self._span(StatementNode(type=StatementType.BREAK), tok)

        if kw in ("end", "stop"):
            # `END SELECT`, `END IF`, `END FUNCTION`, `END SUB`, `END TYPE` are block terminators, not `RETURN`
            if kw == "end" and self.peek(1).type == TokenType.KEYWORD and self.peek(1).value.lower() in (
                "select", "if", "function", "sub", "type", "def"
            ):
                return None
            self.consume()
            return self._span(StatementNode(type=StatementType.RETURN), tok)
        
        if kw in BASIC_IO_COMMANDS:
            return self._parse_io_command()
        if kw == "let":
            self.consume()
            return self._parse_assignment()

        return self._parse_assignment_or_call()



    # =====================================================================
    # SUB, FUNCTION, DEF FN & DIM / CONST
    # =====================================================================
    def synchronize(self, stop_symbols: tuple[str, ...] = (":",)) -> None:
        """BASIC-aware error recovery: skips to the next line or ':' statement separator."""
        while not self.is_at_end():
            tok = self.peek()
            if tok.type == TokenType.NEWLINE:
                self.consume()
                return
            if tok.type == TokenType.SYMBOL and tok.value in stop_symbols:
                self.consume()
                return
            self.consume()

    def _parse_sub_or_function(self) -> MethodNode:
        start_tok = self.consume()  # SUB or FUNCTION
        kind = start_tok.value.lower()
        name = self.expect(TokenType.IDENTIFIER).value

        params: List[VariableNode] = []
        if self.match(TokenType.SYMBOL, "("):
            if not self.check(TokenType.SYMBOL, ")"):
                while True:
                    p_tok = self.expect(TokenType.IDENTIFIER)
                    p_type: Optional[TypeNode] = None
                    if self.match(TokenType.KEYWORD, "as"):
                        t_tok = self.expect(TokenType.IDENTIFIER)
                        p_type = TypeNode(name=t_tok.value)
                    p_node = VariableNode(name=p_tok.value, type_hint=p_type)
                    self._span(p_node, p_tok)
                    params.append(p_node)
                    if not self.match(TokenType.SYMBOL, ","):
                        break
            self.expect(TokenType.SYMBOL, ")")

        ret_type: Optional[TypeNode] = None
        if self.match(TokenType.KEYWORD, "as"):
            rt_tok = self.expect(TokenType.IDENTIFIER)
            ret_type = TypeNode(name=rt_tok.value)

        self._consume_stmt_sep()
        self.push_scope(Scope.FUNCTION)
        body: List[ASTNode] = []
        try:
            while not self.is_at_end():
                self._consume_stmt_sep()
                if (
                    self.check(TokenType.KEYWORD, "end")
                    and self.peek(1).type == TokenType.KEYWORD
                    and self.peek(1).value.lower() == kind
                ):
                    self.consume()
                    self.consume()
                    break
                try:
                    stmt = self._parse_line_or_statement()
                    if stmt is not None:
                        body.append(stmt)
                except ParseError as e:
                    self.record_error(e.message, e.token)
                    self.synchronize()
        finally:
            self.pop_scope()

        node = MethodNode(
            name=name,
            parameters=params,
            return_type=ret_type,
            body=body,
            is_global=True,
        )
        return self._span(node, start_tok)  # type: ignore


    def _parse_def_fn(self) -> MethodNode:
        """Parses ZX Spectrum / GW-BASIC single-line function: `DEF FN d(x, y) = SQR(x*x + y*y)`."""
        start_tok = self.expect(TokenType.KEYWORD, "def")
        self.expect(TokenType.KEYWORD, "fn")
        fn_name = "FN_" + self.expect(TokenType.IDENTIFIER).value

        params: List[VariableNode] = []
        if self.match(TokenType.SYMBOL, "("):
            if not self.check(TokenType.SYMBOL, ")"):
                while True:
                    p_tok = self.expect(TokenType.IDENTIFIER)
                    p_node = VariableNode(name=p_tok.value)
                    self._span(p_node, p_tok)
                    params.append(p_node)
                    if not self.match(TokenType.SYMBOL, ","):
                        break
            self.expect(TokenType.SYMBOL, ")")

        self.expect(TokenType.SYMBOL, "=")
        expr = self.parse_expression()
        ret = StatementNode(type=StatementType.RETURN, value=expr)
        node = MethodNode(name=fn_name, parameters=params, body=[ret], is_global=True)
        return self._span(node, start_tok)  # type: ignore

    def _parse_dim_or_const(self) -> StatementNode:
        kw_tok = self.consume()  # DIM or CONST
        is_const = kw_tok.value.lower() == "const"
        self.match(TokenType.KEYWORD, "shared")

        items: List[VariableNode] = []
        while True:
            name_tok = self.expect(TokenType.IDENTIFIER)
            # Skip array dimensions `DIM grid(10, 10)`
            if self.match(TokenType.SYMBOL, "("):
                while not self.is_at_end() and not self.check(TokenType.SYMBOL, ")"):
                    self.consume()
                self.expect(TokenType.SYMBOL, ")")

            type_hint: Optional[TypeNode] = None
            if self.match(TokenType.KEYWORD, "as"):
                t_tok = self.expect(TokenType.IDENTIFIER)
                type_hint = TypeNode(name=t_tok.value)

            init_val: Optional[BaseExpression] = None
            if self.match(TokenType.SYMBOL, "="):
                init_val = self.parse_expression()

            v_node = VariableNode(
                name=name_tok.value,
                type_hint=type_hint,
                initial_value=init_val,
                is_mutable=not is_const,
            )
            self._span(v_node, name_tok)
            items.append(v_node)

            if not self.match(TokenType.SYMBOL, ","):
                break

        # Propagate each `AS Type` backwards to preceding untyped items (`DIM a, b AS INTEGER, c`)
        pending_type: Optional[TypeNode] = None
        for item in reversed(items):
            if item.type_hint is not None:
                pending_type = item.type_hint
            elif pending_type is not None:
                item.type_hint = pending_type

        return self.build_var_decl(items, kw_tok)



    # =====================================================================
    # CONTROL FLOW: IF / THEN / ELSE / END IF
    # =====================================================================

    def _parse_if(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "if")
        cond = self.parse_expression()
        self.expect(TokenType.KEYWORD, "then")

        # Mode A: Single-line IF (`IF x > 10 THEN stmt1 : stmt2`)
        # Note: `:` terminates the single-line IF so `stmt2` runs unconditionally after the IF
        if not self.check(TokenType.NEWLINE) and not self.is_at_end():
            body: List[ASTNode] = []
            if not self.check(TokenType.KEYWORD, "else") and not self.check(TokenType.SYMBOL, ":"):
                stmt = self._parse_line_or_statement()
                if stmt is not None:
                    body.append(stmt)

            else_body: List[ASTNode] = []
            if self.match(TokenType.KEYWORD, "else"):
                if not self.check(TokenType.NEWLINE) and not self.check(TokenType.SYMBOL, ":") and not self.is_at_end():
                    stmt = self._parse_line_or_statement()
                    if stmt is not None:
                        else_body.append(stmt)

            node = StatementNode(type=StatementType.IF, condition=cond, body=body, else_body=else_body)
            return self._span(node, start_tok)  # type: ignore

        # Mode B: Multi-line block IF (QBasic / FreeBASIC): `IF x > 10 THEN \n ... \n END IF`
        self._consume_stmt_sep()
        body = []
        else_body = []
        current_if_else_target = else_body

        while not self.is_at_end():
            if self.check(TokenType.KEYWORD, "endif"):
                self.consume()
                break
            if (
                self.check(TokenType.KEYWORD, "end")
                and self.peek(1).type == TokenType.KEYWORD
                and self.peek(1).value.lower() == "if"
            ):
                self.consume()
                self.consume()
                break
            if self.check(TokenType.KEYWORD, "elseif"):
                elif_tok = self.consume()
                elif_cond = self.parse_expression()
                self.expect(TokenType.KEYWORD, "then")
                self._consume_stmt_sep()
                elif_body: List[ASTNode] = []
                while not self.is_at_end() and not (
                    self.check(TokenType.KEYWORD)
                    and self.peek().value.lower() in ("else", "elseif", "endif", "end")
                ):
                    stmt = self._parse_line_or_statement()
                    if stmt is not None:
                        elif_body.append(stmt)
                    self._consume_stmt_sep()
                elif_node = StatementNode(type=StatementType.IF, condition=elif_cond, body=elif_body)
                self._span(elif_node, elif_tok)
                current_if_else_target.append(elif_node)
                current_if_else_target = elif_node.else_body
                continue
            if self.match(TokenType.KEYWORD, "else"):
                self._consume_stmt_sep()
                while not self.is_at_end():
                    if self.check(TokenType.KEYWORD, "endif"):
                        self.consume()
                        break
                    if (
                        self.check(TokenType.KEYWORD, "end")
                        and self.peek(1).type == TokenType.KEYWORD
                        and self.peek(1).value.lower() == "if"
                    ):
                        self.consume()
                        self.consume()
                        break
                    stmt = self._parse_line_or_statement()
                    if stmt is not None:
                        current_if_else_target.append(stmt)
                    self._consume_stmt_sep()
                break

            stmt = self._parse_line_or_statement()
            if stmt is not None:
                body.append(stmt)
            self._consume_stmt_sep()

        node = StatementNode(type=StatementType.IF, condition=cond, body=body, else_body=else_body)
        return self._span(node, start_tok)  # type: ignore



    def _parse_select(self) -> StatementNode:
        """Parses `SELECT CASE expr ... CASE val1, val2 ... CASE ELSE ... END SELECT`."""
        start_tok = self.expect(TokenType.KEYWORD, "select")
        self.expect(TokenType.KEYWORD, "case")
        cond = self.parse_expression()
        self._consume_stmt_sep()

        cases: List[StatementNode] = []
        while not self.is_at_end():
            self._consume_stmt_sep()
            if (
                self.check(TokenType.KEYWORD, "end")
                and self.peek(1).type == TokenType.KEYWORD
                and self.peek(1).value.lower() == "select"
            ):
                self.consume()
                self.consume()
                break

            if self.check(TokenType.KEYWORD, "case"):
                case_tok = self.consume()
                case_val: Optional[BaseExpression] = None
                if not self.match(TokenType.KEYWORD, "else"):
                    case_val = self.parse_expression()
                    while self.match(TokenType.SYMBOL, ","):
                        _ = self.parse_expression()
                self._consume_stmt_sep()

                body: List[ASTNode] = []
                while not self.is_at_end():
                    self._consume_stmt_sep()
                    if self.check(TokenType.KEYWORD, "case"):
                        break
                    if (
                        self.check(TokenType.KEYWORD, "end")
                        and self.peek(1).type == TokenType.KEYWORD
                        and self.peek(1).value.lower() == "select"
                    ):
                        break
                    stmt = self._parse_line_or_statement()
                    if stmt is not None:
                        body.append(stmt)
                c_node = StatementNode(type=StatementType.CASE, condition=case_val, body=body)
                cases.append(self._span(c_node, case_tok))  # type: ignore
            else:
                self.consume()

        sw_node = StatementNode(type=StatementType.SWITCH, condition=cond, body=cases)
        return self._span(sw_node, start_tok)  # type: ignore

    # =====================================================================
    # LOOPS & JUMPS: FOR..NEXT, WHILE..WEND, DO..LOOP, GOTO, GOSUB
    # =====================================================================

    def _parse_for(self) -> StatementNode:
        """Parses `FOR i = 1 TO 10 STEP 2 ... NEXT i`."""
        start_tok = self.expect(TokenType.KEYWORD, "for")
        var_tok = self.expect(TokenType.IDENTIFIER)
        self.expect(TokenType.SYMBOL, "=")
        start_val = self.parse_expression()
        self.expect(TokenType.KEYWORD, "to")
        end_val = self.parse_expression()
        step_val: BaseExpression = LiteralNode(value=1, raw_type="int")
        if self.match(TokenType.KEYWORD, "step"):
            step_val = self.parse_expression()

        var_node = VariableNode(name=var_tok.value, initial_value=start_val)
        self._span(var_node, var_tok)
        init_stmt = StatementNode(type=StatementType.VAR_DECL, target=var_node, value=start_val)
        cond_expr = BinaryOpNode(op="<=", left=VariableNode(name=var_tok.value), right=end_val)
        step_expr = BinaryOpNode(op="+=", left=VariableNode(name=var_tok.value), right=step_val)

        self._consume_stmt_sep()
        body: List[ASTNode] = []
        while not self.is_at_end():
            if self.match(TokenType.KEYWORD, "next"):
                while not self._is_stmt_end():
                    self.consume()
                break
            stmt = self._parse_line_or_statement()
            if stmt is not None:
                body.append(stmt)
            self._consume_stmt_sep()

        node = StatementNode(
            type=StatementType.FOR,
            target=init_stmt,
            condition=cond_expr,
            update=step_expr,
            body=body,
        )
        return self._span(node, start_tok)  # type: ignore

    def _parse_while(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "while")
        cond = self.parse_expression()
        self._consume_stmt_sep()

        body: List[ASTNode] = []
        while not self.is_at_end():
            if self.match(TokenType.KEYWORD, "wend"):
                break
            stmt = self._parse_line_or_statement()
            if stmt is not None:
                body.append(stmt)
            self._consume_stmt_sep()

        node = StatementNode(type=StatementType.WHILE, condition=cond, body=body)
        return self._span(node, start_tok)  # type: ignore

    def _parse_do_loop(self) -> StatementNode:
        start_tok = self.expect(TokenType.KEYWORD, "do")
        cond: Optional[BaseExpression] = None
        if self.match(TokenType.KEYWORD, "while"):
            cond = self.parse_expression()
        elif self.match(TokenType.KEYWORD, "until"):
            raw_cond = self.parse_expression()
            cond = UnaryOpNode(op="not", operand=raw_cond, is_postfix=False)

        self._consume_stmt_sep()
        body: List[ASTNode] = []
        while not self.is_at_end():
            if self.match(TokenType.KEYWORD, "loop"):
                if self.match(TokenType.KEYWORD, "while"):
                    cond = self.parse_expression()
                elif self.match(TokenType.KEYWORD, "until"):
                    raw_cond = self.parse_expression()
                    cond = UnaryOpNode(op="not", operand=raw_cond, is_postfix=False)
                break
            stmt = self._parse_line_or_statement()
            if stmt is not None:
                body.append(stmt)
            self._consume_stmt_sep()

        node = StatementNode(type=StatementType.WHILE, condition=cond, body=body)
        return self._span(node, start_tok)  # type: ignore

    def _parse_jump(self, stmt_type: StatementType) -> StatementNode:
        start_tok = self.consume()  # GOTO or GOSUB
        if self.check(TokenType.INT):
            num_tok = self.consume()
            target: ASTNode = LiteralNode(value=int(num_tok.value, 0), raw_type="int")
            self._span(target, num_tok)
        else:
            lbl_tok = self.expect(TokenType.IDENTIFIER)
            target = VariableNode(name=lbl_tok.value)
            self._span(target, lbl_tok)
        return self._span(StatementNode(type=stmt_type, target=target), start_tok)  # type: ignore

    # =====================================================================
    # RETRO GRAPHICS / IO COMMANDS & EXPRESSIONS
    # =====================================================================

    def _parse_io_command(self) -> StatementNode:
        """Parses PRINT, PLOT, DRAW, CIRCLE, BEEP, POKE, INPUT, etc. as CallNode."""
        cmd_tok = self.consume()
        args: List[BaseExpression] = []

        while not self._is_stmt_end():
            if self.check(TokenType.SYMBOL) and self.peek().value in (",", ";"):
                self.consume()
                continue
            # Handle ZX Spectrum PRINT modifiers: `AT y, x; INK 2; PAPER 0`
            if self.check(TokenType.KEYWORD) and self.peek().value.lower() in ("at", "tab", "ink", "paper", "border"):
                sub_tok = self.consume()
                sub_args: List[BaseExpression] = []
                while not self._is_stmt_end() and not (self.check(TokenType.SYMBOL) and self.peek().value == ";"):
                    if self.match(TokenType.SYMBOL, ","):
                        continue
                    sub_args.append(self.parse_expression())
                sub_call = CallNode(callee=VariableNode(name=sub_tok.value.upper()), arguments=sub_args)
                self._span(sub_call, sub_tok)
                args.append(sub_call)
                continue

            args.append(self.parse_expression())

        call = CallNode(callee=VariableNode(name=cmd_tok.value.upper()), arguments=args)
        self._span(call, cmd_tok)
        return self._span(StatementNode(type=StatementType.EXPR, value=call), cmd_tok)  # type: ignore

    def _parse_unary(self) -> BaseExpression:
        tok = self.peek()
        if tok.type == TokenType.KEYWORD and tok.value.lower() == "not":
            self.consume()
            operand = self.parse_expression(min_prec=5)
            return self._span(UnaryOpNode(op="not", operand=operand, is_postfix=False), tok)  # type: ignore
        return super()._parse_unary()

    def _parse_assignment(self) -> StatementNode:
        start_tok = self.peek()
        target = self._parse_postfix()
        self.expect(TokenType.SYMBOL, "=")
        val = self.parse_expression()
        return self._span(StatementNode(type=StatementType.ASSIGN, operator="=", target=target, value=val), start_tok)  # type: ignore

    def _parse_assignment_or_call(self) -> StatementNode:
        start_tok = self.peek()
        expr = self._parse_postfix()
        if self.match(TokenType.SYMBOL, "="):
            val = self.parse_expression()
            return self._span(StatementNode(type=StatementType.ASSIGN, operator="=", target=expr, value=val), start_tok)  # type: ignore

        # Basic SUB call without parentheses: `DrawEnemy 10, 20`
        if isinstance(expr, VariableNode) and not self._is_stmt_end():
            args: List[BaseExpression] = []
            while not self._is_stmt_end():
                if self.match(TokenType.SYMBOL, ","):
                    continue
                args.append(self.parse_expression())
            call = CallNode(callee=expr, arguments=args)
            self._span(call, start_tok)
            return self._span(StatementNode(type=StatementType.EXPR, value=call), start_tok)  # type: ignore

        return self._span(StatementNode(type=StatementType.EXPR, value=expr), start_tok)  # type: ignore
