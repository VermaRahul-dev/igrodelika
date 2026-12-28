from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Dict, List, Optional, Union


# =====================================================================
# ENUMS (can be moved to a separate enums.py if preferred)
# =====================================================================

class AccessLevel(Enum):
    PUBLIC = auto()
    PRIVATE = auto()
    PROTECTED = auto()
    INTERNAL = auto()

class StatementType(Enum):
    ASSIGN = auto()          # x = 10, x += 5
    VAR_DECL = auto()        # int x = 10, val x = 10
    RETURN = auto()          # return x
    IF = auto()              # if / elif / else
    WHILE = auto()           # while (cond)
    FOR = auto()             # C-style for(init; cond; update)
    FOREACH = auto()         # for item in collection
    SWITCH = auto()          # switch / when
    CASE = auto()            # case X:
    BREAK = auto()
    CONTINUE = auto()
    PASS = auto()
    LABEL = auto()           # 10 (BASIC line number) or loop_start: (C++/Pascal/Kotlin)
    GOTO = auto()            # GOTO 10 / goto loop_start
    GOSUB = auto()           # GOSUB 500 (BASIC subroutine call)
    EXPR = auto()            # Standalone expression statement: enemy.attack()

# =====================================================================
# BASE & META NODES
# =====================================================================

@dataclass(kw_only=True)
class ASTNode:
    """Root base class for all nodes in Igrodelika UAST."""
    line_number: int = 0
    col_offset: int = 0
    pos: int = 0
    pos_after: int = 0


@dataclass(kw_only=True)
class ErrorNode(ASTNode):
    """Syntax error node used to collect multiple parsing errors in a single pass."""
    message: str
    filename: str = ""
    bad_line: str = ""


@dataclass(kw_only=True)
class CommentNode(ASTNode):
    """Comments and docstrings preserved for the code editor and localization tools."""
    text: str
    type: str = "inline"     # 'inline' (#, //) or 'block' (/* */, ''' ''')
    is_doc: bool = False     # True for docstrings (""") and KDoc/JSDoc (/**)


@dataclass(kw_only=True)
class DirectiveNode(ASTNode):
    """Preprocessor and shader directives: #include <vector>, #version 330, #if."""
    name: str                # 'include', 'define', 'version', 'pragma', 'if'
    raw_args: str = ""       # Raw argument text until the end of the line


@dataclass(kw_only=True)
class ImportNode(ASTNode):
    """Universal import node: import math as m, from sys import exit, #include "ai.h"."""
    module: str
    items: List[str] = field(default_factory=list)
    alias: Optional[str] = None
    is_local: bool = False   # True for #include "file.h" or relative imports


@dataclass(kw_only=True)
class AnnotationNode(ASTNode):
    """Decorators and annotations: @Override, @AITask(priority=1)."""
    name: str
    arguments: List[BaseExpression] = field(default_factory=list)
    keyword_args: Dict[str, BaseExpression] = field(default_factory=dict)

# =====================================================================
# TYPES & GENERICS
# =====================================================================

@dataclass(kw_only=True)
class TypeNode(ASTNode):
    """Universal type representation: int, std::vector<float>, String?, int*."""
    name: str
    arguments: List[TypeNode] = field(default_factory=list)
    is_primitive: bool = False
    is_nullable: bool = False    # e.g., String? in Kotlin / Swift
    pointer_depth: int = 0       # e.g., int* -> 1, char** -> 2 (C++)
    is_reference: bool = False   # e.g., int& in C++


@dataclass(kw_only=True)
class GenericNode(ASTNode):
    """Generic/template type parameter declaration: <T> or <T : Comparable>."""
    name: str
    bound: Optional[TypeNode] = None


# =====================================================================
# DECLARATIONS (MODULES, CLASSES, METHODS, PROPERTIES, VARIABLES)
# =====================================================================

@dataclass(kw_only=True)
class BaseExpression(ASTNode):
    """Base class for all evaluable expressions (math, calls, literals, collections)."""
    pass


