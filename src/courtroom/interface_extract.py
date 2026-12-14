"""Pure-stdlib public interface extraction for Python and TypeScript/JavaScript."""

from __future__ import annotations

import ast
import copy
import re
from pathlib import Path

from courtroom.paths import normalize_rel_path

_TS_TYPE_DECL_RE = re.compile(
    r"[ \t]*export\s+(?:declare\s+)?(interface|type|enum)\s+[A-Za-z0-9_$]+\b"
)
_TS_FN_DECL_RE = re.compile(
    r"[ \t]*export\s+(?:default\s+)?(?:async\s+)?function\*?(?:\s+[A-Za-z0-9_$]+)?"
)
_TS_VAL_DECL_RE = re.compile(
    r"[ \t]*export\s+(?:declare\s+)?(?:const|let|var)\s+[A-Za-z0-9_$]+"
)
_TS_CLASS_RE = re.compile(
    r"[ \t]*export\s+(?:default\s+)?(?:abstract\s+)?class(?:\s+[A-Za-z0-9_$]+)?"
)
_TS_REEXPORT_RE = re.compile(
    r"[ \t]*export\s+(?:type\s+)?(?:\*(?:\s+as\s+[A-Za-z0-9_$]+)?|\{[^}]*\})\s*from\s+['\"][^'\"]+['\"][ \t]*;?"
)
_TYPE_OBJ_PREFIX_TOKENS = frozenset(
    {":", "|", "&", "=>", "?", "readonly", "is", "asserts", "extends", "keyof", "typeof", "infer", "in"}
)
_PRIMITIVE_TS_LITERAL_RE = re.compile(
    r"^(?:"
    r"-?(?:\d+(?:\.\d+)?(?:e[+-]?\d+)?)"
    r"|true|false|null|undefined"
    r"|\"(?:[^\"\\\n]|\\.)*\""
    r"|'(?:[^'\\\n]|\\.)*'"
    r"|`[^`${}\\]*`"
    r")(?:\s+as\s+const)?$"
)


def _is_test_path(path: str | Path) -> bool:
    norm = normalize_rel_path(path).lower()
    name = norm.rsplit("/", 1)[-1]
    return (
        norm.startswith(("tests/", "test/", "__tests__/"))
        or "/tests/" in norm
        or "/test/" in norm
        or "/__tests__/" in norm
        or name.startswith("test_")
        or name.endswith(("_test.py", "_test.ts", "_test.tsx", "_test.js", "_test.go", ".test.mjs", ".spec.mjs"))
        or ".test." in name
        or ".spec." in name
    )


def _stub_python_function(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.FunctionDef | ast.AsyncFunctionDef:
    cloned = copy.deepcopy(fn)
    new_body: list[ast.stmt] = []
    if (
        cloned.body
        and isinstance(cloned.body[0], ast.Expr)
        and isinstance(cloned.body[0].value, ast.Constant)
        and isinstance(cloned.body[0].value.value, str)
    ):
        new_body.append(cloned.body[0])
    new_body.append(ast.Expr(value=ast.Constant(value=...)))
    cloned.body = new_body
    return cloned


def _extract_python_interface(source: str) -> str:
    tree = ast.parse(source)
    out_nodes: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.AnnAssign)):
            out_nodes.append(node)
        elif isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and not t.id.startswith("_") for t in node.targets):
                out_nodes.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                out_nodes.append(_stub_python_function(node))
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            cls_copy = copy.deepcopy(node)
            cls_body: list[ast.stmt] = []
            for member in cls_copy.body:
                if (
                    isinstance(member, ast.Expr)
                    and isinstance(member.value, ast.Constant)
                    and isinstance(member.value.value, str)
                    and not cls_body
                ):
                    cls_body.append(member)
                elif isinstance(member, ast.AnnAssign):
                    cls_body.append(member)
                elif isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not member.name.startswith("_") or member.name in ("__init__", "__post_init__"):
                        cls_body.append(_stub_python_function(member))
            if not cls_body:
                cls_body.append(ast.Expr(value=ast.Constant(value=...)))
            cls_copy.body = cls_body
            out_nodes.append(cls_copy)
    stub_mod = ast.Module(body=out_nodes, type_ignores=[])
    ast.fix_missing_locations(stub_mod)
    return ast.unparse(stub_mod) + "\n"


