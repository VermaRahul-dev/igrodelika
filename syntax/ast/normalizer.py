from __future__ import annotations

from dataclasses import replace
from typing import Dict, List, Optional, Tuple

from syntax.ast.nodes import (
    AccessNode,
    ASTNode,
    BaseExpression,
    BinaryOpNode,
    CallNode,
    ClassNode,
    DictNode,
    ListNode,
    MethodNode,
    ModuleNode,
    PropertyNode,
    StatementNode,
    StatementType,
    SubscriptNode,
    TupleNode,
    TypeNode,
    UnaryOpNode,
    VariableNode,
)

CANONICAL_TYPE_MAP: Dict[str, str] = {
    "int": "Int",
    "integer": "Int",
    "long": "Int",
    "longint": "Int",
    "int64": "Int",
    "short": "Int",
    "byte": "Int",
    "float": "Float",
    "double": "Float",
    "single": "Float",
    "real": "Float",
    "extended": "Float",
    "bool": "Bool",
    "boolean": "Bool",
    "str": "String",
    "string": "String",
    "std::string": "String",
    "char": "Char",
    "void": "Void",
    "none": "Void",
    "unit": "Void",
    "list": "List",
    "array": "List",
    "arraylist": "List",
    "std::vector": "List",
    "vector": "List",
    "dict": "Dict",
    "map": "Dict",
    "hashmap": "Dict",
    "dictionary": "Dict",
    "std::map": "Dict",
    "std::unordered_map": "Dict",
    "set": "Set",
    "hashset": "Set",
    "std::set": "Set",
}

LIST_FACTORY_CALLS = {
    "listOf",
    "mutableListOf",
    "arrayOf",
    "List.of",
    "Arrays.asList",
}

# Canonical API table: (domain, method) -> {target_lang_or_profile: rendered_callee_name}
DEFAULT_API_TABLE: Dict[Tuple[str, str], Dict[str, str]] = {
    ("io", "print"): {
        "python": "print",
        "python:kivy": "engine.io.print",
        "cpp": "std::cout",
        "java": "System.out.println",
        "kotlin": "println",
        "swift": "print",
        "javascript": "console.log",
        "basic": "PRINT",
        "pascal": "Writeln",
    },
    ("io", "input"): {
        "python": "input",
        "python:kivy": "engine.io.input",
        "cpp": "std::cin",
        "java": "System.console().readLine",
        "kotlin": "readln",
        "swift": "readLine",
        "javascript": "prompt",
        "basic": "INPUT",
        "pascal": "Readln",
    },
    ("math", "sqrt"): {
        "python": "math.sqrt",
        "python:numpy": "np.sqrt",
        "cpp": "std::sqrt",
        "java": "Math.sqrt",
        "kotlin": "kotlin.math.sqrt",
        "swift": "sqrt",
        "javascript": "Math.sqrt",
        "basic": "SQR",
        "pascal": "Sqrt",
    },
    ("math", "sin"): {
        "python": "math.sin",
        "python:numpy": "np.sin",
        "cpp": "std::sin",
        "java": "Math.sin",
        "kotlin": "kotlin.math.sin",
        "swift": "sin",
        "javascript": "Math.sin",
        "basic": "SIN",
        "pascal": "Sin",
    },
    ("math", "cos"): {
        "python": "math.cos",
        "python:numpy": "np.cos",
        "cpp": "std::cos",
        "java": "Math.cos",
        "kotlin": "kotlin.math.cos",
        "swift": "cos",
        "javascript": "Math.cos",
        "basic": "COS",
        "pascal": "Cos",
    },
    ("math", "abs"): {
        "python": "abs",
        "python:numpy": "np.abs",
        "cpp": "std::abs",
        "java": "Math.abs",
        "kotlin": "kotlin.math.abs",
        "swift": "abs",
        "javascript": "Math.abs",
        "basic": "ABS",
        "pascal": "Abs",
    },
    ("os", "sleep"): {
        "python": "time.sleep",
        "cpp": "std::this_thread::sleep_for",
        "java": "Thread.sleep",
        "kotlin": "Thread.sleep",
        "swift": "sleep",
        "javascript": "sleep",
        "basic": "PAUSE",
        "pascal": "Sleep",
    },
    ("os", "exit"): {
        "python": "sys.exit",
        "cpp": "std::exit",
        "java": "System.exit",
        "kotlin": "kotlin.system.exitProcess",
        "swift": "exit",
        "javascript": "process.exit",
        "basic": "STOP",
        "pascal": "Halt",
    },
    ("gfx", "cls"): {
        "python": "engine.gfx.cls",
        "basic": "CLS",
        "pascal": "ClrScr",
    },
    ("gfx", "plot"): {
        "python": "engine.gfx.plot",
        "basic": "PLOT",
        "pascal": "PutPixel",
    },
    ("net", "http_get"): {
        "python": "engine.net.http_get",
        "javascript": "fetch",
    },
}

