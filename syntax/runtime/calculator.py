from __future__ import annotations

import math
from typing import Any, Callable, Dict, Optional

from syntax.ast.nodes import (
    AccessNode,
    ASTNode,
    BaseExpression,
    BinaryOpNode,
    CallNode,
    DictNode,
    SubscriptNode,
    ListNode,
    LiteralNode,
    ModuleNode,
    StatementNode,
    StatementType,
    TupleNode,
    UnaryOpNode,
    VariableNode,
)

class CalcError(Exception):
    """Runtime error during expression evaluation."""

DEFAULT_CONSTANTS: Dict[str, Any] = {
    "pi": math.pi,
    "PI": math.pi,
    "e": math.e,
    "E": math.e,
    "tau": math.tau,
    "inf": math.inf,
}

DEFAULT_FUNCTIONS: Dict[str, Callable[..., Any]] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "sqrt": math.sqrt,
    "sqr": math.sqrt,
    "cbrt": lambda x: math.copysign(abs(x) ** (1.0 / 3.0), x),
    "root": lambda x, n: math.copysign(abs(x) ** (1.0 / n), x) if x < 0 and n % 2 == 1 else x ** (1.0 / n),
    "pow": pow,
    "exp": math.exp,
    "log": math.log,
    "ln": math.log,
    "log10": math.log10,
    "log2": math.log2,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "min": min,
    "max": max,
    "fact": lambda n: math.factorial(int(n)),
    "factorial": lambda n: math.factorial(int(n)),
    "deg": math.degrees,
    "rad": math.radians,
}

class Calculator:
    """Evaluates UAST expressions and simple statements with math functions and variables."""

    def __init__(
        self,
        variables: Optional[Dict[str, Any]] = None,
        functions: Optional[Dict[str, Callable[..., Any]]] = None,
        power_caret: bool = True,
    ):
        self.env: Dict[str, Any] = dict(DEFAULT_CONSTANTS)
        if variables:
            self.env.update(variables)

        self.functions: Dict[str, Callable[..., Any]] = dict(DEFAULT_FUNCTIONS)
        if functions:
            self.functions.update(functions)

        # In math calculator mode '^' acts as power (like '**') instead of bitwise XOR
        self.power_caret = power_caret

    def evaluate(self, node: ASTNode) -> Any:
        if isinstance(node, ModuleNode):
            result = None
            for stmt in node.global_body:
                result = self.evaluate(stmt)
            return result

        if isinstance(node, StatementNode):
            if node.type == StatementType.EXPR and node.value is not None:
                return self.evaluate(node.value)
            if node.type in (StatementType.ASSIGN, StatementType.VAR_DECL) and isinstance(node.target, VariableNode):
                val = self.evaluate(node.value) if node.value is not None else None
                self.env[node.target.name] = val
                return val
            if node.type == StatementType.RETURN:
                return self.evaluate(node.value) if node.value is not None else None
            raise CalcError(f"Unsupported statement in calculator: {node.type.name}")

        if isinstance(node, LiteralNode):
            return node.value

        if isinstance(node, VariableNode):
            if node.name in self.env:
                return self.env[node.name]
            raise CalcError(f"Unknown variable or constant: '{node.name}'")

        if isinstance(node, UnaryOpNode):
            val = self.evaluate(node.operand)
            if node.op == "-":
                return -val
            if node.op == "+":
                return +val
            if node.op in ("!", "not"):
                return not val
            if node.op == "~":
                return ~int(val)
            raise CalcError(f"Unsupported unary operator: '{node.op}'")

        if isinstance(node, BinaryOpNode):
            return self._eval_binary(node)

        if isinstance(node, CallNode):
            return self._eval_call(node)

        if isinstance(node, ListNode):
            return [self.evaluate(el) for el in node.elements]

        if isinstance(node, TupleNode):
            return tuple(self.evaluate(el) for el in node.elements)

        if isinstance(node, DictNode):
            return {self.evaluate(k): self.evaluate(v) for k, v in zip(node.keys, node.values)}

        if isinstance(node, SubscriptNode):
            obj = self.evaluate(node.object)
            idx = self.evaluate(node.index)
            return obj[idx]

        if isinstance(node, AccessNode):
            obj = self.evaluate(node.object)
            return getattr(obj, node.property)

        raise CalcError(f"Unsupported AST node: {type(node).__name__}")

    def _eval_binary(self, node: BinaryOpNode) -> Any:
        op = node.op.lower() if node.op.isalpha() else node.op

        # Short-circuit boolean operators
        if op in ("and", "&&"):
            return bool(self.evaluate(node.left)) and bool(self.evaluate(node.right))
        if op in ("or", "||"):
            return bool(self.evaluate(node.left)) or bool(self.evaluate(node.right))

        left = self.evaluate(node.left)
        right = self.evaluate(node.right)

        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "/":
            return left / right
        if op in ("//", "div"):
            return left // right
        if op in ("%", "mod"):
            return left % right
        if op == "**" or (op == "^" and self.power_caret):
            return left ** right
        if op == "^":
            return left ^ right
        if op in ("==", "="):
            return left == right
        if op in ("!=", "<>"):
            return left != right
        if op == "<":
            return left < right
        if op == "<=":
            return left <= right
        if op == ">":
            return left > right
        if op == ">=":
            return left >= right

        raise CalcError(f"Unsupported binary operator: '{node.op}'")

    def _eval_call(self, node: CallNode) -> Any:
        if isinstance(node.callee, VariableNode):
            fn_name = node.callee.name
            if fn_name in self.functions:
                args = [self.evaluate(a) for a in node.arguments]
                kwargs = {k: self.evaluate(v) for k, v in node.keyword_args.items()}
                return self.functions[fn_name](*args, **kwargs)
            raise CalcError(f"Unknown function: '{fn_name}'")

        fn = self.evaluate(node.callee)
        args = [self.evaluate(a) for a in node.arguments]
        kwargs = {k: self.evaluate(v) for k, v in node.keyword_args.items()}
        return fn(*args, **kwargs)
