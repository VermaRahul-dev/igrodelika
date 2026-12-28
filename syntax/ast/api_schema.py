from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional, Tuple

from syntax.ast.nodes import BaseExpression, TypeNode


class _MissingType:
    def __repr__(self) -> str:
        return "MISSING"


MISSING = _MissingType()

# =====================================================================
# 1. PURE API HOOK REGISTRY (No global mutable state during codegen)
# =====================================================================

HookFn = Callable[..., Any]
_HOOKS: Dict[str, HookFn] = {}


def register_api_hook(name: str) -> Callable[[HookFn], HookFn]:
    """Decorator to register a pure AST/code transformation hook by name."""
    def decorator(fn: HookFn) -> HookFn:
        _HOOKS[name] = fn
        return fn
    return decorator


def get_api_hook(name: str) -> HookFn:
    if name not in _HOOKS:
        raise KeyError(f"API hook '{name}' is not registered")
    return _HOOKS[name]


def is_hook_registered(name: str) -> bool:
    return name in _HOOKS


# =====================================================================
# 2. CALL FORMS & NODE LEVELS
# =====================================================================

class CallForm(Enum):
    """Syntactic form of a native API call."""
    FREE = auto()       # len(xs), Writeln(x)
    METHOD = auto()     # xs.size(), System.out.println(x)
    PROPERTY = auto()   # xs.length, xs.count (no parentheses)
    OPERATOR = auto()   # std::cout << x << std::endl
    STATEMENT = auto()  # INPUT "Name"; x, PRINT x
    TEMPLATE = auto()   # "{0}.indexOf({1})"


class NodeKind(Enum):
    """AST node level during lifting / lowering."""
    EXPRESSION = auto()  # CallNode / AccessNode / BinaryOpNode
    STATEMENT = auto()   # StatementNode (ASSIGN, EXPR)
    DECL = auto()        # StatementNode (VAR_DECL)


def _parse_enum(enum_cls: Any, raw: Any, field_name: str, context: str = "") -> Any:
    key = str(raw).strip().upper()
    try:
        return enum_cls[key]
    except KeyError as exc:
        valid = ", ".join(e.name for e in enum_cls)
        ctx_msg = f" in {context}" if context else ""
        raise ValueError(f"Invalid {field_name} '{raw}'{ctx_msg}. Expected one of: {valid}") from exc


# =====================================================================
# 3. DOMAIN CONTRACT (Language-Independent)
# =====================================================================

@dataclass(frozen=True)
class ParamSpec:
    """Parameter specification. Note: `type` in YAML is parsed as a flat TypeNode name."""
    name: str
    type_hint: Optional[TypeNode] = None
    default: Any = MISSING
    variadic: bool = False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ParamSpec:
        raw_type = data.get("type") or data.get("type_hint")
        type_node = TypeNode(name=str(raw_type)) if raw_type else None
        default_val = data["default"] if "default" in data else MISSING
        return cls(
            name=str(data["name"]),
            type_hint=type_node,
            default=default_val,
            variadic=bool(data.get("variadic", False)),
        )


@dataclass(frozen=True)
class MethodSpec:
    name: str
    params: Tuple[ParamSpec, ...] = ()
    return_type: Optional[TypeNode] = None
    overload_key: str = ""

    @property
    def param_names(self) -> set[str]:
        return {p.name for p in self.params}

    @classmethod
    def from_dict(cls, name: str, data: Dict[str, Any]) -> MethodSpec:
        raw_params = data.get("params") or []
        params = tuple(ParamSpec.from_dict(p) for p in raw_params)
        raw_ret = data.get("returns") or data.get("return_type")
        ret_node = TypeNode(name=str(raw_ret)) if raw_ret else None
        return cls(
            name=name,
            params=params,
            return_type=ret_node,
            overload_key=str(data.get("overload_key", "")),
        )