@dataclass(kw_only=True)
class VariableNode(BaseExpression):
    """Variable declaration, function parameter, or enum member."""
    name: str
    type_hint: Optional[TypeNode] = None
    initial_value: Optional[BaseExpression] = None

    is_mutable: bool = True
    is_vararg: bool = False      # *args in Python or vararg in Kotlin
    is_kwarg: bool = False       # **kwargs in Python


@dataclass(kw_only=True)
class MethodNode(ASTNode):
    """Canonical representation of a standalone function or class method."""
    name: str
    parameters: List[VariableNode] = field(default_factory=list)
    return_type: Optional[TypeNode] = None
    body: List[ASTNode] = field(default_factory=list)

    docstring: Optional[CommentNode] = None
    generics: List[GenericNode] = field(default_factory=list)
    annotations: List[AnnotationNode] = field(default_factory=list)

    access: Optional[AccessLevel] = None
    is_static: bool = False
    is_class_level: bool = False
    is_instance_level: bool = True
    is_global: bool = False          # True if declared at module scope
    is_constructor: bool = False     # __init__, constructor, init, ClassName()
    first_param_is_this: bool = False


@dataclass(kw_only=True)
class PropertyNode(ASTNode):
    """Class field or computed property (with optional getter/setter)."""
    name: str
    type_hint: Optional[TypeNode] = None
    initial_value: Optional[BaseExpression] = None

    is_mutable: bool = True
    access: Optional[AccessLevel] = None
    is_static: bool = False
    is_class_level: bool = False
    is_instance_level: bool = True

    getter_method: Optional[MethodNode] = None
    setter_method: Optional[MethodNode] = None
    docstring: Optional[CommentNode] = None
    annotations: List[AnnotationNode] = field(default_factory=list)


@dataclass(kw_only=True)
class AccessSpecifierNode(ASTNode):
    """C++ access specifier label inside a class body: public:, private:, protected:."""
    access: AccessLevel

@dataclass(kw_only=True)
class ClassNode(ASTNode):
    """Universal representation of a class, struct, interface, or protocol."""
    name: str
    base_types: List[TypeNode] = field(default_factory=list)
    is_interface: bool = False
    is_value_type: bool = False      # struct in C++ / Swift, data class
    is_frozen: bool = False
    generics: List[GenericNode] = field(default_factory=list)
    body: List[ASTNode] = field(default_factory=list)
    specifiers: List[str] = field(default_factory=list)
    docstring: Optional[CommentNode] = None
    annotations: List[AnnotationNode] = field(default_factory=list)


@dataclass(kw_only=True)
class EnumNode(ASTNode):
    """Enumeration declaration: enum Color { RED = 1, GREEN = 2 }."""
    name: str
    members: List[VariableNode] = field(default_factory=list)
    base_types: List[TypeNode] = field(default_factory=list)
    annotations: List[AnnotationNode] = field(default_factory=list)


@dataclass(kw_only=True)
class ModuleNode(ASTNode):
    """Root AST node representing a single source file or script."""
    file_path: str = ""
    source_text: str = ""
    errors: List[ErrorNode] = field(default_factory=list)
    global_body: List[ASTNode] = field(default_factory=list)

    @property
    def classes(self) -> Dict[str, ClassNode]:
        return {node.name: node for node in self.global_body if isinstance(node, ClassNode)}

    @property
    def global_functions(self) -> Dict[str, MethodNode]:
        return {node.name: node for node in self.global_body if isinstance(node, MethodNode)}

    @property
    def imports(self) -> List[ImportNode]:
        return [node for node in self.global_body if isinstance(node, ImportNode)]

    @property
    def directives(self) -> List[DirectiveNode]:
        return [node for node in self.global_body if isinstance(node, DirectiveNode)]


# =====================================================================
# STATEMENTS
# =====================================================================

