import pytest
from syntax.lexer import Lexer, TokenType


@pytest.mark.parametrize(
    ("alias", "expected_name"),
    [
        ("py", "python"),
        ("python", "python"),
        (".cpp", "cpp"),
        ("c++", "cpp"),
        ("java", "java"),
        ("KT", "kotlin"),
        ("swift", "swift"),
        ("js", "javascript"),
    ],
)
def test_factory_and_aliases(alias: str, expected_name: str):
    """Проверка фабрики Lexer() по именам, алиасам и расширениям."""
    lexer = Lexer(alias)
    assert lexer.config.name == expected_name


def test_factory_unknown_language():
    """Неизвестный язык должен бросать ValueError."""
    with pytest.raises(ValueError):
        Lexer("brainfuck")


def test_python_indentation():
    """Проверка INDENT / DEDENT и игнорирования отступов внутри скобок в Python."""
    code = """
def update_ai(enemy):
    if enemy.hp > 0:
        items = [
            1,
            2
        ]
        enemy.attack()
    else:
        return False
print("done")
"""
    tokens = Lexer("py").tokenize(code)
    types = [t.type for t in tokens]

    assert types.count(TokenType.INDENT) == 3
    assert types.count(TokenType.DEDENT) == 3
    assert tokens[-1].type == TokenType.EOF

    lbracket_idx = next(i for i, t in enumerate(tokens) if t.value == "[")
    rbracket_idx = next(i for i, t in enumerate(tokens) if t.value == "]")
    inside_brackets = [t.type for t in tokens[lbracket_idx + 1 : rbracket_idx]]
    assert TokenType.INDENT not in inside_brackets
    assert TokenType.NEWLINE not in inside_brackets


def test_cpp_templates_directives_and_chars():
    """Проверка директив (#include), шаблонов (>>) и разделения CHAR vs STRING в C++."""
    code = """
#include <vector>
template <typename T>
std::vector<std::pair<int, float>> get_data() {
    char c = 'x';
    const char* s = "hello";
    return {};
}
"""
    tokens = Lexer("cpp").tokenize(code)

    assert tokens[0].type == TokenType.SYMBOL
    assert tokens[0].value == "#"
    assert tokens[1].type == TokenType.IDENTIFIER
    assert tokens[1].value == "include"

    char_tok = next(t for t in tokens if t.type == TokenType.CHAR)
    str_tok = next(t for t in tokens if t.type == TokenType.STRING)
    assert char_tok.value == "'x'"
    assert str_tok.value == '"hello"'

    symbols = [t.value for t in tokens if t.type == TokenType.SYMBOL]
    assert ">>" in symbols


def test_kotlin_annotations_and_multiline_strings():
    """Проверка аннотаций @ и многострочных строк с корректным счетом строк."""
    kt_code = '''
@AITask(priority = 1)
fun patrol() {
    val msg = """
        Line 1
        Line 2
    """
    val ch = 'A'
}
'''
    tokens = Lexer("kt").tokenize(kt_code)
    assert tokens[0].value == "@"
    assert tokens[1].value == "AITask"

    str_tok = next(t for t in tokens if t.type == TokenType.STRING)
    assert "Line 1" in str_tok.value

    ch_kw = next(t for t in tokens if t.value == "ch")
    assert ch_kw.line == 8


def test_swift_quotes():
    """В Swift нет CHAR — строковые литералы идут как STRING."""
    swift_code = 'let letter: Character = "S"'
    tokens = Lexer("swift").tokenize(swift_code)

    assert [t for t in tokens if t.type == TokenType.CHAR] == []
    assert len([t for t in tokens if t.type == TokenType.STRING]) == 1


def test_javascript_templates_and_dollar_ident():
    """Проверка шаблонных строк, знака $ в именах и строгого сравнения."""
    js_code = "const $enemy = `HP: ${hp}`; if ($enemy !== null) {}"
    tokens = Lexer("js").tokenize(js_code)

    idents = [t.value for t in tokens if t.type == TokenType.IDENTIFIER]
    assert "$enemy" in idents

    str_tok = next(t for t in tokens if t.type == TokenType.STRING)
    assert str_tok.value == "`HP: ${hp}`"

    symbols = [t.value for t in tokens if t.type == TokenType.SYMBOL]
    assert "!==" in symbols


def test_line_and_column_tracking():
    """Проверка точных координат (line, col, start, end) для ошибок и редактора."""
    code = "int a = 10;\nfloat b = 3.14;"
    tokens = Lexer("cpp").tokenize(code)

    float_tok = next(t for t in tokens if t.value == "float")
    num_tok = next(t for t in tokens if t.type == TokenType.FLOAT)

    assert float_tok.line == 2
    assert float_tok.col == 1
    assert num_tok.line == 2
    assert num_tok.col == 11
    assert code[num_tok.start : num_tok.end] == "3.14"
