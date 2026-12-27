from .base_lexer import LanguageConfig, TokenType

# Общие регулярки для сокращения дублирования
COMMON_FLOAT = r"\d+\.\d+(?:[eE][+-]?\d+)?[fFdDlL]?"
COMMON_INT   = r"0[xX][0-9a-fA-F_]+[uUlL]*|0[bB][01_]+[uUlL]*|\d[\d_]*[uUlL]*"
COMMON_IDENT = r"[a-zA-Z_]\w*"
COMMON_SYMBOLS = (
    r"\.\.\.|\.\.<|\.\.|\?\?|\?\.|->|=>|::|===|!==|==|!=|<=|>=|&&|\|\||"
    r"\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<=|>>=|\+\+|--|<<|>>|\*\*|//|"
    r"[{}()\[\];.,:+\-*/%=<>!&|~^?@#]"
)



# 1. PYTHON
PYTHON_CONFIG = LanguageConfig(
    name="python",
    track_indentation=True,
    keywords={
        "def", "class", "if", "elif", "else", "while", "for", "in",
        "return", "break", "continue", "pass", "import", "from", "as",
        "and", "or", "not", "is", "None", "True", "False", "lambda", "try", "except", "finally"
    },
    rules=[
        (TokenType.NEWLINE,    r"\r?\n"),
        (TokenType.WHITESPACE, r"[ \t]+"),
        (TokenType.COMMENT,    r"#[^\n]*"),
        # Многострочные строки должны идти строго перед обычными
        (TokenType.STRING,     r'(?:[fFrRbB]{0,2})(?:"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\')'),
        (TokenType.STRING,     r'(?:[fFrRbB]{0,2})(?:"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')'),
        (TokenType.FLOAT,      COMMON_FLOAT),
        (TokenType.INT,        COMMON_INT),
        (TokenType.IDENTIFIER, COMMON_IDENT),
        (TokenType.SYMBOL,     COMMON_SYMBOLS),
        (TokenType.UNKNOWN,    r"."),
    ]
)

# 2. C++
CPP_CONFIG = LanguageConfig(
    name="cpp",
        keywords={
        "void", "int", "float", "double", "char", "bool", "auto", "long", "short", "unsigned", "signed",
        "class", "struct", "enum", "namespace", "using", "public", "private", "protected",
        "template", "typename", "inline", "extern", "constexpr", "noexcept", "final",
        "static", "const", "virtual", "override", "if", "else", "while", "for", "switch", "case", "default",
        "break", "continue", "return", "new", "delete", "this", "nullptr", "true", "false","goto"
    },
    rules=[
        (TokenType.WHITESPACE, r"[ \t\r\n]+"),
        (TokenType.COMMENT,    r"//[^\n]*|/\*[\s\S]*?\*/"),
        (TokenType.FLOAT,      COMMON_FLOAT),
        (TokenType.INT,        COMMON_INT),
        (TokenType.STRING,     r'"(?:\\.|[^"\\\n])*"'),
        (TokenType.CHAR,       r"'(?:\\.|[^'\\\n])'"),
        (TokenType.IDENTIFIER, COMMON_IDENT),
        (TokenType.SYMBOL,     COMMON_SYMBOLS),
        (TokenType.UNKNOWN,    r"."),
    ]
)