def _skip_ts_comment(src: str, i: int) -> int:
    """Advance past a JS/TS // or /* */ comment starting at ``i``; else return ``i``."""
    n = len(src)
    if src.startswith("//", i):
        nl = src.find("\n", i + 2)
        return n if nl == -1 else nl
    if src.startswith("/*", i):
        end = src.find("*/", i + 2)
        return n if end == -1 else end + 2
    return i


def _skip_ts_string(src: str, i: int) -> int:
    """Advance past a JS/TS string or template literal starting at ``i``; else return ``i``."""
    n = len(src)
    ch = src[i]
    if ch in ('"', "'"):
        j = i + 1
        while j < n:
            if src[j] == "\\":
                j += 2
                continue
            if src[j] == ch:
                return j + 1
            j += 1
        return n
    if ch == "`":
        j = i + 1
        while j < n:
            if src[j] == "\\":
                j += 2
                continue
            if src.startswith("${", j):
                end_interp = _find_ts_matching(src, j + 1, "{", "}")
                j = (end_interp + 1) if end_interp != -1 else n
                continue
            if src[j] == "`":
                return j + 1
            j += 1
        return n
    return i


_REGEX_PRECEDING_WORDS = frozenset(
    {
        "return",
        "throw",
        "case",
        "delete",
        "void",
        "typeof",
        "in",
        "instanceof",
        "new",
        "else",
        "do",
        "await",
        "yield",
        "of",
        "export",
        "default",
    }
)


def _can_start_ts_regex(src: str, slash_pos: int) -> bool:
    """Return True if a '/' at slash_pos can lexically begin a JS/TS regex literal."""
    j = slash_pos - 1
    while j >= 0 and src[j] in (" ", "\t", "\r", "\n"):
        j -= 1
    if j < 0:
        return True
    ch = src[j]
    if ch in ("=", "(", "[", "{", ",", ";", ":", "?", "!", "~", "&", "|", "^", "+", "-", "*", "%", "<", ">"):
        if ch in ("+", "-") and j > 0 and src[j - 1] == ch:
            return False
        return True
    if ch.isalnum() or ch in ("_", "$"):
        k = j
        while k >= 0 and (src[k].isalnum() or src[k] in ("_", "$")):
            k -= 1
        return src[k + 1 : j + 1] in _REGEX_PRECEDING_WORDS
    return False


def _skip_ts_regex(src: str, i: int) -> int:
    """Advance past a JS/TS /regex/flags literal starting at ``i``; else return ``i``."""
    n = len(src)
    if i >= n or src[i] != "/" or src.startswith(("//", "/*"), i):
        return i
    if not _can_start_ts_regex(src, i):
        return i
    k = i + 1
    in_class = False
    while k < n:
        ch = src[k]
        if ch in ("\n", "\r"):
            return i
        if ch == "\\":
            k += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]" and in_class:
            in_class = False
        elif ch == "/" and not in_class:
            k += 1
            while k < n and src[k].isalpha():
                k += 1
            return k
        k += 1
    return i


def _skip_ts_non_code(src: str, i: int) -> int:
    nxt = _skip_ts_comment(src, i)
    if nxt > i:
        return nxt
    nxt = _skip_ts_regex(src, i)
    if nxt > i:
        return nxt
    return _skip_ts_string(src, i)


def _skip_ws_and_comments(src: str, i: int, *, stop_at_newline: bool = False) -> int:
    n = len(src)
    while i < n:
        ch = src[i]
        if ch in (" ", "\t", "\r") or (not stop_at_newline and ch == "\n"):
            i += 1
            continue
        nxt = _skip_ts_comment(src, i)
        if nxt > i:
            if stop_at_newline and src[i : i + 2] == "//":
                break
            i = nxt
            continue
        break
    return i


