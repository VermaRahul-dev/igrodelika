import pytest

from syntax.ast.nodes import (
    CallNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
    StatementNode,
    StatementType,
    VariableNode,
)
from syntax.lexer import Lexer
from syntax.parsers.code.basic_parser import BasicParser


def parse_basic(code: str) -> ModuleNode:
    """Helper to tokenize and parse BASIC code into a ModuleNode."""
    tokens = Lexer("basic").tokenize(code)
    return BasicParser(tokens, file_path="game.bas", source_text=code).parse()


# =====================================================================
# 1. ZX SPECTRUM BASIC (LINE NUMBERS, COLONS, PRINT AT, PLOT, GOSUB)
# =====================================================================

def test_zx_spectrum_listing():
    code = """
10 REM ZX SPECTRUM MINI GAME
20 BORDER 0: PAPER 0: INK 7: CLS
30 LET x = 15: LET y = 10: LET score = 0
40 PRINT AT y, x; INK 2; "*"
50 PLOT 128, 96: DRAW 20, 10: BEEP 0.1, 12
60 IF INKEY$ = "q" THEN GOTO 200
70 GOSUB 500
80 GOTO 40
200 PRINT "GAME OVER": STOP
500 LET score = score + 10: RETURN
"""
    mod = parse_basic(code)
    assert mod.errors == []

    labels = [
        stmt.target.value
        for stmt in mod.global_body
        if isinstance(stmt, StatementNode) and stmt.type == StatementType.LABEL and isinstance(stmt.target, LiteralNode)
    ]
    assert labels == [10, 20, 30, 40, 50, 60, 70, 80, 200, 500]

    print_stmts = [
        stmt.value
        for stmt in mod.global_body
        if isinstance(stmt, StatementNode)
        and stmt.type == StatementType.EXPR
        and isinstance(stmt.value, CallNode)
        and isinstance(stmt.value.callee, VariableNode)
        and stmt.value.callee.name == "PRINT"
    ]
    assert len(print_stmts) == 2
    assert len(print_stmts[0].arguments) == 3

    if_stmts = [s for s in mod.global_body if isinstance(s, StatementNode) and s.type == StatementType.IF]
    assert len(if_stmts) == 1
    goto_stmt = if_stmts[0].body[0]
    assert isinstance(goto_stmt, StatementNode) and goto_stmt.type == StatementType.GOTO
    assert isinstance(goto_stmt.target, LiteralNode) and goto_stmt.target.value == 200

    gosubs = [s for s in mod.global_body if isinstance(s, StatementNode) and s.type == StatementType.GOSUB]
    assert len(gosubs) == 1 and gosubs[0].target.value == 500


# =====================================================================
# 2. STRUCTURED QBASIC / FREEBASIC (SUB, FUNCTION, BLOCK IF, FOR, WHILE)
# =====================================================================

def test_structured_qbasic_sub_and_functions():
    code = """
CONST MAX_HP = 100
DIM hp AS INTEGER = 100

FUNCTION ComputeDamage(base AS INTEGER, mult AS SINGLE) AS INTEGER
    DIM total AS INTEGER
    total = base * mult
    IF total > MAX_HP THEN
        ComputeDamage = MAX_HP
    ELSEIF total < 0 THEN
        ComputeDamage = 0
    ELSE
        ComputeDamage = total
    END IF
END FUNCTION

SUB TickEnemies(count AS INTEGER)
    DIM i AS INTEGER
    FOR i = 1 TO count STEP 1
        hp = hp - 5
    NEXT i
    WHILE hp > 0
        hp = hp - 1
    WEND
END SUB
"""
    mod = parse_basic(code)
    assert mod.errors == []

    const_stmt, dim_stmt = mod.global_body[0], mod.global_body[1]
    assert isinstance(const_stmt, StatementNode) and const_stmt.type == StatementType.VAR_DECL
    assert const_stmt.target.is_mutable is False
    assert isinstance(dim_stmt, StatementNode) and dim_stmt.type == StatementType.VAR_DECL
    assert dim_stmt.target.is_mutable is True

    assert "ComputeDamage" in mod.global_functions
    fn = mod.global_functions["ComputeDamage"]
    assert isinstance(fn, MethodNode)
    assert fn.return_type is not None and fn.return_type.name == "INTEGER"
    assert len(fn.parameters) == 2

    if_node = fn.body[2]
    assert isinstance(if_node, StatementNode) and if_node.type == StatementType.IF
    assert len(if_node.else_body) == 1
    elseif_node = if_node.else_body[0]
    assert isinstance(elseif_node, StatementNode) and elseif_node.type == StatementType.IF
    assert len(elseif_node.else_body) == 1

    assert "TickEnemies" in mod.global_functions
    sub_fn = mod.global_functions["TickEnemies"]
    for_node, while_node = sub_fn.body[1], sub_fn.body[2]
    assert isinstance(for_node, StatementNode) and for_node.type == StatementType.FOR
    assert isinstance(while_node, StatementNode) and while_node.type == StatementType.WHILE

