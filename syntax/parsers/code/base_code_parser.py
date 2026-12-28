from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Dict, List, Optional, TypeVar

from syntax.ast.nodes import (
    AccessLevel,
    AccessNode,
    AnnotationNode,
    ASTNode,
    BaseExpression,
    BinaryOpNode,
    CallNode,
    DictNode,
    ErrorNode,
    GenericNode,
    ListNode,
    LiteralNode,
    ModuleNode,
    SubscriptNode,
    TernaryOpNode,
    TupleNode,
    UnaryOpNode,
    VariableNode,
    StatementNode, StatementType,
    ImportNode, ClassNode, MethodNode
)
from syntax.lexer.base_lexer import Token, TokenType

T = TypeVar("T")


class Scope(Enum):
    MODULE = auto()      # Top-level of the file
    CLASS = auto()       # Inside class / struct / interface
    FUNCTION = auto()    # Inside function / method
    BLOCK = auto()       # Inside if / while / for block


class ParseError(Exception):
    """Internal control-flow exception for syntax errors and backtracking."""
    def __init__(self, message: str, token: Token):
        super().__init__(message)
        self.message = message
        self.token = token


@dataclass
class DeclPrefix:
    """Accumulator for annotations, modifiers, and generics before a declaration."""
    annotations: List[AnnotationNode] = field(default_factory=list)
    modifiers: List[str] = field(default_factory=list)
    generics: List[GenericNode] = field(default_factory=list)
    start_token: Optional[Token] = None

    def is_empty(self) -> bool:
        return not (self.annotations or self.modifiers or self.generics)

    def resolve_access(self, default: Optional[AccessLevel] = None) -> Optional[AccessLevel]:
        if "public" in self.modifiers:
            return AccessLevel.PUBLIC
        if "private" in self.modifiers:
            return AccessLevel.PRIVATE
        if "protected" in self.modifiers:
            return AccessLevel.PROTECTED
        if "internal" in self.modifiers:
            return AccessLevel.INTERNAL
        return default


# Default operator precedence table (can be overridden per language)
DEFAULT_PRECEDENCE: Dict[str, int] = {
    "||": 1, "or": 1,
    "&&": 2, "and": 2,
    "|": 3,
    "^": 4,
    "&": 5,
    "==": 6, "!=": 6, "===": 6, "!==": 6,
    "<": 7, ">": 7, "<=": 7, ">=": 7, "in": 7, "is": 7,
    "<<": 8, ">>": 8,
    "+": 9, "-": 9,
    "*": 10, "/": 10, "%": 10, "//": 10,
    "**": 11,
}



