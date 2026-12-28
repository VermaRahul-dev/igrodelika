from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple

from syntax.ast.api_schema import (
    ApiDefinition,
    ApiImpl,
    CallForm,
    EmitResult,
    EmitSpec,
    MatchResult,
    MatchSpec,
    MethodImpl,
    MethodSpec,
    NodeKind,
    get_api_hook,
)
from syntax.ast.api_builtin import (
    BUILTIN_API_DEFS as BUILTIN_DEFINITIONS,
    BUILTIN_API_IMPLS,
    MATH_DEFINITION,
)

from syntax.ast.nodes import (
    AccessNode,
    BaseExpression,
    BinaryOpNode,
    CallNode,
    LiteralNode,
    VariableNode,
)

logger = logging.getLogger(__name__)

LANG_ALIASES: Dict[str, str] = {
    "py": "python",
    "c++": "cpp",
    "c": "cpp",
    "kt": "kotlin",
    "js": "javascript",
    "bas": "basic",
    "qb": "basic",
    "zx": "basic",
    "pas": "pascal",
    "delphi": "pascal",
}


def normalize_lang_key(lang: Optional[str]) -> str:
    if not lang:
        return ""
    key = lang.strip().lower()
    return LANG_ALIASES.get(key, key)


def callee_to_dotted_name(expr: BaseExpression) -> Optional[str]:
    if isinstance(expr, VariableNode):
        return expr.name
    if isinstance(expr, AccessNode):
        base = callee_to_dotted_name(expr.object)
        return f"{base}{expr.sep}{expr.property}" if base else None
    if isinstance(expr, CallNode) and not expr.arguments and not expr.keyword_args:
        base = callee_to_dotted_name(expr.callee)
        return f"{base}()" if base else None
    return None


def _unwind_shift_chain(node: BinaryOpNode, op: str) -> Tuple[Optional[str], List[BaseExpression]]:
    """Unwinds left-associative `stream << a << b` or `stream >> x` chains into (root_name, items)."""
    items: List[BaseExpression] = []
    curr: BaseExpression = node
    while isinstance(curr, BinaryOpNode) and curr.op == op:
        items.append(curr.right)
        curr = curr.left
    items.reverse()
    return callee_to_dotted_name(curr), items


MatchEntry = Tuple[str, str, Optional[MethodSpec], MatchSpec]