def _find_ts_matching(src: str, open_pos: int, open_ch: str, close_ch: str) -> int:
    """Find matching closing delimiter from ``open_pos``, respecting strings/comments/generics."""
    n = len(src)
    if open_pos < 0 or open_pos >= n or src[open_pos] != open_ch:
        return -1
    depth = 1
    sub_paren = 0
    sub_brace = 0
    sub_bracket = 0
    i = open_pos + 1
    while i < n:
        nxt = _skip_ts_non_code(src, i)
        if nxt > i:
            i = nxt
            continue
        if open_ch == "<" and src.startswith("=>", i):
            i += 2
            continue
        ch = src[i]
        if open_ch == "<":
            if ch == "(":
                sub_paren += 1
            elif ch == ")" and sub_paren > 0:
                sub_paren -= 1
            elif ch == "{":
                sub_brace += 1
            elif ch == "}" and sub_brace > 0:
                sub_brace -= 1
            elif ch == "[":
                sub_bracket += 1
            elif ch == "]" and sub_bracket > 0:
                sub_bracket -= 1
            if sub_paren == 0 and sub_brace == 0 and sub_bracket == 0:
                if ch == "<":
                    depth += 1
                elif ch == ">":
                    depth -= 1
                    if depth == 0:
                        return i
        else:
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return -1


def _scan_ts_fn_body_or_semi(src: str, after_params_pos: int) -> tuple[int, int, str]:
    """Scan optional return type after `)` until function body `{` or `;`."""
    n = len(src)
    i = after_params_pos
    prev_tok = ")"
    while i < n:
        if src[i].isspace():
            i += 1
            continue
        nxt_c = _skip_ts_comment(src, i)
        if nxt_c > i:
            i = nxt_c
            continue
        nxt_s = _skip_ts_string(src, i)
        if nxt_s > i:
            prev_tok = "literal"
            i = nxt_s
            continue
        ch = src[i]
        if ch == ";":
            return i, i + 1, "semi"
        if ch == "{":
            close_b = _find_ts_matching(src, i, "{", "}")
            if prev_tok in _TYPE_OBJ_PREFIX_TOKENS and close_b != -1:
                prev_tok = "}"
                i = close_b + 1
                continue
            decl_end = (close_b + 1) if close_b != -1 else n
            return i, decl_end, "body"
        if ch in ("(", "[", "<"):
            close_map = {"(": ")", "[": "]", "<": ">"}
            close_d = _find_ts_matching(src, i, ch, close_map[ch])
            if close_d != -1:
                prev_tok = close_map[ch]
                i = close_d + 1
                continue
        if src.startswith("=>", i):
            prev_tok = "=>"
            i += 2
            continue
        if ch.isalnum() or ch in ("_", "$"):
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in ("_", "$")):
                j += 1
            prev_tok = src[i:j]
            i = j
            continue
        prev_tok = ch
        i += 1
    return n, n, "eof"


def _find_ts_top_level_char(src: str, start: int, targets: set[str]) -> tuple[int, str]:
    """Scan forward respecting delimiters, strings, comments until a top-level target char."""
    n = len(src)
    i = start
    while i < n:
        nxt = _skip_ts_non_code(src, i)
        if nxt > i:
            i = nxt
            continue
        ch = src[i]
        if ch in targets:
            if ch == "=" and (
                src.startswith("=>", i)
                or src.startswith("==", i)
                or (i > 0 and src[i - 1] in ("!", "<", ">", "="))
            ):
                i += 2 if src.startswith(("=>", "=="), i) else 1
                continue
            return i, ch
        if ch in ("(", "[", "{"):
            close_map = {"(": ")", "[": "]", "{": "}"}
            close_d = _find_ts_matching(src, i, ch, close_map[ch])
            i = (close_d + 1) if close_d != -1 else n
            continue
        if ch == "<":
            close_d = _find_ts_matching(src, i, "<", ">")
            if close_d != -1:
                i = close_d + 1
                continue
        i += 1
    return n, ""


def _find_ts_stmt_end(src: str, start: int) -> int:
    """Find end of a TS/JS expression/value statement (handles semicolons and balanced lines)."""
    n = len(src)
    i = start
    depth = 0
    while i < n:
        nxt = _skip_ts_non_code(src, i)
        if nxt > i:
            i = nxt
            continue
        ch = src[i]
        if ch in ("(", "[", "{"):
            depth += 1
        elif ch in (")", "]", "}"):
            if depth > 0:
                depth -= 1
        elif depth == 0:
            if ch == ";":
                return i + 1
            if ch == "\n":
                before = src[start:i].rstrip()
                after_i = _skip_ws_and_comments(src, i + 1, stop_at_newline=True)
                cont_before = before.endswith(("=", ":", ",", "=>", "(", "[", "{", "?", "|", "&", "+"))
                cont_after = after_i < n and src[after_i : after_i + 1] in (".", "?", "|", "&", ":")
                if not cont_before and not cont_after:
                    return i
        i += 1
    return n