@dataclass
class ApiDefinition:
    """Canonical domain contract (independent of target programming languages)."""
    domain: str
    methods: Dict[str, List[MethodSpec]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, domain: str, data: Dict[str, Any]) -> ApiDefinition:
        methods: Dict[str, List[MethodSpec]] = {}
        raw_methods = data.get("methods", data)
        for m_name, m_body in raw_methods.items():
            if isinstance(m_body, list):
                methods[m_name] = [MethodSpec.from_dict(m_name, item) for item in m_body]
            elif isinstance(m_body, dict):
                methods[m_name] = [MethodSpec.from_dict(m_name, m_body)]
        return cls(domain=domain, methods=methods)

    def validate_impl(self, impl: ApiImpl) -> None:
        if impl.domain != self.domain:
            raise ValueError(f"Domain mismatch: definition '{self.domain}' != impl '{impl.domain}'")
        for method_name, impl_list in impl.methods.items():
            if method_name not in self.methods:
                raise ValueError(f"Unknown method '{self.domain}.{method_name}' in impl '{impl.lang}'")
            spec_list = self.methods[method_name]
            if len(impl_list) != len(spec_list):
                raise ValueError(
                    f"Overload count mismatch for '{self.domain}.{method_name}': "
                    f"expected {len(spec_list)}, got {len(impl_list)}"
                )
            for spec, m_impl in zip(spec_list, impl_list):
                valid_names = spec.param_names
                # Note: MatchSpec.assign_target refers to a native variable/arg (e.g. `arg:0` in INPUT x),
                # NOT a canonical parameter name, so only receiver_param and EmitSpec.assign_target are checked here.
                for ref in (
                    m_impl.match.receiver_param,
                    m_impl.emit.receiver_param,
                    m_impl.emit.assign_target,
                ):
                    if ref and ref not in valid_names:
                        raise ValueError(f"Unknown param '{ref}' in '{self.domain}.{method_name}'")
                for _, cname in (*m_impl.match.arg_order, *m_impl.emit.arg_order):
                    if cname not in valid_names:
                        raise ValueError(f"Unknown arg_order param '{cname}' in '{self.domain}.{method_name}'")
                for h_name in (m_impl.match.hook, m_impl.emit.hook):
                    if h_name and not is_hook_registered(h_name):
                        raise ValueError(f"Unregistered API hook '{h_name}'")

# =====================================================================
# 4. LANGUAGE IMPLEMENTATION SPECS & RESULTS
# =====================================================================

def _parse_arg_order(raw: Any) -> Tuple[Tuple[int, str], ...]:
    if not raw:
        return ()
    result: List[Tuple[int, str]] = []
    for idx, entry in enumerate(raw):
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            result.append((int(entry[0]), str(entry[1])))
        else:
            result.append((idx, str(entry)))
    return tuple(result)


@dataclass(frozen=True)
class MatchSpec:
    """Rule for matching a native AST node into canonical UAST."""
    native_names: Tuple[str, ...] = ()
    form: CallForm = CallForm.FREE
    receiver_param: Optional[str] = None
    arg_order: Tuple[Tuple[int, str], ...] = ()
    from_kind: NodeKind = NodeKind.EXPRESSION
    to_kind: NodeKind = NodeKind.EXPRESSION
    assign_target: Optional[str] = None
    strip_sentinels: Tuple[str, ...] = ()
    hook: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any], context: str = "") -> MatchSpec:
        raw_names = data.get("native_names") or data.get("names") or ()
        if isinstance(raw_names, str):
            raw_names = (raw_names,)
        raw_sentinels = data.get("strip_sentinels") or ()
        if isinstance(raw_sentinels, str):
            raw_sentinels = (raw_sentinels,)
        form = _parse_enum(CallForm, data.get("form", "FREE"), "form", context)
        from_k = _parse_enum(NodeKind, data.get("from_kind", "EXPRESSION"), "from_kind", context)
        to_k = _parse_enum(NodeKind, data.get("to_kind", "EXPRESSION"), "to_kind", context)
        return cls(
            native_names=tuple(str(n) for n in raw_names),
            form=form,
            receiver_param=data.get("receiver_param"),
            arg_order=_parse_arg_order(data.get("arg_order") or data.get("args")),
            from_kind=from_k,
            to_kind=to_k,
            assign_target=data.get("assign_target"),
            strip_sentinels=tuple(str(s) for s in raw_sentinels),
            hook=data.get("hook"),
        )