@dataclass(kw_only=True)
class StatementNode(ASTNode):
    """Control flow structures, loops, assignments, and declaration statements."""
    type: StatementType
    operator: str = "="                  # Assignment operator: '=', '+=', '-=', '*='
    target: Optional[BaseExpression] = None
    value: Optional[BaseExpression] = None
    condition: Optional[BaseExpression] = None
    collection: Optional[BaseExpression] = None
    update: Optional[ASTNode] = None
    body: List[ASTNode] = field(default_factory=list)
    else_body: List[ASTNode] = field(default_factory=list)

    # C-style for(init; cond; step) with comma-separated sections
    inits: List[ASTNode] = field(default_factory=list)
    updates: List[ASTNode] = field(default_factory=list)


# =====================================================================
# EXPRESSIONS
# =====================================================================

@dataclass(kw_only=True)
class LiteralNode(BaseExpression):
    """Constant literals: 5, 3.14, "Hello", 'a', True, None."""
    value: Union[int, float, str, bool, None]
    raw_type: Optional[str] = None       # 'int', 'float', 'string', 'char', 'bool', 'null'


@dataclass(kw_only=True)
class AccessNode(BaseExpression):
    """Member or namespace access expression: obj.hp or std::cout."""
    object: BaseExpression
    property: str
    is_null_safe: bool = False           # Safe call/access operator (?.) in Kotlin/Swift/JS
    sep: str = "."

@dataclass(kw_only=True)
class SubscriptNode(BaseExpression):
    """Index and slice access: arr[0], map["key"], list[1:3:1]."""
    value: BaseExpression
    index: Optional[BaseExpression] = None
    slice_start: Optional[BaseExpression] = None
    slice_stop: Optional[BaseExpression] = None
    slice_step: Optional[BaseExpression] = None


@dataclass(kw_only=True)
class BinaryOpNode(BaseExpression):
    """Binary operations: a + b, x > 5, flag1 && flag2."""
    left: BaseExpression
    op: str
    right: BaseExpression


@dataclass(kw_only=True)
class UnaryOpNode(BaseExpression):
    """Unary operations: -x, !flag, ++i, i++."""
    op: str
    operand: BaseExpression
    is_postfix: bool = False


@dataclass(kw_only=True)
class TernaryOpNode(BaseExpression):
    """Ternary conditional expression: cond ? a : b or a if cond else b."""
    condition: BaseExpression
    true_expr: BaseExpression
    false_expr: BaseExpression


@dataclass(kw_only=True)
class RangeNode(BaseExpression):
    """Range expressions: 1..10 (Kotlin), 1..<10 (Swift)."""
    left: BaseExpression
    right: BaseExpression
    operator: str


@dataclass(kw_only=True)
class CallNode(BaseExpression):
    """Function or method invocation: attack(target, damage=10)."""
    callee: BaseExpression
    arguments: List[BaseExpression] = field(default_factory=list)
    keyword_args: Dict[str, BaseExpression] = field(default_factory=dict)


@dataclass(kw_only=True)
class NewNode(BaseExpression):
    """Object instantiation expression: new Enemy(100)."""
    type_ref: TypeNode
    arguments: List[BaseExpression] = field(default_factory=list)


@dataclass(kw_only=True)
class ListNode(BaseExpression):
    """Array/List literal expression: [1, 2, 3] or []."""
    elements: List[BaseExpression] = field(default_factory=list)
    type_meta: Optional[str] = None


@dataclass(kw_only=True)
class DictNode(BaseExpression):
    """Dictionary/Map literal expression: {'a': 1, 'b': 2}."""
    keys: List[BaseExpression] = field(default_factory=list)
    values: List[BaseExpression] = field(default_factory=list)
    type_meta: Optional[str] = None


@dataclass(kw_only=True)
class TupleNode(BaseExpression):
    """Tuple literal expression: (1, 2, 3)."""
    elements: List[BaseExpression] = field(default_factory=list)
    type_meta: Optional[str] = None