class ApiRegistry:
    """Bidirectional registry mapping native calls <-> canonical (domain, method) calls with profile support.

    Currently acts as a lightweight name-mapping table (e.g. `math.sqrt` -> `np.sqrt` for `python:numpy`).
    TODO (Future Extension): Add optional call transformers `(args, kwargs) -> str | CallNode` per profile
    for APIs that require argument reordering, wrapper templates (e.g. `std::cout << a << std::endl`),
    or swapping collection operations (e.g. Python `list.append(x)` -> NumPy `np.append(arr, x)`).
    """

    def __init__(self, table: Optional[Dict[Tuple[str, str], Dict[str, str]]] = None):
        self.table: Dict[Tuple[str, str], Dict[str, str]] = {
            k: dict(v) for k, v in (table or DEFAULT_API_TABLE).items()
        }
        self._reverse_index: Dict[str, Tuple[str, str]] = {}
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        self._reverse_index.clear()
        for (domain, method), lang_map in self.table.items():
            self._reverse_index[f"{domain}.{method}"] = (domain, method)
            for native_name in lang_map.values():
                self._reverse_index[native_name] = (domain, method)

    def register(self, domain: str, method: str, mapping: Dict[str, str]) -> None:
        """Registers or updates a domain.method mapping across languages/profiles."""
        if (domain, method) in self.table:
            self.table[(domain, method)].update(mapping)
        else:
            self.table[(domain, method)] = dict(mapping)
        self._rebuild_index()

    def lookup_canonical(self, callee_name: str) -> Optional[Tuple[str, str]]:
        """Resolves a native function name (e.g. 'System.out.println') to ('io', 'print')."""
        return self._reverse_index.get(callee_name)

    def resolve_target(
        self,
        domain: str,
        method: str,
        target_lang: str,
        profile: Optional[str] = None,
    ) -> str:
        """Resolves ('math', 'sqrt') using optional profile (e.g. 'python:numpy') or base language."""
        lang_key = target_lang.strip().lower()
        aliases = {
            "py": "python",
            "c++": "cpp",
            "kt": "kotlin",
            "js": "javascript",
            "bas": "basic",
            "pas": "pascal",
        }
        lang_key = aliases.get(lang_key, lang_key)
        entry = self.table.get((domain, method))
        if entry:
            if profile:
                prof_key = f"{lang_key}:{profile.strip().lower()}"
                if prof_key in entry:
                    return entry[prof_key]
            if lang_key in entry:
                return entry[lang_key]
        return f"{domain}.{method}"


def _callee_to_dotted_name(expr: BaseExpression) -> Optional[str]:
    if isinstance(expr, VariableNode):
        return expr.name
    if isinstance(expr, AccessNode):
        base = _callee_to_dotted_name(expr.object)
        return f"{base}.{expr.property}" if base else None
    return None


