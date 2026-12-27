from typing import Any, Protocol, Union
from ..ast.value_section_nodes import SectionDict
from .value_parser import ValueParser


class ValueParserProtocol(Protocol):
    @classmethod
    def parse(cls, val_str: str, strip_quotes: bool = True) -> Any: ...


ContainerType = Union[dict[str, Any], list[Any]]


class IndentedParser:
    """Stateless parser for indentation-based YAML-like text structures."""

    @classmethod
    def parse(
        cls,
        text_content: str,
        strip_quotes: bool = True,
        file_label: str = "String Stream",
        value_parser: ValueParserProtocol = ValueParser,
    ) -> dict[str, Any]:
        root: dict[str, Any] = {}
        if not text_content or not text_content.strip():
            return root

        stack: list[tuple[int, ContainerType]] = [(-1, root)]
        pending_section: tuple[int, dict[str, Any], str] | None = None

        lines_list = text_content.splitlines()
        current_idx = 0

        while current_idx < len(lines_list):
            line_num = current_idx + 1
            line = lines_list[current_idx].expandtabs(4)
            stripped_line = line.strip()

            if not stripped_line or stripped_line.startswith('#'):
                current_idx += 1
                continue

            indent = len(line) - len(line.lstrip(' '))
            is_list_item = stripped_line == '-' or stripped_line.startswith('- ')

            # Resolve pending empty section (`key:`) once we see the next non-empty line
            if pending_section is not None:
                p_indent, p_parent, p_key = pending_section
                pending_section = None
                if is_list_item and indent >= p_indent:
                    new_list: list[Any] = []
                    if isinstance(p_parent[p_key], list):
                        if (
                            p_parent[p_key]
                            and isinstance(p_parent[p_key][-1], SectionDict)
                            and not p_parent[p_key][-1]
                        ):
                            p_parent[p_key][-1] = new_list
                        else:
                            new_list = p_parent[p_key]
                    else:
                        p_parent[p_key] = new_list

                    if stack and stack[-1][0] == p_indent and isinstance(stack[-1][1], SectionDict):
                        stack.pop()
                    stack.append((indent - 1, new_list))

            while stack and stack[-1][0] >= indent:
                stack.pop()

            # If the next line is NOT a list item (`-`) and sits at the same indent as the list items,
            # pop the sequence container so we return to the enclosing dict!
            if not is_list_item and stack and isinstance(stack[-1][1], list) and stack[-1][0] == indent - 1:
                stack.pop()

            if not stack:
                raise SyntaxError(f"Indentation error on line {line_num} in {file_label}")

            parent = stack[-1][1]

            if is_list_item:
                if not isinstance(parent, list):
                    raise SyntaxError(
                        f"Unexpected list item '-' without parent sequence on line {line_num} in {file_label}"
                    )

                item_rest = stripped_line[1:].strip()
                if cls._is_empty_or_comment(item_rest):
                    item_dict = SectionDict()
                    parent.append(item_dict)
                    stack.append((indent, item_dict))
                
                elif cls._has_top_level_colon(item_rest):
                    k, raw_v = cls._split_key_val(item_rest)
                    item_dict = SectionDict()
                    parent.append(item_dict)
                    # Кладем с отступом indent + 1, чтобы соседние ключи (на отступе indent + 2) попали внутрь item_dict
                    item_content_indent = indent + 1
                    stack.append((item_content_indent, item_dict))
                    res = cls._assign_key_val(
                        item_dict, k, raw_v, item_content_indent,
                        lines_list, current_idx, file_label, line_num,
                        strip_quotes, value_parser, stack
                    )
                    if res is not None:
                        if len(res) == 4:
                            current_idx = res[0]
                        else:
                            pending_section = res
                else:
                    raw_multiline, current_idx = cls._collect_multiline(
                        item_rest, lines_list, current_idx, file_label, line_num
                    )
                    val = value_parser.parse(raw_multiline, strip_quotes=strip_quotes)
                    parent.append(val)

                current_idx += 1
                continue

            # Standard `key: value` mapping entry
            if not cls._has_top_level_colon(stripped_line):
                raise SyntaxError(f"Missing ':' separator on line {line_num} in {file_label}")

            if not isinstance(parent, dict):
                raise SyntaxError(f"Expected list item '-' on line {line_num} in {file_label}")

            key, raw_val = cls._split_key_val(stripped_line)
            is_section = cls._is_empty_or_comment(raw_val)

            if is_section:
                new_node = SectionDict()
                if key in parent:
                    if not isinstance(parent[key], list):
                        parent[key] = [parent[key]]
                    parent[key].append(new_node)
                else:
                    parent[key] = new_node
                stack.append((indent, new_node))
                pending_section = (indent, parent, key)
            else:
                raw_multiline, current_idx = cls._collect_multiline(
                    raw_val, lines_list, current_idx, file_label, line_num
                )
                val = value_parser.parse(raw_multiline, strip_quotes=strip_quotes)
                parent[key] = val

            current_idx += 1

        return root


    @classmethod
    def _assign_key_val(
        cls,
        target_dict: dict[str, Any],
        key: str,
        raw_val: str,
        indent: int,
        lines_list: list[str],
        current_idx: int,
        file_label: str,
        line_num: int,
        strip_quotes: bool,
        value_parser: ValueParserProtocol,
        stack: list[tuple[int, ContainerType]],
    ):
        is_section = cls._is_empty_or_comment(raw_val)
        if is_section:
            new_node = SectionDict()
            target_dict[key] = new_node
            stack.append((indent, new_node))
            return (indent, target_dict, key)
        raw_multiline, new_idx = cls._collect_multiline(
            raw_val, lines_list, current_idx, file_label, line_num
        )
        target_dict[key] = value_parser.parse(raw_multiline, strip_quotes=strip_quotes)
        return (new_idx, None, None, None) if new_idx != current_idx else None

    @staticmethod
    def _is_empty_or_comment(raw_val: str) -> bool:
        """Returns True if `raw_val` is empty or starts with a `#` comment (NOT a #HEX color!)."""
        if not raw_val:
            return True
        if not raw_val.startswith('#'):
            return False
        return not ValueParser.is_hex_color_literal(raw_val)

    @staticmethod
    def _has_top_level_colon(s: str) -> bool:
        in_s = in_d = False
        for ch in s:
            if ch == "'" and not in_d:
                in_s = not in_s
            elif ch == '"' and not in_s:
                in_d = not in_d
            elif ch == ':' and not in_s and not in_d:
                return True
        return False

    @staticmethod
    def _split_key_val(s: str) -> tuple[str, str]:
        in_s = in_d = False
        for i, ch in enumerate(s):
            if ch == "'" and not in_d:
                in_s = not in_s
            elif ch == '"' and not in_s:
                in_d = not in_d
            elif ch == ':' and not in_s and not in_d:
                return s[:i].strip(), s[i + 1:].strip()
        raise SyntaxError(f"Missing ':' in {s!r}")

    @classmethod
    def _collect_multiline(
        cls, first_line_val: str, lines_list: list[str], current_idx: int,
        file_label: str, start_line_num: int
    ) -> tuple[str, int]:
        s = first_line_val

        # 1. '{{ ... }}' / "{{ ... }}"
        if s.startswith("'{{") or s.startswith('"{{'):
            open_tok = s[:3]
            close_tok = "}}'" if s.startswith("'") else '}}"'
            if close_tok in s[len(open_tok):]:
                return s, current_idx
            return cls._read_until_token(s, close_tok, open_tok, lines_list, current_idx, file_label, start_line_num)

        # 2. {{ ... }}
        if s.startswith("{{"):
            return cls._read_balanced(s, '{', '}', "{{", lines_list, current_idx, file_label, start_line_num)

        # 3. ''' ... ''' / """ ... """
        if s.startswith("'''") or s.startswith('"""'):
            marker = s[:3]
            if s.count(marker) >= 2:
                return s, current_idx
            return cls._read_until_token(s, marker, marker, lines_list, current_idx, file_label, start_line_num)

        # 4. [ ... ]
        if s.startswith("["):
            return cls._read_balanced(s, '[', ']', "[", lines_list, current_idx, file_label, start_line_num)

        return s, current_idx

    @staticmethod
    def _read_until_token(first_val: str, close_tok: str, label_tok: str,
                          lines_list: list[str], current_idx: int,
                          file_label: str, start_line_num: int) -> tuple[str, int]:
        buf = [first_val]
        idx = current_idx
        while idx + 1 < len(lines_list):
            idx += 1
            line = lines_list[idx].rstrip('\n')
            buf.append(line)
            if close_tok in line:
                return "\n".join(buf), idx
        raise SyntaxError(f"Unclosed {label_tok} block starting line {start_line_num} in {file_label}")

    @classmethod
    def _read_balanced(cls, first_val: str, open_ch: str, close_ch: str, label_tok: str,
                       lines_list: list[str], current_idx: int,
                       file_label: str, start_line_num: int) -> tuple[str, int]:
        buf = first_val
        depth = cls._count_delim_depth(buf, open_ch, close_ch)
        idx = current_idx
        while depth > 0:
            if idx + 1 >= len(lines_list):
                raise SyntaxError(f"Unclosed {label_tok} block starting line {start_line_num} in {file_label}")
            idx += 1
            line = lines_list[idx].rstrip('\n')
            buf += "\n" + line
            depth += cls._count_delim_depth(line, open_ch, close_ch)
        if depth != 0:
            raise SyntaxError(f"Unbalanced brackets in {label_tok} block starting line {start_line_num} in {file_label}")
        return buf, idx

    @staticmethod
    def _count_delim_depth(text: str, open_ch: str, close_ch: str) -> int:
        depth = 0
        in_s = in_d = False
        for ch in text:
            if ch == "'" and not in_d:
                in_s = not in_s
            elif ch == '"' and not in_s:
                in_d = not in_d
            elif not in_s and not in_d:
                if ch == open_ch:
                    depth += 1
                elif ch == close_ch:
                    depth -= 1
        return depth

