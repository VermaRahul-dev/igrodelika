import math
import pytest

# TODO: Adjust import path to match your YAML parser package location
from syntax.ast.value_section_nodes import CodeValue, SectionDict, ValueDict
from syntax.parsers.indented_parser import IndentedParser
from syntax.parsers.value_parser import ValueParser


# =====================================================================
# 1. SCALARS, UNITS, HEX COLORS & INLINE COMMENTS
# =====================================================================

def test_scalars_and_literals():
    text = """
int_val: 42
neg_int: -15
float_val: 3.14
sci_float: 1.5e-3
bool_true: true
bool_false: FALSE
none_val: null
none_py: None
plain_str: Goblin King
quoted_single: 'hello: #not_a_comment'
quoted_double: "world:"
empty_map: {}
"""
    res = IndentedParser.parse(text)
    assert res["int_val"] == 42
    assert res["neg_int"] == -15
    assert math.isclose(res["float_val"], 3.14)
    assert math.isclose(res["sci_float"], 0.0015)
    assert res["bool_true"] is True
    assert res["bool_false"] is False
    assert res["none_val"] is None
    assert res["none_py"] is None
    assert res["plain_str"] == "Goblin King"
    assert res["quoted_single"] == "hello: #not_a_comment"
    assert res["quoted_double"] == "world:"
    assert isinstance(res["empty_map"], ValueDict) and len(res["empty_map"]) == 0


def test_hex_colors_and_comments_coexistence():
    text = """
# Full-line comment
empty_section: # comment after empty section
    child: 10
rgb_short: #f0a
rgba_short: #f0a8
rgb_full: #ffaabb
rgba_full: #ffaabbcc # inline comment after hex color!
quoted_color: "#336699"
inline_map_with_colors: { bg: #112233, fg: #ffffff80, label: "HP" } # trailing comment
"""
    res = IndentedParser.parse(text)

    assert isinstance(res["empty_section"], SectionDict)
    assert res["empty_section"]["child"] == 10

    # #f0a -> (1.0, 0.0, 0xaa/255, 1.0)
    assert len(res["rgb_short"]) == 4
    assert math.isclose(res["rgb_short"][0], 1.0)
    assert math.isclose(res["rgb_short"][1], 0.0)
    assert math.isclose(res["rgb_short"][2], 0xAA / 255)
    assert math.isclose(res["rgb_short"][3], 1.0)

    # #f0a8 -> alpha = 0x88 / 255
    assert math.isclose(res["rgba_short"][3], 0x88 / 255)

    # #ffaabbcc -> RGBA
    assert math.isclose(res["rgba_full"][0], 1.0)
    assert math.isclose(res["rgba_full"][1], 0xAA / 255)
    assert math.isclose(res["rgba_full"][2], 0xBB / 255)
    assert math.isclose(res["rgba_full"][3], 0xCC / 255)

    assert math.isclose(res["quoted_color"][0], 0x33 / 255)
    assert math.isclose(res["inline_map_with_colors"]["bg"][2], 0x33 / 255)
    assert math.isclose(res["inline_map_with_colors"]["fg"][3], 0x80 / 255)
    assert res["inline_map_with_colors"]["label"] == "HP"


def test_dimensions_and_inline_sequences():
    text = """
width: 100dp
height: 50%
offset: -12.5px
padding: (10dp, 20dp)
sprites: [idle.png, run_1.png, run_2.png]
comma_list: 1, 2, 3
multiline_list: [
    10dp,
    20dp,
    #ff0000
]
"""
    res = IndentedParser.parse(text)
    assert res["width"] == (100, "dp")
    assert res["height"] == (50, "%")
    assert res["offset"] == (-12.5, "px")
    assert res["padding"] == ((10, "dp"), (20, "dp"))
    assert res["sprites"] == ["idle.png", "run_1.png", "run_2.png"]
    assert res["comma_list"] == [1, 2, 3]
    assert res["multiline_list"][0] == (10, "dp")
    assert len(res["multiline_list"][2]) == 4


# =====================================================================
# 2. CODE SLOTS, MULTILINE TEXT & EMBEDDED CodeValue BLOCKS
# =====================================================================

