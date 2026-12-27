import re
import sys
from dataclasses import dataclass
from enum import Enum, auto

class TokenType(Enum):
    KEYWORD = auto()
    IDENTIFIER = auto()
    INT = auto()
    FLOAT = auto()
    STRING = auto()
    CHAR = auto()
    SYMBOL = auto()
    INDENT = auto()
    DEDENT = auto()
    NEWLINE = auto()
    WHITESPACE = auto()
    COMMENT = auto()
    UNKNOWN = auto()
    EOF = auto()

@dataclass(slots=True)
class Token:
    type: TokenType
    value: str
    start: int
    end: int
    line: int
    col: int

@dataclass
class LanguageConfig:
    name: str
    keywords: set[str]
    rules: list[tuple[TokenType, str]]
    track_indentation: bool = False
    case_insensitive: bool = False  # Задел на будущее для Pascal / Basic

class BaseLexer:
    def __init__(self, config: LanguageConfig):
        self.config = config
        self.keywords = {
            sys.intern(kw.lower() if config.case_insensitive else kw)
            for kw in config.keywords
        }

        parts = []
        self._group_to_type: dict[str, TokenType] = {}

        for idx, (tok_type, pattern) in enumerate(config.rules):
            group_name = f"G{idx}_{tok_type.name}"
            self._group_to_type[group_name] = tok_type
            parts.append(f"(?P<{group_name}>{pattern})")

        flags = re.IGNORECASE if config.case_insensitive else 0
        self.master_regex = re.compile("|".join(parts), flags=flags)

    def tokenize(self, source: str) -> list[Token]:
        tokens: list[Token] = []
        line = 1
        line_start = 0

        # Variables for indentation tracking (active when track_indentation=True)
        indent_stack = [0]
        at_line_start = True
        paren_depth = 0  # Inside (), [], {} indentation in Python is ignored

        for match in self.master_regex.finditer(source):
            tok_type = self._group_to_type[match.lastgroup]
            raw_val = match.group()
            start = match.start()
            end = match.end()
            col = start - line_start + 1
            newlines = raw_val.count("\n")

            # --- INDENTATION-SENSITIVE LANGUAGES (Python) ---
            if self.config.track_indentation:
                if tok_type == TokenType.NEWLINE:
                    if paren_depth == 0 and not at_line_start:
                        tokens.append(Token(TokenType.NEWLINE, "\n", start, end, line, col))
                    line += 1
                    line_start = end
                    at_line_start = True
                    continue

                if tok_type == TokenType.WHITESPACE:
                    if at_line_start and paren_depth == 0:
                        indent_len = len(raw_val.replace("\t", "    "))
                        next_char = source[end] if end < len(source) else ""
                        if next_char not in ("\n", "\r", "#", ""):
                            self._handle_indent(indent_len, indent_stack, tokens, start, line, col)
                            at_line_start = False
                    continue

                if tok_type == TokenType.COMMENT:
                    if newlines > 0:
                        line += newlines
                        line_start = start + raw_val.rfind("\n") + 1
                    continue

                # Reset unclosed paren depth if a new top-level block starts at column 1
                if at_line_start and col == 1 and tok_type == TokenType.IDENTIFIER and raw_val in ("def", "class"):
                    paren_depth = 0

                # Line starts directly with code (indent = 0)
                if at_line_start and paren_depth == 0:
                    self._handle_indent(0, indent_stack, tokens, start, line, col)
                at_line_start = False

                if tok_type == TokenType.SYMBOL:
                    if raw_val in ("(", "[", "{"):
                        paren_depth += 1
                    elif raw_val in (")", "]", "}"):
                        paren_depth = max(0, paren_depth - 1)

            # --- COMMON LOGIC FOR ALL OTHER LANGUAGES ---
            else:
                if tok_type in (TokenType.WHITESPACE, TokenType.COMMENT):
                    if newlines > 0:
                        line += newlines
                        line_start = start + raw_val.rfind("\n") + 1
                    continue
                if tok_type == TokenType.NEWLINE:
                    # Keep NEWLINE tokens for line-oriented languages like BASIC
                    if self.config.name == "basic":
                        tokens.append(Token(TokenType.NEWLINE, "\n", start, end, line, col))
                    line += 1
                    line_start = end
                    continue

            if tok_type == TokenType.IDENTIFIER:
                lookup_val = raw_val.lower() if self.config.case_insensitive else raw_val
                interned = sys.intern(lookup_val)
                if interned in self.keywords:
                    tok_type = TokenType.KEYWORD
                    val = interned
                else:
                    val = sys.intern(raw_val)
            elif tok_type == TokenType.SYMBOL:
                val = sys.intern(raw_val)
            else:
                val = raw_val

            tokens.append(Token(tok_type, val, start, end, line, col))

            if newlines > 0:
                line += newlines
                line_start = start + raw_val.rfind("\n") + 1

        # Close all remaining indentation blocks at EOF
        eof_pos = len(source)
        eof_col = eof_pos - line_start + 1
        if self.config.track_indentation:
            if tokens and tokens[-1].type != TokenType.NEWLINE:
                tokens.append(Token(TokenType.NEWLINE, "", eof_pos, eof_pos, line, eof_col))
            while len(indent_stack) > 1:
                indent_stack.pop()
                tokens.append(Token(TokenType.DEDENT, "", eof_pos, eof_pos, line, eof_col))

        tokens.append(Token(TokenType.EOF, "", eof_pos, eof_pos, line, eof_col))
        return tokens




    def _handle_indent(self, indent_len: int, stack: list[int], tokens: list[Token], pos: int, line: int, col: int):
        current = stack[-1]
        if indent_len > current:
            stack.append(indent_len)
            tokens.append(Token(TokenType.INDENT, "", pos, pos, line, col))
        elif indent_len < current:
            while len(stack) > 1 and stack[-1] > indent_len:
                stack.pop()
                tokens.append(Token(TokenType.DEDENT, "", pos, pos, line, col))
            if stack[-1] != indent_len:
                tokens.append(Token(TokenType.UNKNOWN, "<BAD_INDENT>", pos, pos, line, col))
