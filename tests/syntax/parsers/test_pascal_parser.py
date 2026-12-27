import pytest

from syntax.ast.nodes import (
    AccessLevel,
    ClassNode,
    EnumNode,
    ImportNode,
    LiteralNode,
    MethodNode,
    ModuleNode,
    PropertyNode,
    StatementNode,
    StatementType,
)
from syntax.lexer import Lexer
from syntax.parsers.code.pascal_parser import PascalParser

def parse_pascal(code: str) -> ModuleNode:
    """Helper to tokenize and parse Pascal code into a ModuleNode."""
    tokens = Lexer("pascal").tokenize(code)
    return PascalParser(tokens, file_path="game.pas", source_text=code).parse()

# =====================================================================
# 1. TURBO PASCAL PROGRAM (USES, CONST, VAR, RECORD, MAIN BEGIN..END.)
# =====================================================================

def test_turbo_pascal_program():
    code = """
program GoblinQuest;
uses Crt, SysUtils;

const
  MAX_HP = 100;

type
  TAIState = (stIdle, stChase, stAttack);
  TVec2 = record
    x, y: Real;
  end;

var
  score: Integer;
  isRunning: Boolean;

function ClampHP(hp: Integer): Integer;
begin
  if hp > MAX_HP then
    Result := MAX_HP
  else
    Result := hp;
end;

begin
  score := 0;
  isRunning := True;
  score := ClampHP(150);
end.
"""
    mod = parse_pascal(code)
    assert mod.errors == []

    # Check uses
    assert len(mod.imports) == 1
    assert isinstance(mod.imports[0], ImportNode)
    assert mod.imports[0].items == ["Crt", "SysUtils"]

    # Check Enum & Record
    enums = [n for n in mod.global_body if isinstance(n, EnumNode)]
    assert len(enums) == 1 and enums[0].name == "TAIState"
    assert [m.name for m in enums[0].members] == ["stIdle", "stChase", "stAttack"]

    assert "TVec2" in mod.classes
    vec_cls = mod.classes["TVec2"]
    assert vec_cls.is_value_type is True
    props = {p.name: p for p in vec_cls.body if isinstance(p, PropertyNode)}
    assert set(props.keys()) == {"x", "y"}

    # Check Function & Main Block
    assert "ClampHP" in mod.global_functions
    assert mod.global_functions["ClampHP"].return_type.name == "Integer"
    assert "main" in mod.global_functions

# =====================================================================
# 2. DELPHI / FREE PASCAL UNIT & OOP CLASSES
# =====================================================================

def test_delphi_unit_and_class():
    code = """
unit GoblinUnit;

interface

type
  TGoblin = class(TEnemy)
  private
    FHealth: Integer;
  public
    constructor Create(StartHp: Integer);
    procedure Attack(Damage: Integer); virtual;
  end;

implementation

constructor TGoblin.Create(StartHp: Integer);
begin
  FHealth := StartHp;
end;

procedure TGoblin.Attack(Damage: Integer);
begin
  if FHealth > 0 then
  begin
    FHealth := FHealth - Damage;
  end;
end;

end.
"""
    mod = parse_pascal(code)
    assert mod.errors == []

    assert "TGoblin" in mod.classes
    cls = mod.classes["TGoblin"]
    assert cls.is_value_type is False
    assert [b.name for b in cls.base_types] == ["TEnemy"]

    props = {p.name: p for p in cls.body if isinstance(p, PropertyNode)}
    assert props["FHealth"].access == AccessLevel.PRIVATE

    # Out-of-line implementations
    assert "TGoblin.Create" in mod.global_functions
    assert mod.global_functions["TGoblin.Create"].is_constructor is True
    assert "TGoblin.Attack" in mod.global_functions

# =====================================================================
# 3. LOOPS (FOR..TO/DOWNTO, WHILE, REPEAT..UNTIL) & GOTO LABELS
# =====================================================================

def test_pascal_loops_and_goto():
    code = """
procedure RunLoop;
label 10;
var
  i, total: Integer;
begin
  total := 0;
  for i := 1 to 5 do
    total := total + i;
  for i := 5 downto 1 do
    total := total - 1;
  while total < 10 do
    total := total + 2;
  repeat
    total := total - 1;
  until total <= 0;
10:
  if total < 0 then
    goto 10;
end;
"""
    mod = parse_pascal(code)
    assert mod.errors == []

    fn = mod.global_functions["RunLoop"]
    stmts = [s for s in fn.body if isinstance(s, StatementNode)]
    types = [s.type for s in stmts]
    assert StatementType.FOR in types
    assert StatementType.WHILE in types
    assert StatementType.LABEL in types
    assert StatementType.IF in types

# =====================================================================
# 4. ERROR RECOVERY
# =====================================================================

def test_pascal_error_recovery():
    code = """
procedure BrokenProc;
begin
  x := 1 + ;
  y := 2;
end;

procedure HealthyProc;
begin
  Exit;
end;
"""
    mod = parse_pascal(code)
    assert len(mod.errors) >= 1
    assert "HealthyProc" in mod.global_functions