@dataclass(frozen=True)
class EmitSpec:
    """Rule for emitting target language code from canonical UAST."""
    callee: str = ""
    form: CallForm = CallForm.FREE
    receiver_param: Optional[str] = None
    arg_order: Tuple[Tuple[int, str], ...] = ()
    template: Optional[str] = None
    imports: Tuple[str, ...] = ()
    from_kind: NodeKind = NodeKind.EXPRESSION
    to_kind: NodeKind = NodeKind.EXPRESSION
    assign_target: Optional[str] = None
    emit_as_access: bool = False
    terminator: str = ""
    hook: Optional[str] = None
    supports_null_safe: bool = True

    @classmethod
    def from_dict(cls, data: Dict[str, Any], context: str = "") -> EmitSpec:
        form = _parse_enum(CallForm, data.get("form", "FREE"), "form", context)
        from_k = _parse_enum(NodeKind, data.get("from_kind", "EXPRESSION"), "from_kind", context)
        to_k = _parse_enum(NodeKind, data.get("to_kind", "EXPRESSION"), "to_kind", context)
        raw_imports = data.get("imports") or ()
        if isinstance(raw_imports, str):
            raw_imports = (raw_imports,)
        return cls(
            callee=str(data.get("callee") or data.get("call") or ""),
            form=form,
            receiver_param=data.get("receiver_param"),
            arg_order=_parse_arg_order(data.get("arg_order") or data.get("args")),
            template=data.get("template"),
            imports=tuple(str(i) for i in raw_imports),
            from_kind=from_k,
            to_kind=to_k,
            assign_target=data.get("assign_target"),
            emit_as_access=bool(data.get("emit_as_access", False)),
            terminator=str(data.get("terminator", "")),
            hook=data.get("hook"),
            supports_null_safe=bool(data.get("supports_null_safe", True)),
        )



@dataclass(frozen=True)
class MethodImpl:
    match: MatchSpec
    emit: EmitSpec

    @classmethod
    def from_dict(cls, data: Dict[str, Any], context: str = "") -> MethodImpl:
        match_data = data.get("match") or data.get("from") or {}
        emit_data = data.get("emit") or data.get("to") or {}
        return cls(
            match=MatchSpec.from_dict(match_data, context=context),
            emit=EmitSpec.from_dict(emit_data, context=context),
        )