def _is_safe_ts_literal(rhs: str) -> bool:
    s = " ".join(rhs.strip().split())
    if not s:
        return False
    if _PRIMITIVE_TS_LITERAL_RE.match(s):
        return True
    if s.startswith("[") and any(s.endswith(suf) for suf in ("]", "] as const")):
        inner = s[:-8].strip() if s.endswith("as const") else s
        if not any(bad in inner for bad in ("{", "(", "=>", "function", ";")):
            elems = [e.strip() for e in inner[1:-1].split(",") if e.strip()]
            return all(_PRIMITIVE_TS_LITERAL_RE.match(el) for el in elems)
    return False


def _split_ts_lhs_type(lhs: str) -> tuple[str, bool]:
    """Return (lhs_without_type_annotation, has_type_annotation)."""
    idx, ch = _find_ts_top_level_char(lhs, 0, {":"})
    if ch == ":" and idx < len(lhs):
        return lhs[:idx].strip(), True
    return lhs.strip(), False


def _find_arrow_sign(src: str, start: int) -> int:
    """Scan optional arrow params/return type to find the implementation `=>` token."""
    n = len(src)
    i = _skip_ws_and_comments(src, start)
    if src.startswith("async", i) and (i + 5 == n or not src[i + 5].isalnum()):
        i = _skip_ws_and_comments(src, i + 5)
    if i < n and src[i] == "<":
        close_g = _find_ts_matching(src, i, "<", ">")
        if close_g == -1:
            return -1
        i = _skip_ws_and_comments(src, close_g + 1)
    if i < n and src[i] == "(":
        close_p = _find_ts_matching(src, i, "(", ")")
        if close_p == -1:
            return -1
        i = _skip_ws_and_comments(src, close_p + 1)
    elif i < n and (src[i].isalpha() or src[i] in ("_", "$")):
        while i < n and (src[i].isalnum() or src[i] in ("_", "$")):
            i += 1
        i = _skip_ws_and_comments(src, i)
        return i if src.startswith("=>", i) else -1
    else:
        return -1

    if src.startswith("=>", i):
        return i
    if i >= n or src[i] != ":":
        return -1
    i += 1
    prev_tok = ":"
    while i < n:
        if src[i].isspace():
            i += 1
            continue
        nxt_c = _skip_ts_comment(src, i)
        if nxt_c > i:
            i = nxt_c
            continue
        nxt_s = _skip_ts_string(src, i)
        if nxt_s > i:
            prev_tok = "literal"
            i = nxt_s
            continue
        if src.startswith("=>", i):
            return i
        ch = src[i]
        if ch in (";", "="):
            return -1
        if ch == "{":
            close_b = _find_ts_matching(src, i, "{", "}")
            if prev_tok in _TYPE_OBJ_PREFIX_TOKENS and close_b != -1:
                prev_tok = "}"
                i = close_b + 1
                continue
            return -1
        if ch in ("(", "[", "<"):
            close_map = {"(": ")", "[": "]", "<": ">"}
            close_d = _find_ts_matching(src, i, ch, close_map[ch])
            if close_d == -1:
                return -1
            prev_tok = close_map[ch]
            i = close_d + 1
            continue
        prev_tok = ch
        i += 1
    return -1