# 3. JAVA
JAVA_CONFIG = LanguageConfig(
    name="java",
    keywords={
        "void", "int", "float", "double", "char", "boolean", "byte", "short", "long", "var",
        "class", "interface", "enum", "record", "extends", "implements", "package", "import",
        "public", "private", "protected", "static", "final", "abstract", "sealed",
        "synchronized", "volatile", "transient", "native", "throws", "instanceof",
        "if", "else", "while", "for", "switch", "case", "default",
        "break", "continue", "return", "new", "this", "super", "null", "true", "false"
    },
    rules=[
        (TokenType.WHITESPACE, r"[ \t\r\n]+"),
        (TokenType.COMMENT,    r"//[^\n]*|/\*[\s\S]*?\*/"),
        (TokenType.FLOAT,      COMMON_FLOAT),
        (TokenType.INT,        COMMON_INT),
        (TokenType.STRING,     r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"'),
        (TokenType.CHAR,       r"'(?:\\.|[^'\\\n])'"),
        (TokenType.IDENTIFIER, COMMON_IDENT),
        (TokenType.SYMBOL,     COMMON_SYMBOLS),
        (TokenType.UNKNOWN,    r"."),
    ]
)


# 4. KOTLIN
KOTLIN_CONFIG = LanguageConfig(
    name="kotlin",
    keywords={
        "fun", "val", "var", "class", "object", "interface", "enum", "data", "open", "override",
        "public", "private", "protected", "internal", "package", "import",
        "if", "else", "when", "while", "for", "in", "is", "as",
        "break", "continue", "return", "this", "super", "null", "true", "false"
    },
    rules=[
        (TokenType.WHITESPACE, r"[ \t\r\n]+"),
        (TokenType.COMMENT,    r"//[^\n]*|/\*[\s\S]*?\*/"),
        (TokenType.FLOAT,      COMMON_FLOAT),
        (TokenType.INT,        COMMON_INT),
        (TokenType.STRING,     r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"'),
        (TokenType.CHAR,       r"'(?:\\.|[^'\\\n])'"),
        (TokenType.IDENTIFIER, COMMON_IDENT),
        (TokenType.SYMBOL,     COMMON_SYMBOLS),
        (TokenType.UNKNOWN,    r"."),
    ]
)

# 5. SWIFT
SWIFT_CONFIG = LanguageConfig(
    name="swift",
    keywords={
        "func", "var", "let", "class", "struct", "enum", "protocol", "extension",
        "init", "deinit", "mutating", "inout", "throws", "rethrows",
        "public", "private", "internal", "fileprivate", "open", "static", "final", "override", "import",
        "if", "else", "while", "for", "in", "switch", "case", "default", "guard",
        "break", "continue", "return", "self", "super", "nil", "true", "false"
    },
    rules=[
        (TokenType.WHITESPACE, r"[ \t\r\n]+"),
        (TokenType.COMMENT,    r"//[^\n]*|/\*[\s\S]*?\*/"),
        (TokenType.FLOAT,      COMMON_FLOAT),
        (TokenType.INT,        COMMON_INT),
        (TokenType.STRING,     r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"'),
        (TokenType.IDENTIFIER, COMMON_IDENT),
        (TokenType.SYMBOL,     COMMON_SYMBOLS),
        (TokenType.UNKNOWN,    r"."),
    ]
)


# 6. JAVASCRIPT
JS_CONFIG = LanguageConfig(
    name="javascript",
    keywords={
        "function", "let", "const", "var", "class", "extends", "constructor", "static",
        "export", "import", "from", "as", "default", "async", "await",
        "if", "else", "switch", "case", "while", "for", "of", "in",
        "break", "continue", "return", "new", "this", "super", "typeof", "instanceof", "delete", "void",
        "null", "undefined", "true", "false"
    },
    rules=[
        (TokenType.WHITESPACE, r"[ \t\r\n]+"),
        (TokenType.COMMENT,    r"//[^\n]*|/\*[\s\S]*?\*/"),
        (TokenType.FLOAT,      COMMON_FLOAT),
        (TokenType.INT,        COMMON_INT),
        # В JS поддерживаются одинарные, двойные и обратные (шаблонные) кавычки
        (TokenType.STRING,     r'`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''),
        (TokenType.IDENTIFIER, r"[a-zA-Z_$][\w$]*"),  # В JS разрешен знак $ в именах
        (TokenType.SYMBOL,     COMMON_SYMBOLS),
        (TokenType.UNKNOWN,    r"."),
    ]
)

# 7. BASIC (ZX Spectrum / GW-BASIC / QBasic / FreeBASIC)
BASIC_CONFIG = LanguageConfig(
    name="basic",
    case_insensitive=True,
    keywords={
        "let", "dim", "as", "const", "shared", "common", "static",
        "sub", "function", "end", "exit", "def", "fn",
        "if", "then", "else", "elseif", "endif", "select", "case",
        "for", "to", "step", "next", "while", "wend", "do", "loop", "until",
        "goto", "gosub", "return", "on", "stop",
        "print", "input", "cls", "locate", "color", "ink", "paper", "border", "at", "tab",
        "plot", "draw", "circle", "pset", "line", "beep", "sound", "poke", "pause",
        "data", "read", "restore", "randomize",
        "and", "or", "not", "xor", "mod", "true", "false"
    },
    rules=[
        (TokenType.WHITESPACE, r"[ \t\r]+"),
        (TokenType.NEWLINE,    r"\n"),
        (TokenType.COMMENT,    r"(?:'|\bREM\b)[^\n]*"),
        (TokenType.FLOAT,      COMMON_FLOAT),
        (TokenType.INT,        r"&[hH][0-9a-fA-F]+|&[oO][0-7]+|\d+"),
        (TokenType.STRING,     r'"(?:""|[^"\n])*"'),
        (TokenType.IDENTIFIER, r"[a-zA-Z_]\w*[$%!#&]?"),
        (TokenType.SYMBOL,     r"<>|<=|>=|[()\[\];.,:+\-*/^=<>&]"),
        (TokenType.UNKNOWN,    r"."),
    ]
)

# 8. PASCAL (Turbo Pascal / Free Pascal / Delphi)
PASCAL_CONFIG = LanguageConfig(
    name="pascal",
    case_insensitive=True,
    keywords={
        "program", "unit", "uses", "interface", "implementation",
        "begin", "end", "var", "const", "type", "label",
        "procedure", "function", "constructor", "destructor",
        "class", "record", "object", "array", "of", "set",
        "public", "private", "protected", "published", "virtual", "override", "static",
        "if", "then", "else", "case", "while", "do", "for", "to", "downto",
        "repeat", "until", "break", "continue", "exit", "goto",
        "and", "or", "not", "xor", "div", "mod", "in", "is", "as",
        "nil", "true", "false"
    },
    rules=[
        (TokenType.WHITESPACE, r"[ \t\r\n]+"),
        (TokenType.COMMENT,    r"//[^\n]*|\{[\s\S]*?\}|\(\*[\s\S]*?\*\)"),
        (TokenType.FLOAT,      COMMON_FLOAT),
        (TokenType.INT,        r"\$[0-9a-fA-F]+|\d+"),
        (TokenType.STRING,     r"'(?:''|[^'\n])*'"),
        (TokenType.IDENTIFIER, COMMON_IDENT),
        (TokenType.SYMBOL,     r":=|<>|<=|>=|\.\.|[()\[\];.,:+\-*/=<>@^]"),
        (TokenType.UNKNOWN,    r"."),
    ]
)


CONFIGS_BY_LANG = {
    "python": PYTHON_CONFIG,
    "py": PYTHON_CONFIG,
    "cpp": CPP_CONFIG,
    "c++": CPP_CONFIG,
    "java": JAVA_CONFIG,
    "kotlin": KOTLIN_CONFIG,
    "kt": KOTLIN_CONFIG,
    "swift": SWIFT_CONFIG,
    "javascript": JS_CONFIG,
    "js": JS_CONFIG,
    "basic": BASIC_CONFIG,
    "bas": BASIC_CONFIG,
    "qb": BASIC_CONFIG,
    "zx": BASIC_CONFIG,
    "pascal": PASCAL_CONFIG, 
    "pas": PASCAL_CONFIG, 
    "delphi": PASCAL_CONFIG
}