class AstNormalizer:
    """Transforms language-specific UAST idioms into canonical cross-language UAST."""

    def __init__(self, api_registry: Optional[ApiRegistry] = None, normalize_api: bool = True):
        self.api = api_registry or ApiRegistry()
        self.normalize_api = normalize_api
        self._current_func_name: Optional[str] = None

    def normalize(self, module: ModuleNode) -> ModuleNode:
        new_body = [self._norm_node(n) for n in module.global_body]
        return replace(module, global_body=new_body)

    def _norm_type(self, t: Optional[TypeNode]) -> Optional[TypeNode]:
        if t is None:
            return None
        canon_name = CANONICAL_TYPE_MAP.get(t.name.lower(), t.name)
        new_args = [self._norm_type(a) for a in t.arguments if a is not None]
        is_prim = canon_name in ("Int", "Float", "Bool", "String", "Char", "Void")
        return replace(t, name=canon_name, arguments=new_args, is_primitive=is_prim)

    def _norm_node(self, node: ASTNode) -> ASTNode:
        if isinstance(node, MethodNode):
            prev_fn = self._current_func_name
            self._current_func_name = node.name
            try:
                new_params = [
                    replace(p, type_hint=self._norm_type(p.type_hint)) for p in node.parameters
                ]
                new_ret = self._norm_type(node.return_type)
                new_body = [self._norm_node(s) for s in node.body]
                return replace(node, parameters=new_params, return_type=new_ret, body=new_body)
            finally:
                self._current_func_name = prev_fn

        if isinstance(node, ClassNode):
            new_bases = [self._norm_type(b) for b in node.base_types if b is not None]
            new_body = [self._norm_node(m) for m in node.body]
            return replace(node, base_types=new_bases, body=new_body)

        if isinstance(node, PropertyNode):
            new_type = self._norm_type(node.type_hint)
            new_val = self._norm_expr(node.initial_value) if node.initial_value else None
            return replace(node, type_hint=new_type, initial_value=new_val)

        if isinstance(node, StatementNode):
            return self._norm_stmt(node)

        if isinstance(node, BaseExpression):
            return self._norm_expr(node)

        return node

    def _norm_stmt(self, stmt: StatementNode) -> StatementNode:
        # Convert Pascal `Result := expr` or Pascal/BASIC `FuncName := expr` into canonical `return expr`
        if (
            stmt.type == StatementType.ASSIGN
            and isinstance(stmt.target, VariableNode)
            and self._current_func_name is not None
            and stmt.target.name.lower() in ("result", self._current_func_name.lower())
        ):
            val = self._norm_expr(stmt.value) if stmt.value else None
            return replace(stmt, type=StatementType.RETURN, target=None, value=val)

        if stmt.type == StatementType.VAR_DECL:
            if stmt.inits:
                return replace(
                    stmt,
                    inits=[self._norm_stmt(s) for s in stmt.inits if isinstance(s, StatementNode)],
                )
            new_target = self._norm_node(stmt.target) if stmt.target else None
            if isinstance(new_target, VariableNode):
                new_target = replace(new_target, type_hint=self._norm_type(new_target.type_hint))
            new_val = self._norm_expr(stmt.value) if stmt.value else None
            return replace(stmt, target=new_target, value=new_val)

        new_target = self._norm_node(stmt.target) if stmt.target else None
        new_val = self._norm_expr(stmt.value) if stmt.value else None
        new_cond = self._norm_expr(stmt.condition) if stmt.condition else None
        new_col = self._norm_expr(stmt.collection) if stmt.collection else None
        new_upd = self._norm_expr(stmt.update) if stmt.update else None
        new_body = [self._norm_node(s) for s in stmt.body]
        new_else = [self._norm_node(s) for s in stmt.else_body]

        return replace(
            stmt,
            target=new_target,
            value=new_val,
            condition=new_cond,
            collection=new_col,
            update=new_upd,
            body=new_body,
            else_body=new_else,
        )

    def _norm_expr(self, expr: BaseExpression) -> BaseExpression:
        if isinstance(expr, CallNode):
            new_args = [self._norm_expr(a) for a in expr.arguments]
            new_kwargs = {k: self._norm_expr(v) for k, v in expr.keyword_args.items()}
            dotted = _callee_to_dotted_name(expr.callee)

            # 1. Convert listOf(...) / Arrays.asList(...) -> ListNode
            if dotted in LIST_FACTORY_CALLS:
                return ListNode(
                    elements=new_args,
                    line_number=expr.line_number,
                    col_offset=expr.col_offset,
                    pos=expr.pos,
                    pos_after=expr.pos_after,
                )

            # 2. Convert native API calls -> canonical domain.method (`io.print`, `math.sqrt`, etc.)
            if self.normalize_api and dotted:
                canon = self.api.lookup_canonical(dotted)
                if canon is not None:
                    domain, method = canon
                    canon_callee = AccessNode(
                        object=VariableNode(name=domain),
                        property=method,
                    )
                    return replace(expr, callee=canon_callee, arguments=new_args, keyword_args=new_kwargs)

            return replace(expr, callee=self._norm_expr(expr.callee), arguments=new_args, keyword_args=new_kwargs)

        if isinstance(expr, BinaryOpNode):
            return replace(expr, left=self._norm_expr(expr.left), right=self._norm_expr(expr.right))

        if isinstance(expr, UnaryOpNode):
            return replace(expr, operand=self._norm_expr(expr.operand))

        if isinstance(expr, AccessNode):
            return replace(expr, object=self._norm_expr(expr.object))

        if isinstance(expr, SubscriptNode):
            return replace(expr, object=self._norm_expr(expr.object), index=self._norm_expr(expr.index))

        if isinstance(expr, ListNode):
            return replace(expr, elements=[self._norm_expr(e) for e in expr.elements])

        if isinstance(expr, TupleNode):
            return replace(expr, elements=[self._norm_expr(e) for e in expr.elements])

        if isinstance(expr, DictNode):
            return replace(
                expr,
                keys=[self._norm_expr(k) for k in expr.keys],
                values=[self._norm_expr(v) for v in expr.values],
            )

        return expr