# =====================================================================
# 3. DEF FN & ERROR RECOVERY
# =====================================================================

def test_def_fn_and_error_recovery():
    code = """
10 DEF FN dist(x, y) = SQR(x ^ 2 + y ^ 2)
20 LET a = (
30 PRINT "STILL RUNNING"
"""
    mod = parse_basic(code)
    assert "FN_dist" in mod.global_functions
    assert len(mod.errors) >= 1


# =====================================================================
# 4. DO..LOOP, DATA/READ & SUB CALLS WITHOUT PARENTHESES
# =====================================================================

def test_do_loop_and_data_read():
    code = """
DATA 10, 20, 30
RESTORE
READ x, y, z

DO
    x = x + 1
LOOP UNTIL x >= 15

DrawSprite x, y, 2
"""
    mod = parse_basic(code)
    assert mod.errors == []

    calls = [
        s.value.callee.name
        for s in mod.global_body
        if isinstance(s, StatementNode) and s.type == StatementType.EXPR and isinstance(s.value, CallNode)
    ]
    assert calls == ["DATA", "RESTORE", "READ", "DrawSprite"]

    do_loops = [s for s in mod.global_body if isinstance(s, StatementNode) and s.type == StatementType.WHILE]
    assert len(do_loops) == 1
    assert do_loops[0].condition is not None


# =====================================================================
# 5. ERROR RECOVERY INSIDE SUBROUTINES
# =====================================================================

def test_basic_error_recovery_in_sub():
    code = """
SUB BrokenSub()
    LET x = 1 +
    PRINT "AFTER ERROR"
END SUB

SUB HealthySub()
    PRINT "OK"
END SUB
"""
    mod = parse_basic(code)
    assert len(mod.errors) >= 1
    assert "HealthySub" in mod.global_functions


# =====================================================================
# 6. RETRO GAME EDGE CASES (NESTED LOOPS, MIXED CASE, STRING $, EMPTY PRINT)
# =====================================================================

def test_retro_game_edge_cases():
    code = """
10 DIM grid(8, 8)
20 let player$ = "HERO"
30 For y = 1 To 8
40   for x = 1 to 8
50     LET grid(x, y) = 0
60   next x
70 Next y
80 print
90 If x <> 0 And Not (y < 0 Or player$ = "") Then Print player$; " READY"
"""
    mod = parse_basic(code)
    assert mod.errors == []

    # Empty PRINT on line 80 (top-level)
    top_prints = [
        s.value
        for s in mod.global_body
        if isinstance(s, StatementNode)
        and s.type == StatementType.EXPR
        and isinstance(s.value, CallNode)
        and s.value.callee.name == "PRINT"
    ]
    assert len(top_prints) == 1
    assert top_prints[0].arguments == []

    # Second PRINT inside the THEN branch of line 90 IF statement
    if_stmts = [s for s in mod.global_body if isinstance(s, StatementNode) and s.type == StatementType.IF]
    assert len(if_stmts) == 1
    inner_print = if_stmts[0].body[0].value
    assert isinstance(inner_print, CallNode) and inner_print.callee.name == "PRINT"
    assert len(inner_print.arguments) == 2

# =====================================================================
# 7. MULTI-VARIABLE DIM & CONST DECLARATIONS
# =====================================================================

def test_basic_multi_dim_and_const():
    code = """
CONST MAX_HP = 100, MIN_HP = 0
DIM x, y, z AS INTEGER
"""
    mod = parse_basic(code)
    assert mod.errors == []
    assert len(mod.global_body) == 2

    const_stmt, dim_stmt = mod.global_body

    # CONST MAX_HP = 100, MIN_HP = 0
    assert isinstance(const_stmt, StatementNode) and const_stmt.type == StatementType.VAR_DECL
    assert len(const_stmt.inits) == 2
    assert [s.target.name for s in const_stmt.inits] == ["MAX_HP", "MIN_HP"]
    assert all(s.target.is_mutable is False for s in const_stmt.inits)

    # DIM x, y, z AS INTEGER -> shared type INTEGER propagated to x and y
    assert isinstance(dim_stmt, StatementNode) and dim_stmt.type == StatementType.VAR_DECL
    assert len(dim_stmt.inits) == 3
    assert [s.target.name for s in dim_stmt.inits] == ["x", "y", "z"]
    assert all(s.target.type_hint is not None and s.target.type_hint.name == "INTEGER" for s in dim_stmt.inits)
    assert all(s.target.is_mutable is True for s in dim_stmt.inits)