def _extract_ts_class_members(class_src: str, open_brace: int, close_brace: int) -> list[str]:
    """Extract non-private public signatures/fields from a TS/JS class body."""
    out: list[str] = [class_src[:open_brace].rstrip() + " {"]
    i = open_brace + 1
    n = close_brace
    while i < n:
        i = _skip_ws_and_comments(class_src, i)
        if i >= n:
            break
        line_start = i
        if class_src[i] == "{":
            end_b = _find_ts_matching(class_src, i, "{", "}")
            i = (end_b + 1) if end_b != -1 else n
            continue
        idx_semi, hit = _find_ts_top_level_char(class_src[:n], i, {";", "(", "{"})
        if hit == "(":
            close_p = _find_ts_matching(class_src, idx_semi, "(", ")")
            if close_p == -1:
                break
            sig_end, decl_end, _ = _scan_ts_fn_body_or_semi(class_src[:n], close_p + 1)
            raw_sig = class_src[line_start:sig_end].strip()
            name_m = re.search(r"([A-Za-z0-9_$]+)\s*(?:<[^>]*>)?\s*\(", class_src[line_start : idx_semi + 1])
            mname = name_m.group(1) if name_m else ""
            if not re.match(r"^\s*(?:private|protected)\b", raw_sig) and not mname.startswith("_"):
                out.append("  " + raw_sig + ";")
            i = max(i + 1, decl_end)
            continue
        if hit == "{":
            end_b = _find_ts_matching(class_src, idx_semi, "{", "}")
            i = (end_b + 1) if end_b != -1 else n
            continue
        stmt_end = min(n, _find_ts_stmt_end(class_src[:n], i))
        prop = class_src[line_start:stmt_end].strip().rstrip(";").strip()
        if prop and not re.match(r"^\s*(?:private|protected)\b", prop) and not prop.startswith("_"):
            if "=" in prop:
                lhs, rhs = prop.split("=", 1)
                prop = f"{lhs.rstrip()} = {rhs.strip()}" if _is_safe_ts_literal(rhs) else lhs.rstrip()
            out.append("  " + prop + ";")
        i = max(i + 1, stmt_end)
    out.append("}")
    return out