class BaseCodeParser:
    """Base recursive-descent parser with scope tracking, backtracking, and expression parsing."""


    # Subclasses can customize binary operator precedence
    PRECEDENCE: Dict[str, int] = DEFAULT_PRECEDENCE
    KEYWORD_ARG_SEP: tuple[str, ...] = ("=",)
    
    def __init__(self, tokens: List[Token], file_path: str = "", source_text: str = ""):
        self.tokens = tokens
        self.pos = 0
        self.file_path = file_path
        self.source_text = source_text
        self._source_lines = source_text.splitlines() if source_text else []

        self.scope_stack: List[Scope] = [Scope.MODULE]
        self.errors: List[ErrorNode] = []

    # =====================================================================
    # TOKEN STREAM NAVIGATION
    # =====================================================================

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]  # EOF

    def is_at_end(self) -> bool:
        return self.peek().type == TokenType.EOF

    def consume(self) -> Token:
        tok = self.peek()
        if not self.is_at_end():
            self.pos += 1
        return tok

    def check(self, tok_type: TokenType, value: Optional[str] = None) -> bool:
        if self.is_at_end():
            return tok_type == TokenType.EOF
        tok = self.peek()
        if tok.type != tok_type:
            return False
        if value is not None and tok.value != value:
            return False
        return True

    def match(self, tok_type: TokenType, value: Optional[str] = None) -> Optional[Token]:
        if self.check(tok_type, value):
            return self.consume()
        return None

    def expect(self, tok_type: TokenType, value: Optional[str] = None, error_msg: str = "") -> Token:
        if self.check(tok_type, value):
            return self.consume()
        tok = self.peek()
        expected = f"'{value}'" if value else tok_type.name
        msg = error_msg or f"Expected {expected}, got '{tok.value}' ({tok.type.name})"
        raise ParseError(msg, tok)

    def try_parse(self, parse_fn: Callable[[], T]) -> Optional[T]:
        """Speculatively runs parse_fn; rolls back position silently if ParseError occurs."""
        saved_pos = self.pos
        saved_errors_len = len(self.errors)
        try:
            return parse_fn()
        except ParseError:
            self.pos = saved_pos
            del self.errors[saved_errors_len:]
            return None


    # =====================================================================
    # SCOPE & AST NODE HELPERS
    # =====================================================================

    @property
    def current_scope(self) -> Scope:
        return self.scope_stack[-1]

    def push_scope(self, scope: Scope) -> None:
        self.scope_stack.append(scope)

    def pop_scope(self) -> None:
        if len(self.scope_stack) > 1:
            self.scope_stack.pop()

    def _span(self, node: ASTNode, start_tok: Token, end_tok: Optional[Token] = None) -> ASTNode:
        """Attaches exact source coordinates to an AST node."""
        end_t = end_tok or self.tokens[max(0, self.pos - 1)]
        node.line_number = start_tok.line
        node.col_offset = start_tok.col
        node.pos = start_tok.start
        node.pos_after = end_t.end
        return node

    def record_error(self, message: str, token: Token) -> ErrorNode:
        bad_line = ""
        if 1 <= token.line <= len(self._source_lines):
            bad_line = self._source_lines[token.line - 1]
        err = ErrorNode(
            message=message,
            filename=self.file_path,
            bad_line=bad_line,
            line_number=token.line,
            col_offset=token.col,
            pos=token.start,
            pos_after=token.end,
        )
        self.errors.append(err)
        return err

    def synchronize(self, stop_symbols: tuple[str, ...] = (";", "}")) -> None:
        """Skips tokens until a safe boundary, respecting nested '{ ... }' blocks."""
        brace_depth = 0
        while not self.is_at_end():
            tok = self.peek()
            if tok.type == TokenType.SYMBOL:
                if tok.value == "{":
                    brace_depth += 1
                elif tok.value == "}":
                    if brace_depth > 0:
                        brace_depth -= 1
                        self.consume()
                        if brace_depth == 0:
                            return
                        continue
                    # Unmatched '}' closes the enclosing block; do not consume it
                    return
                elif brace_depth == 0 and tok.value in stop_symbols:
                    self.consume()
                    return
            self.consume()


    # =====================================================================
    # ENTRY POINT & OVERRIDABLE HOOKS
    # =====================================================================

    def parse(self) -> ModuleNode:
        """Main entry point. Always returns a ModuleNode."""
        body: List[ASTNode] = []

        while not self.is_at_end() or getattr(self, "_pending_nodes", None) or getattr(self, "_pending_items", None):
            if self.match(TokenType.NEWLINE) or self.match(TokenType.SYMBOL, ";"):
                continue
            before_pos = self.pos
            try:
                node = self.parse_top_level()
                if node is not None:
                    body.append(node)
            except ParseError as e:
                self.record_error(e.message, e.token)
                self.synchronize()
            if self.pos == before_pos and not self.is_at_end():
                self.consume()

        end_pos = self.tokens[-1].end if self.tokens else 0
        return ModuleNode(
            file_path=self.file_path,
            source_text=self.source_text,
            errors=self.errors,
            global_body=body,
            line_number=1,
            col_offset=1,
            pos=0,
            pos_after=end_pos,
        )


    def parse_top_level(self) -> Optional[ASTNode]:
        """Override in language subclasses to handle imports, classes, functions, etc."""
        raise NotImplementedError("Subclasses must implement parse_top_level()")

    # =====================================================================
    # SHARED ANNOTATIONS (@Decorator)
    # =====================================================================

    def parse_annotations(self) -> List[AnnotationNode]:
        """Parses consecutive @Annotation(...) blocks (Python, Java, Kotlin, Swift)."""
        annotations: List[AnnotationNode] = []
        while self.check(TokenType.SYMBOL, "@"):
            at_tok = self.consume()
            name_tok = self.expect(TokenType.IDENTIFIER, error_msg="Expected annotation name after '@'")
            name = name_tok.value
            while self.match(TokenType.SYMBOL, "."):
                part = self.expect(TokenType.IDENTIFIER)
                name = f"{name}.{part.value}"

            args: List[BaseExpression] = []
            kwargs: Dict[str, BaseExpression] = {}
            if self.match(TokenType.SYMBOL, "("):
                args, kwargs = self._parse_call_arguments(kw_sep=("=", ":"))
                self.expect(TokenType.SYMBOL, ")")

            ann = AnnotationNode(name=name, arguments=args, keyword_args=kwargs)
            self._span(ann, at_tok)
            annotations.append(ann)
            while self.match(TokenType.NEWLINE):
                pass
        return annotations


    def _parse_call_arguments(
        self, kw_sep: Optional[tuple[str, ...]] = None
    ) -> tuple[List[BaseExpression], Dict[str, BaseExpression]]:
        """Parses comma-separated positional and keyword arguments inside '(...)'."""
        seps = self.KEYWORD_ARG_SEP if kw_sep is None else kw_sep
        args: List[BaseExpression] = []
        kwargs: Dict[str, BaseExpression] = {}
        if not self.check(TokenType.SYMBOL, ")"):
            while True:
                if self.check(TokenType.IDENTIFIER) and self.peek(1).value in seps:
                    kw_name = self.consume().value
                    self.consume()  # '=' or ':'
                    kwargs[kw_name] = self.parse_expression()
                else:
                    args.append(self.parse_expression())

                if not self.match(TokenType.SYMBOL, ","):
                    break
                if self.check(TokenType.SYMBOL, ")"):
                    break
        return args, kwargs

    # =====================================================================
    # UNIVERSAL EXPRESSION PARSER (PRATT / PRECEDENCE CLIMBING)
    # =====================================================================

    def parse_expression(self, min_prec: int = 1) -> BaseExpression:
        """Parses binary, unary, ternary, call, member access, and primary expressions."""
        left = self._parse_unary()

        while True:
            tok = self.peek()
            # Ternary operator: cond ? true_expr : false_expr
            if min_prec <= 1 and tok.type == TokenType.SYMBOL and tok.value == "?" and self.peek(1).value != ":":
                self.consume()
                true_expr = self.parse_expression()
                self.expect(TokenType.SYMBOL, ":")
                false_expr = self.parse_expression()
                node = TernaryOpNode(condition=left, true_expr=true_expr, false_expr=false_expr)
                node.line_number, node.col_offset = left.line_number, left.col_offset
                node.pos, node.pos_after = left.pos, false_expr.pos_after
                left = node
                continue

            if tok.type not in (TokenType.SYMBOL, TokenType.KEYWORD):
                break

            op = tok.value
            prec = self.PRECEDENCE.get(op)
            if prec is None or prec < min_prec:
                break

            self.consume()
            # Right-associative power operator '**'
            next_min_prec = prec if op == "**" else prec + 1
            right = self.parse_expression(next_min_prec)
            bin_node = BinaryOpNode(left=left, op=op, right=right)
            bin_node.line_number, bin_node.col_offset = left.line_number, left.col_offset
            bin_node.pos, bin_node.pos_after = left.pos, right.pos_after
            left = bin_node

        return left

    def _parse_unary(self) -> BaseExpression:
        tok = self.peek()
        if (tok.type == TokenType.SYMBOL and tok.value in ("-", "+", "!", "~", "++", "--", "*", "&")) or (
            tok.type == TokenType.KEYWORD and tok.value == "not"
        ):
            self.consume()
            operand = self._parse_unary()
            # Constant folding for signed numeric literals: -5 -> LiteralNode(-5)
            if tok.value in ("-", "+") and isinstance(operand, LiteralNode) and operand.raw_type in ("int", "float"):
                signed_val = -operand.value if tok.value == "-" else +operand.value  # type: ignore
                return self._span(LiteralNode(value=signed_val, raw_type=operand.raw_type), tok)  # type: ignore

            node = UnaryOpNode(op=tok.value, operand=operand, is_postfix=False)
            return self._span(node, tok)  # type: ignore
        return self._parse_postfix()


    def _parse_postfix(self) -> BaseExpression:
        expr = self._parse_primary()

        while True:
            # Function / method call: expr(arg1, key=val)
            if self.match(TokenType.SYMBOL, "("):
                args, kwargs = self._parse_call_arguments()
                end_tok = self.expect(TokenType.SYMBOL, ")")
                call = CallNode(callee=expr, arguments=args, keyword_args=kwargs)
                call.line_number, call.col_offset = expr.line_number, expr.col_offset
                call.pos, call.pos_after = expr.pos, end_tok.end
                expr = call

            # Member or namespace access: obj.prop, obj?.prop, ns::member, ptr->field
            elif self.check(TokenType.SYMBOL) and self.peek().value in (".", "?.", "::", "->"):
                op_tok = self.consume()
                prop_tok = self.expect(TokenType.IDENTIFIER, error_msg=f"Expected member name after '{op_tok.value}'")
                acc = AccessNode(
                    object=expr,
                    property=prop_tok.value,
                    is_null_safe=(op_tok.value == "?."),
                    sep=op_tok.value,
                )
                acc.line_number, acc.col_offset = expr.line_number, expr.col_offset
                acc.pos, acc.pos_after = expr.pos, prop_tok.end
                expr = acc

            # Subscript / slice: arr[0], arr[1:3]
            elif self.match(TokenType.SYMBOL, "["):
                expr = self._parse_subscript(expr)

            # Postfix increment/decrement: i++, i--
            elif self.check(TokenType.SYMBOL) and self.peek().value in ("++", "--"):
                op_tok = self.consume()
                un = UnaryOpNode(op=op_tok.value, operand=expr, is_postfix=True)
                un.line_number, un.col_offset = expr.line_number, expr.col_offset
                un.pos, un.pos_after = expr.pos, op_tok.end
                expr = un
            else:
                break

        return expr


    def _parse_subscript(self, target: BaseExpression) -> SubscriptNode:
        start_expr: Optional[BaseExpression] = None
        stop_expr: Optional[BaseExpression] = None
        step_expr: Optional[BaseExpression] = None

        if not self.check(TokenType.SYMBOL, ":"):
            start_expr = self.parse_expression()

        if self.match(TokenType.SYMBOL, ":"):
            if not self.check(TokenType.SYMBOL, ":") and not self.check(TokenType.SYMBOL, "]"):
                stop_expr = self.parse_expression()
            if self.match(TokenType.SYMBOL, ":"):
                if not self.check(TokenType.SYMBOL, "]"):
                    step_expr = self.parse_expression()
            end_tok = self.expect(TokenType.SYMBOL, "]")
            node = SubscriptNode(
                value=target,
                slice_start=start_expr,
                slice_stop=stop_expr,
                slice_step=step_expr,
            )
        else:
            end_tok = self.expect(TokenType.SYMBOL, "]")
            node = SubscriptNode(value=target, index=start_expr)

        node.line_number, node.col_offset = target.line_number, target.col_offset
        node.pos, node.pos_after = target.pos, end_tok.end
        return node

    def _parse_primary(self) -> BaseExpression:
        tok = self.peek()

        # Literals: INT, FLOAT, STRING, CHAR
        if tok.type == TokenType.INT:
            self.consume()
            clean = tok.value.rstrip("uUlL").replace("_", "")
            val = int(clean, 0)
            return self._span(LiteralNode(value=val, raw_type="int"), tok)  # type: ignore

        if tok.type == TokenType.FLOAT:
            self.consume()
            clean = tok.value.rstrip("fFdDlL").replace("_", "")
            return self._span(LiteralNode(value=float(clean), raw_type="float"), tok)  # type: ignore

        if tok.type == TokenType.STRING:
            self.consume()
            return self._span(LiteralNode(value=tok.value, raw_type="string"), tok)  # type: ignore

        if tok.type == TokenType.CHAR:
            self.consume()
            return self._span(LiteralNode(value=tok.value, raw_type="char"), tok)  # type: ignore

        # Booleans and Null literals across languages
        if tok.type == TokenType.KEYWORD:
            if tok.value in ("true", "True"):
                self.consume()
                return self._span(LiteralNode(value=True, raw_type="bool"), tok)  # type: ignore
            if tok.value in ("false", "False"):
                self.consume()
                return self._span(LiteralNode(value=False, raw_type="bool"), tok)  # type: ignore
            if tok.value in ("null", "None", "nullptr", "nil", "undefined"):
                self.consume()
                return self._span(LiteralNode(value=None, raw_type="null"), tok)  # type: ignore
            if tok.value in ("this", "self", "super"):
                self.consume()
                return self._span(VariableNode(name=tok.value), tok)  # type: ignore

        # Variable reference
        if tok.type == TokenType.IDENTIFIER:
            self.consume()
            return self._span(VariableNode(name=tok.value), tok)  # type: ignore

        # Parenthesized expression or Tuple: (a + b) or (1, 2)
        if self.match(TokenType.SYMBOL, "("):
            if self.match(TokenType.SYMBOL, ")"):
                return self._span(TupleNode(elements=[]), tok)  # type: ignore
            first = self.parse_expression()
            if self.match(TokenType.SYMBOL, ","):
                elements = [first]
                if not self.check(TokenType.SYMBOL, ")"):
                    while True:
                        elements.append(self.parse_expression())
                        if not self.match(TokenType.SYMBOL, ","):
                            break
                        if self.check(TokenType.SYMBOL, ")"):
                            break
                end_tok = self.expect(TokenType.SYMBOL, ")")
                return self._span(TupleNode(elements=elements), tok, end_tok)  # type: ignore
            self.expect(TokenType.SYMBOL, ")")
            return first

        # List literal: [1, 2, 3]
        if self.match(TokenType.SYMBOL, "["):
            elements: List[BaseExpression] = []
            if not self.check(TokenType.SYMBOL, "]"):
                while True:
                    elements.append(self.parse_expression())
                    if not self.match(TokenType.SYMBOL, ","):
                        break
                    if self.check(TokenType.SYMBOL, "]"):
                        break
            end_tok = self.expect(TokenType.SYMBOL, "]")
            return self._span(ListNode(elements=elements), tok, end_tok)  # type: ignore

        # Dict literal: {"a": 1}
        if self.match(TokenType.SYMBOL, "{"):
            keys: List[BaseExpression] = []
            values: List[BaseExpression] = []
            if not self.check(TokenType.SYMBOL, "}"):
                while True:
                    k = self.parse_expression()
                    self.expect(TokenType.SYMBOL, ":")
                    v = self.parse_expression()
                    keys.append(k)
                    values.append(v)
                    if not self.match(TokenType.SYMBOL, ","):
                        break
                    if self.check(TokenType.SYMBOL, "}"):
                        break
            end_tok = self.expect(TokenType.SYMBOL, "}")
            return self._span(DictNode(keys=keys, values=values), tok, end_tok)  # type: ignore

        raise ParseError(f"Unexpected token '{tok.value}' in expression", tok)

    def build_var_decl(self, items: List[VariableNode], start_tok: Token, end_tok: Optional[Token] = None) -> StatementNode:
        """Builds a single VAR_DECL StatementNode or a multi-decl with `inits` when multiple variables are declared."""
        if len(items) == 1:
            v = items[0]
            stmt = StatementNode(type=StatementType.VAR_DECL, target=v, value=v.initial_value)
            return self._span(stmt, start_tok, end_tok)  # type: ignore

        inits: List[ASTNode] = []
        for v in items:
            sub = StatementNode(
                type=StatementType.VAR_DECL,
                target=v,
                value=v.initial_value,
                line_number=v.line_number,
                col_offset=v.col_offset,
                pos=v.pos,
                pos_after=v.pos_after,
            )
            inits.append(sub)
        stmt = StatementNode(type=StatementType.VAR_DECL, inits=inits)
        return self._span(stmt, start_tok, end_tok)  # type: ignore