class ApiRegistry:
    """Contract-driven registry mapping native AST calls <-> canonical domain.method calls."""

    def __init__(
        self,
        definitions: Optional[Dict[str, ApiDefinition]] = None,
        impls: Optional[List[ApiImpl]] = None,
        use_builtins: bool = True,
    ):
        self.definitions: Dict[str, ApiDefinition] = dict(BUILTIN_DEFINITIONS) if use_builtins else {}
        if definitions:
            self.definitions.update(definitions)

        self.impls: Dict[Tuple[str, str, str], ApiImpl] = {}
        self._match_index: Dict[Tuple[str, str, CallForm, str], MatchEntry] = {}
        self._fallback_index: Dict[Tuple[CallForm, str], List[Tuple[str, MatchEntry]]] = {}
        self._index_dirty: bool = True

        if use_builtins:
            for imp in BUILTIN_API_IMPLS:
                self.register_impl(imp, validate=True, replace=True)
        if impls:
            for imp in impls:
                self.register_impl(imp, validate=True, replace=True)

    def register_definition(self, definition: ApiDefinition) -> None:
        self.definitions[definition.domain] = definition
        self._index_dirty = True

    def register_impl(
        self,
        impl: ApiImpl,
        validate: bool = True,
        replace: bool = True,
    ) -> None:
        """Registers method implementations for (domain, lang, profile)."""
        lang_norm = normalize_lang_key(impl.lang)
        prof_norm = (impl.profile or "default").strip().lower()
        normalized_impl = ApiImpl(
            domain=impl.domain,
            lang=lang_norm,
            profile=prof_norm,
            methods=dict(impl.methods),
        )
        if validate and impl.domain in self.definitions:
            self.definitions[impl.domain].validate_impl(normalized_impl)

        key = (impl.domain, lang_norm, prof_norm)
        if key in self.impls:
            if replace:
                self.impls[key].methods.update(normalized_impl.methods)
            else:
                for m_name, m_list in normalized_impl.methods.items():
                    self.impls[key].methods.setdefault(m_name, []).extend(m_list)
        else:
            self.impls[key] = normalized_impl
        self._index_dirty = True

    def _ensure_index(self) -> None:
        if not self._index_dirty:
            return
        self._match_index.clear()
        self._fallback_index.clear()

        for (domain, lang, profile), impl in self.impls.items():
            defn = self.definitions.get(domain)
            for method_name, impl_list in impl.methods.items():
                spec_list = defn.methods.get(method_name, []) if defn else []
                for idx, m_impl in enumerate(impl_list):
                    m_spec = spec_list[idx] if idx < len(spec_list) else None
                    entry: MatchEntry = (domain, method_name, m_spec, m_impl.match)

                    for native_name in m_impl.match.native_names:
                        idx_key = (lang, profile, m_impl.match.form, native_name)
                        existing = self._match_index.get(idx_key)
                        if existing and (existing[0], existing[1]) != (domain, method_name):
                            raise ValueError(
                                f"Collision in ApiRegistry for ({lang}:{profile}, {m_impl.match.form.name}, "
                                f"'{native_name}'): '{existing[0]}.{existing[1]}' vs '{domain}.{method_name}'"
                            )
                        self._match_index[idx_key] = entry
                        self._fallback_index.setdefault((m_impl.match.form, native_name), []).append(
                            (profile, entry)
                        )

                    canon_name = f"{domain}.{method_name}"
                    canon_spec = MatchSpec(
                        native_names=(canon_name,),
                        form=CallForm.FREE,
                    )
                    canon_entry: MatchEntry = (domain, method_name, m_spec, canon_spec)
                    self._match_index[(lang, profile, CallForm.FREE, canon_name)] = canon_entry
                    self._fallback_index.setdefault((CallForm.FREE, canon_name), []).append(
                        (profile, canon_entry)
                    )

        self._index_dirty = False

    def _lookup_match_entry(
        self,
        lang: str,
        profile: str,
        form: CallForm,
        native_name: str,
    ) -> Optional[MatchEntry]:
        self._ensure_index()
        if lang:
            hit = self._match_index.get((lang, profile, form, native_name))
            if hit:
                return hit
            if profile != "default":
                hit = self._match_index.get((lang, "default", form, native_name))
                if hit:
                    return hit
            return None

        candidates = self._fallback_index.get((form, native_name))
        if not candidates:
            return None
        for cand_prof, entry in candidates:
            if cand_prof == profile:
                return entry
        for cand_prof, entry in candidates:
            if cand_prof == "default":
                return entry
        return candidates[0][1]

    @staticmethod
    def _extract_assign_target(
        raw_args: List[BaseExpression],
        match_spec: MatchSpec,
    ) -> Tuple[Optional[BaseExpression], List[BaseExpression]]:
        spec_target = match_spec.assign_target
        if not spec_target:
            return None, raw_args

        if spec_target.startswith("arg:"):
            idx = int(spec_target.split(":", 1)[1])
            norm_idx = idx if idx >= 0 else len(raw_args) + idx
            if 0 <= norm_idx < len(raw_args):
                target_expr = raw_args[norm_idx]
                remaining = [a for i, a in enumerate(raw_args) if i != norm_idx]
                return target_expr, remaining
            return None, raw_args

        return VariableNode(name=spec_target), raw_args

    def match_call(
        self,
        expr: BaseExpression,
        lang: Optional[str] = None,
        profile: Optional[str] = None,
    ) -> Optional[MatchResult]:
        """Matches a native CallNode, AccessNode property, or operator chain into a canonical MatchResult."""
        lang_norm = normalize_lang_key(lang)
        prof_norm = (profile or "default").strip().lower()

        # Case A1: Property access form (e.g. `arr.length` in JS, `arr?.count` in Swift)
        if isinstance(expr, AccessNode):
            hit = self._lookup_match_entry(lang_norm, prof_norm, CallForm.PROPERTY, expr.property)
            if not hit:
                return None
            domain, method_name, _, match_spec = hit
            return MatchResult(
                domain=domain,
                method=method_name,
                args=[expr.object],
                kwargs={},
                lift_kind=match_spec.to_kind,
                is_null_safe=getattr(expr, "is_null_safe", False),
            )

        # Case A2: Generic operator chain form (e.g. `std::cout << a << b << std::endl`, `std::cin >> x`)
        if isinstance(expr, BinaryOpNode) and expr.op in ("<<", ">>"):
            root_name, items = _unwind_shift_chain(expr, expr.op)
            if root_name:
                hit = self._lookup_match_entry(lang_norm, prof_norm, CallForm.OPERATOR, root_name)
                if hit:
                    domain, method_name, m_spec, match_spec = hit
                    if match_spec.hook:
                        return get_api_hook(match_spec.hook)(expr, match_spec)
                    if match_spec.strip_sentinels:
                        items = [
                            it for it in items
                            if callee_to_dotted_name(it) not in match_spec.strip_sentinels
                        ]
                    assign_target, value_args = self._extract_assign_target(items, match_spec)
                    ordered_args = self._reorder_to_canonical(value_args, m_spec, match_spec)
                    return MatchResult(
                        domain=domain,
                        method=method_name,
                        args=ordered_args,
                        kwargs={},
                        lift_kind=match_spec.to_kind,
                        assign_target=assign_target,
                    )

        if not isinstance(expr, CallNode):
            return None

        # Case B: Method or zero-arg property call on receiver (`arr.size()` in Java/Kotlin)
        if isinstance(expr.callee, AccessNode):
            method_prop = expr.callee.property
            forms_to_try = [CallForm.METHOD]
            if not expr.arguments and not expr.keyword_args:
                forms_to_try.append(CallForm.PROPERTY)
            for candidate_form in forms_to_try:
                hit = self._lookup_match_entry(lang_norm, prof_norm, candidate_form, method_prop)
                if hit and hit[3].receiver_param is not None:
                    domain, method_name, m_spec, match_spec = hit
                    ordered_args = self._reorder_to_canonical(
                        [expr.callee.object, *expr.arguments], m_spec, match_spec
                    )
                    return MatchResult(
                        domain=domain,
                        method=method_name,
                        args=ordered_args,
                        kwargs=dict(expr.keyword_args),
                        lift_kind=match_spec.to_kind,
                        is_null_safe=getattr(expr.callee, "is_null_safe", False),
                    )

        # Case C: Dotted, free, or statement call (`len(xs)`, `INPUT "Name"; x`, `Readln(x)`)
        dotted = callee_to_dotted_name(expr.callee)
        if not dotted:
            return None

        candidate_forms = [CallForm.FREE, CallForm.METHOD, CallForm.STATEMENT]
        if not expr.arguments and not expr.keyword_args:
            candidate_forms.append(CallForm.PROPERTY)

        for candidate_form in candidate_forms:
            hit = self._lookup_match_entry(lang_norm, prof_norm, candidate_form, dotted)
            if hit:
                domain, method_name, m_spec, match_spec = hit
                assign_target, value_args = self._extract_assign_target(list(expr.arguments), match_spec)
                ordered_args = self._reorder_to_canonical(value_args, m_spec, match_spec)
                return MatchResult(
                    domain=domain,
                    method=method_name,
                    args=ordered_args,
                    kwargs=dict(expr.keyword_args),
                    lift_kind=match_spec.to_kind,
                    assign_target=assign_target,
                )
        return None

    @staticmethod
    def _reorder_to_canonical(
        native_args: List[BaseExpression],
        m_spec: Optional[MethodSpec],
        match_spec: MatchSpec,
    ) -> List[BaseExpression]:
        if not match_spec.arg_order or m_spec is None:
            return native_args
        by_name: Dict[str, BaseExpression] = {}
        used_indices: set[int] = set()
        for native_idx, canon_name in match_spec.arg_order:
            if 0 <= native_idx < len(native_args):
                by_name[canon_name] = native_args[native_idx]
                used_indices.add(native_idx)
        result = [by_name[p.name] for p in m_spec.params if p.name in by_name]
        for i, arg in enumerate(native_args):
            if i not in used_indices:
                result.append(arg)
        if len(result) != len(m_spec.params) and not any(p.variadic for p in m_spec.params):
            logger.debug("Incomplete arg_order mapping for %s: got %d, expected %d", m_spec.name, len(result), len(m_spec.params))
        return result

    @staticmethod
    def _select_overload_index(
        args: List[BaseExpression],
        spec_list: List[MethodSpec],
    ) -> int:
        if len(spec_list) <= 1:
            return 0
        matching_arity = [i for i, s in enumerate(spec_list) if len(s.params) == len(args)]
        if len(matching_arity) == 1:
            return matching_arity[0]
        candidates = matching_arity if matching_arity else list(range(len(spec_list)))

        if args and isinstance(args[0], LiteralNode):
            lit_type = "Float" if args[0].raw_type == "float" else ("Int" if args[0].raw_type == "int" else "")
            if lit_type:
                for idx in candidates:
                    if spec_list[idx].overload_key.lower() == lit_type.lower():
                        return idx
                    if spec_list[idx].params and spec_list[idx].params[0].type_hint:
                        if spec_list[idx].params[0].type_hint.name == lit_type:
                            return idx
        return candidates[0]

    def emit_call(
        self,
        domain: str,
        method: str,
        args: List[BaseExpression],
        kwargs: Dict[str, BaseExpression],
        target_lang: str,
        profile: Optional[str] = None,
        is_null_safe: bool = False,
    ) -> Optional[EmitResult]:
        lang_norm = normalize_lang_key(target_lang)
        prof_norm = (profile or "default").strip().lower()

        impl_list: Optional[List[MethodImpl]] = None
        for cand_prof in ((prof_norm, "default") if prof_norm != "default" else ("default",)):
            cand_impl = self.impls.get((domain, lang_norm, cand_prof))
            if cand_impl and method in cand_impl.methods and cand_impl.methods[method]:
                impl_list = cand_impl.methods[method]
                break

        if not impl_list:
            return None

        defn = self.definitions.get(domain)
        spec_list = defn.methods.get(method, []) if defn else []
        ov_idx = self._select_overload_index(args, spec_list)
        ov_idx = min(ov_idx, len(impl_list) - 1)

        emit_spec = impl_list[ov_idx].emit
        if is_null_safe and not emit_spec.supports_null_safe:
            raise ValueError(
                f"Target language '{lang_norm}' does not support null-safe '?.' for '{domain}.{method}'"
            )

        m_spec = spec_list[ov_idx] if ov_idx < len(spec_list) else None
        param_names = tuple(p.name for p in m_spec.params) if m_spec else ()

        ordered_args = self._reorder_from_canonical(args, m_spec, emit_spec)
        if emit_spec.form == CallForm.METHOD and emit_spec.receiver_param and m_spec:
            param_names_list = [p.name for p in m_spec.params]
            if emit_spec.receiver_param in param_names_list:
                r_idx = param_names_list.index(emit_spec.receiver_param)
                if 0 <= r_idx < len(args):
                    recv_arg = args[r_idx]
                    if emit_spec.arg_order:
                        ordered_names = [cname for _, cname in sorted(emit_spec.arg_order, key=lambda pair: pair[0])]
                        if emit_spec.receiver_param not in ordered_names:
                            ordered_args = [recv_arg, *ordered_args]
                    elif r_idx > 0:
                        rest_args = [a for i, a in enumerate(ordered_args) if i != r_idx]
                        ordered_args = [recv_arg, *rest_args]

        return EmitResult(
            callee=emit_spec.callee,
            args=ordered_args,
            kwargs=dict(kwargs),
            form=emit_spec.form,
            param_names=param_names,
            template=emit_spec.template,
            imports=emit_spec.imports,
            is_statement=(emit_spec.to_kind == NodeKind.STATEMENT),
            emit_as_access=emit_spec.emit_as_access,
            terminator=emit_spec.terminator,
            hook=emit_spec.hook,
            is_null_safe=is_null_safe,
        )

    @staticmethod
    def _reorder_from_canonical(
        canon_args: List[BaseExpression],
        m_spec: Optional[MethodSpec],
        emit_spec: EmitSpec,
    ) -> List[BaseExpression]:
        if not emit_spec.arg_order or m_spec is None:
            return canon_args
        by_name: Dict[str, BaseExpression] = {}
        for idx, p in enumerate(m_spec.params):
            if idx < len(canon_args):
                by_name[p.name] = canon_args[idx]
        sorted_pairs = sorted(emit_spec.arg_order, key=lambda pair: pair[0])
        result = [by_name[cname] for _, cname in sorted_pairs if cname in by_name]
        return result if result else canon_args