@dataclass
class ApiImpl:
    """Language/profile implementation binding for a canonical domain."""
    domain: str
    lang: str
    profile: str = "default"
    methods: Dict[str, List[MethodImpl]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ApiImpl:
        domain = str(data["domain"])
        lang = str(data["lang"]).strip().lower()
        profile = str(data.get("profile", "default")).strip().lower()
        methods: Dict[str, List[MethodImpl]] = {}
        raw_methods = data.get("methods") or data.get("bindings") or {}
        for m_name, m_body in raw_methods.items():
            ctx = f"{domain}.{m_name} ({lang}:{profile})"
            if isinstance(m_body, list):
                methods[m_name] = [MethodImpl.from_dict(item, context=ctx) for item in m_body]
            elif isinstance(m_body, dict):
                methods[m_name] = [MethodImpl.from_dict(m_body, context=ctx)]
        return cls(domain=domain, lang=lang, profile=profile, methods=methods)


@dataclass
class MatchResult:
    domain: str
    method: str
    args: List[BaseExpression]
    kwargs: Dict[str, BaseExpression]
    lift_kind: NodeKind = NodeKind.EXPRESSION
    assign_target: Optional[BaseExpression] = None
    is_null_safe: bool = False


@dataclass(frozen=True)
class EmitResult:
    callee: str
    args: List[BaseExpression]
    kwargs: Dict[str, BaseExpression]
    form: CallForm
    param_names: Tuple[str, ...] = ()
    template: Optional[str] = None
    imports: Tuple[str, ...] = ()
    is_statement: bool = False
    emit_as_access: bool = False
    terminator: str = ""
    hook: Optional[str] = None
    is_null_safe: bool = False

    def render(
        self,
        render_expr: Callable[[BaseExpression], str],
        target: Optional[BaseExpression] = None,
        ctx: Any = None,
    ) -> str:
        if self.hook:
            hook_fn = get_api_hook(self.hook)
            return hook_fn(self, render_expr, target, ctx)
        rendered_args = [render_expr(a) for a in self.args]
        target_str = render_expr(target) if target is not None else ""
        if self.template:
            named_kwargs: Dict[str, str] = {
                "args": ", ".join(rendered_args),
                "target": target_str,
            }
            for idx, pname in enumerate(self.param_names):
                if idx < len(rendered_args):
                    named_kwargs[pname] = rendered_args[idx]
            safe_pos = rendered_args + [""] * max(0, 10 - len(rendered_args))
            return self.template.format(*safe_pos, **named_kwargs).strip()
        dot = "?." if self.is_null_safe else "."
        if self.emit_as_access and rendered_args:
            return f"{rendered_args[0]}{dot}{self.callee}"
        if self.form == CallForm.METHOD and rendered_args:
            recv, rest = rendered_args[0], rendered_args[1:]
            return f"{recv}{dot}{self.callee}({', '.join(rest)})"
        return f"{self.callee}({', '.join(rendered_args)})"



# =====================================================================
# 5. BUILT-IN CANONICAL DOMAIN DEFINITIONS (`io`, `str`, `lst`)
# =====================================================================

BUILTIN_DOMAIN_DEFINITIONS: Dict[str, ApiDefinition] = {
    "io": ApiDefinition(
        domain="io",
        methods={
            "print": [
                MethodSpec(
                    name="print",
                    params=(ParamSpec("value", TypeNode(name="Any"), variadic=True),),
                    return_type=TypeNode(name="Void"),
                )
            ],
            "input": [
                MethodSpec(
                    name="input",
                    params=(ParamSpec("prompt", TypeNode(name="String"), default=""),),
                    return_type=TypeNode(name="String"),
                )
            ],
        },
    ),
    "lst": ApiDefinition(
        domain="lst",
        methods={
            "length": [
                MethodSpec(
                    name="length",
                    params=(ParamSpec("xs", TypeNode(name="List")),),
                    return_type=TypeNode(name="Int"),
                )
            ],
            "append": [
                MethodSpec(
                    name="append",
                    params=(
                        ParamSpec("xs", TypeNode(name="List")),
                        ParamSpec("item", TypeNode(name="Any")),
                    ),
                    return_type=TypeNode(name="Void"),
                )
            ],
        },
    ),
    "str": ApiDefinition(
        domain="str",
        methods={
            "length": [
                MethodSpec(
                    name="length",
                    params=(ParamSpec("s", TypeNode(name="String")),),
                    return_type=TypeNode(name="Int"),
                )
            ],
            "find": [
                MethodSpec(
                    name="find",
                    params=(
                        ParamSpec("s", TypeNode(name="String")),
                        ParamSpec("sub", TypeNode(name="String")),
                    ),
                    return_type=TypeNode(name="Int"),
                )
            ],
            "upper": [
                MethodSpec(
                    name="upper",
                    params=(ParamSpec("s", TypeNode(name="String")),),
                    return_type=TypeNode(name="String"),
                )
            ],
            "lower": [
                MethodSpec(
                    name="lower",
                    params=(ParamSpec("s", TypeNode(name="String")),),
                    return_type=TypeNode(name="String"),
                )
            ],
        },
    ),
}