def _extract_ts_js_interface(source: str) -> str:
    """Extract only public TS/JS exports & balanced signatures — never implementation bodies."""
    out: list[str] = []
    n = len(source)
    i = 0
    while i < n:
        if source[i] in (" ", "\t", "\r", "\n"):
            i += 1
            continue
        nxt = _skip_ts_non_code(source, i)
        if nxt > i:
            i = nxt
            continue
        if source[i] in ("{", "(", "["):
            close_map = {"{": "}", "(": ")", "[": "]"}
            close_d = _find_ts_matching(source, i, source[i], close_map[source[i]])
            i = (close_d + 1) if close_d != -1 else (i + 1)
            continue

        line_start = source.rfind("\n", 0, i) + 1
        if source[line_start:i].strip() or not source.startswith("export", i):
            if source[i].isalnum() or source[i] in ("_", "$"):
                while i < n and (source[i].isalnum() or source[i] in ("_", "$")):
                    i += 1
            else:
                i += 1
            continue

        segment = source[line_start:]
        m_reexp = _TS_REEXPORT_RE.match(segment)
        if m_reexp:
            out.append(m_reexp.group(0).strip())
            out.append("")
            i = line_start + m_reexp.end()
            continue

        m_type = _TS_TYPE_DECL_RE.match(segment)
        if m_type:
            kind = m_type.group(1)
            scan_from = line_start + m_type.end()
            if kind in ("interface", "enum"):
                b_pos, hit = _find_ts_top_level_char(source, scan_from, {"{"})
                if hit == "{":
                    close_b = _find_ts_matching(source, b_pos, "{", "}")
                    if close_b != -1:
                        out.append(source[line_start : close_b + 1].strip())
                        out.append("")
                        i = close_b + 1
                        continue
            stmt_end = _find_ts_stmt_end(source, scan_from)
            out.append(source[line_start:stmt_end].strip())
            out.append("")
            i = max(line_start + 1, stmt_end)
            continue

        m_fn = _TS_FN_DECL_RE.match(segment)
        if m_fn:
            p_pos, hit = _find_ts_top_level_char(source, line_start + m_fn.end(), {"(", ";"})
            if hit == "(":
                close_p = _find_ts_matching(source, p_pos, "(", ")")
                if close_p != -1:
                    sig_end, decl_end, _ = _scan_ts_fn_body_or_semi(source, close_p + 1)
                    sig = source[line_start:sig_end].strip().rstrip(";").rstrip()
                    if sig:
                        out.append(sig + ";")
                        out.append("")
                    i = max(line_start + 1, decl_end)
                    continue

        m_cls = _TS_CLASS_RE.match(segment)
        if m_cls:
            b_pos, hit = _find_ts_top_level_char(source, line_start + m_cls.end(), {"{"})
            if hit == "{":
                close_b = _find_ts_matching(source, b_pos, "{", "}")
                if close_b != -1:
                    rel_open = b_pos - line_start
                    rel_close = close_b - line_start
                    out.extend(_extract_ts_class_members(source[line_start : close_b + 1], rel_open, rel_close))
                    out.append("")
                    i = close_b + 1
                    continue

        m_val = _TS_VAL_DECL_RE.match(segment)
        if m_val:
            scan_from = line_start + m_val.end()
            sep_pos, hit = _find_ts_top_level_char(source, scan_from, {"=", ";"})
            if hit == ";":
                out.append(source[line_start : sep_pos + 1].strip())
                out.append("")
                i = sep_pos + 1
                continue
            if hit == "=":
                lhs = source[line_start:sep_pos].strip()
                rhs_start = _skip_ws_and_comments(source, sep_pos + 1)
                fn_rhs = re.match(r"(?:async\s+)?function\*?(?:\s+[A-Za-z0-9_$]+)?", source[rhs_start:])
                if fn_rhs:
                    p_pos, p_hit = _find_ts_top_level_char(source, rhs_start + fn_rhs.end(), {"(", ";"})
                    if p_hit == "(":
                        close_p = _find_ts_matching(source, p_pos, "(", ")")
                        if close_p != -1:
                            sig_end, decl_end, _ = _scan_ts_fn_body_or_semi(source, close_p + 1)
                            out.append(source[line_start:sig_end].strip().rstrip(";") + ";")
                            out.append("")
                            i = max(line_start + 1, decl_end)
                            continue
                arrow_pos = _find_arrow_sign(source, rhs_start)
                if arrow_pos != -1:
                    out.append(source[line_start:arrow_pos].strip() + " => ...;")
                    out.append("")
                    body_start = _skip_ws_and_comments(source, arrow_pos + 2)
                    if body_start < n and source[body_start] == "{":
                        close_b = _find_ts_matching(source, body_start, "{", "}")
                        decl_end = (close_b + 1) if close_b != -1 else n
                        after_b = _skip_ws_and_comments(source, decl_end, stop_at_newline=True)
                        if after_b < n and source[after_b] == ";":
                            decl_end = after_b + 1
                    else:
                        decl_end = _find_ts_stmt_end(source, body_start)
                    i = max(line_start + 1, decl_end)
                    continue

                stmt_end = _find_ts_stmt_end(source, rhs_start)
                rhs_text = source[rhs_start:stmt_end].strip().rstrip(";").strip()
                lhs_name, has_type = _split_ts_lhs_type(lhs)
                if has_type:
                    if len(rhs_text) <= 80 and _is_safe_ts_literal(rhs_text):
                        out.append(f"{lhs} = {rhs_text};")
                    else:
                        out.append(f"{lhs};")
                else:
                    if len(rhs_text) <= 140 and _is_safe_ts_literal(rhs_text):
                        out.append(f"{lhs} = {rhs_text};")
                    else:
                        out.append(f"{lhs_name}: unknown;")
                out.append("")
                i = max(line_start + 1, stmt_end)
                continue

        if source[i].isalnum() or source[i] in ("_", "$"):
            while i < n and (source[i].isalnum() or source[i] in ("_", "$")):
                i += 1
        else:
            i += 1

    return "\n".join(out).strip() + ("\n" if out else "")


def extract_public_interface(file_path: str | Path) -> str:
    """Extract only public signatures, types, and interfaces — never implementation bodies."""
    p = Path(file_path)
    if not p.is_file():
        raise FileNotFoundError(f"Interface file not found: {p}")
    source = p.read_text(encoding="utf-8", errors="replace")
    suffix = p.suffix.lower()
    if suffix == ".py":
        return _extract_python_interface(source)
    if suffix in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"):
        return _extract_ts_js_interface(source)
    return f"# Public interface extraction supports Python/TS/JS; skipped raw body of '{p.name}'.\n"