def test_code_slots_and_embedded_code_blocks():
    text = '''
slot_expr: {{ player.hp * 2 }}
quoted_slot: "{{ self.width + 10 }}"
multiline_slot: {{
    if enemy.hp < 10:
        enemy.flee()
}}
plain_docstring: """
Just a normal multiline
description text.
"""
ai_python: """python
def on_tick(goblin):
    if goblin.hp < 20:
        goblin.x -= 1
"""
ai_kotlin: """kotlin
fun onTick(goblin: Goblin) {
    goblin.x += 1
}
"""
'''
    res = IndentedParser.parse(text)

    assert res["slot_expr"] == "{{ player.hp * 2 }}"
    assert res["quoted_slot"] == '"{{ self.width + 10 }}"'
    assert "enemy.flee()" in res["multiline_slot"]

    # Plain """\n...""" stays a regular str
    assert isinstance(res["plain_docstring"], str)
    assert "Just a normal multiline" in res["plain_docstring"]

    # """lang\n...""" becomes CodeValue with dedented code!
    py_code = res["ai_python"]
    assert isinstance(py_code, CodeValue)
    assert py_code.lang == "python"
    assert py_code.code.startswith("def on_tick(goblin):")
    assert "    if goblin.hp < 20:" in py_code.code

    kt_code = res["ai_kotlin"]
    assert isinstance(kt_code, CodeValue)
    assert kt_code.lang == "kotlin"
    assert kt_code.code.startswith("fun onTick(goblin: Goblin) {")

# =====================================================================
# 3. YAML DASH SEQUENCES (-), NESTED SECTIONS & REPEATED KEYS
# =====================================================================

def test_yaml_dash_lists_and_nested_dicts():
    text = """
tags:
  - boss
  - undead
  - #ff00aa
compact_list:
- alpha
- beta

enemies:
  - name: Goblin
    hp: 100
    tint: #00ff00
    ai: '''python
    def step(e):
        e.x += 1
    '''
  - name: Dragon
    hp: 5000
    stats:
      armor: 50
      fire: true
"""
    res = IndentedParser.parse(text)

    assert len(res["tags"]) == 3
    assert res["tags"][0] == "boss"
    assert res["tags"][1] == "undead"
    assert len(res["tags"][2]) == 4  # #ff00aa parsed as RGBA tuple

    assert res["compact_list"] == ["alpha", "beta"]

    assert isinstance(res["enemies"], list) and len(res["enemies"]) == 2
    goblin, dragon = res["enemies"]
    assert isinstance(goblin, SectionDict)
    assert goblin["name"] == "Goblin"
    assert goblin["hp"] == 100
    assert len(goblin["tint"]) == 4
    assert isinstance(goblin["ai"], CodeValue) and goblin["ai"].lang == "python"

    assert dragon["name"] == "Dragon"
    assert dragon["hp"] == 5000
    assert dragon["stats"]["armor"] == 50
    assert dragon["stats"]["fire"] is True


def test_repeated_section_keys_become_list():
    text = """
layer:
  id: background
  z: 0
layer:
  id: foreground
  z: 10
"""
    res = IndentedParser.parse(text)
    assert isinstance(res["layer"], list)
    assert len(res["layer"]) == 2
    assert res["layer"][0]["id"] == "background"
    assert res["layer"][1]["z"] == 10


# =====================================================================
# 4. SYNTAX ERRORS & EDGE CASES
# =====================================================================

def test_syntax_errors():
    # Missing colon in mapping
    with pytest.raises(SyntaxError):
        IndentedParser.parse("invalid_line_without_colon")

    # Dash item without parent key
    with pytest.raises(SyntaxError):
        IndentedParser.parse("- orphan_item")

    # Unclosed multiline code block
    with pytest.raises(SyntaxError):
        IndentedParser.parse('script: """python\ndef broken():\n    pass')

    # Unbalanced brackets
    with pytest.raises(SyntaxError):
        IndentedParser.parse("arr: [1, 2, 3")

    # Empty input returns empty dict
    assert IndentedParser.parse("") == {}
    assert IndentedParser.parse("   \n# only comment\n") == {}
