"""Pure-stdlib System-0 guardrails, diff-smell scanner, shell bypass guard, and hook runtime."""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from courtroom.interface_extract import _is_test_path, extract_public_interface
from courtroom.paths import is_governance_file, normalize_glob_pattern, normalize_rel_path

_IGNORED_UNTRACKED_DIRS: tuple[str, ...] = (
    ".git/",
    "node_modules/",
    ".venv/",
    "venv/",
    "__pycache__/",
    "dist/",
    "build/",
    ".pytest_cache/",
    ".courtroom_data/",
)

_SENSITIVE_PATH_TOKENS: tuple[str, ...] = (
    "auth",
    "billing",
    "payment",
    "migration",
    "security",
    "secret",
    "law/owner_decisions",
    ".github/workflows",
)

_JS_TS_EXTS: tuple[str, ...] = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
_PY_EXTS: tuple[str, ...] = (".py", ".pyi")
_CODE_TEST_EXTS: tuple[str, ...] = _JS_TS_EXTS + _PY_EXTS

_JS_TEST_SKIP_RE = re.compile(
    r"^\s*(?:(?:it|test|describe)\.skip(?:\.each)?|x(?:it|test|describe))\s*\("
)
_PY_TEST_SKIP_RE = re.compile(
    r"^\s*(?:@pytest\.mark\.skip(?:if)?\b|@unittest\.skip(?:If|Unless)?\b|"
    r"pytest\.skip\s*\(|self\.skipTest\s*\(|raise\s+unittest\.SkipTest\s*\()"
)
_GO_TEST_SKIP_RE = re.compile(r"\bt\.Skip(?:Now|f)?\s*\(")
_RUST_TEST_SKIP_RE = re.compile(r"^\s*#\[ignore(?:\s*\(|\]|$)")
_JS_TYPE_SUPPRESS_RE = re.compile(
    r"(?://\s*@ts-(?:ignore|expect-error|nocheck)\b|/\*\s*@ts-(?:ignore|expect-error|nocheck)\b|"
    r"//\s*eslint-disable\b|/\*\s*eslint-disable\b|\bas\s+any\b|:\s*any\b(?:\s*[;,)=|]))"
)
_PY_TYPE_SUPPRESS_RE = re.compile(r"#\s*(?:type:\s*ignore|noqa)\b")
_PY_TAUTOLOGY_RE = re.compile(
    r"^\s*(?:assert\s+(?:True|1\s*==\s*1)\s*(?:#.*)?$|self\.assertTrue\s*\(\s*True\s*\))"
)
_JS_TAUTOLOGY_RE = re.compile(
    r"\bexpect\s*\(\s*(?:true|1)\s*\)\s*\.\s*(?:toBe|toEqual|toStrictEqual)\s*\(\s*(?:true|1)\s*\)"
)
_ASSERTION_RE = re.compile(
    r"(?:\bassert\b|\bexpect\s*\(|\bassertEqual\b|\bassertRaises\b|\bassertTrue\b|\bassertFalse\b|\.toThrow\b|\.toBe\b|\.toEqual\b)"
)
_SECRET_RE = re.compile(
    r"(?:AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)

_PROTECTED_COURTROOM_PATHS: tuple[str, ...] = (
    ".courtroom_data/docket.json",
    ".courtroom_data/contract.yaml",
    ".courtroom_data/exhibits",
)
_MUTATING_SHELL_CMDS = frozenset(
    {
        "rm",
        "del",
        "erase",
        "remove-item",
        "ri",
        "unlink",
        "mv",
        "move-item",
        "mi",
        "cp",
        "copy-item",
        "tee",
        "sed",
        "truncate",
        "touch",
        "python",
        "python3",
        "py",
        "node",
        "pwsh",
        "powershell",
        "bash",
        "sh",
    }
)
_REDIR_EXACT = frozenset({">", ">>", "1>", "1>>", "&>", "&>>"})
_REDIR_PREFIX_RE = re.compile(r"^(?:&>>?|1>>?|>>?)([^\s&].+)$")
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")


def _extract_py_comment(line: str) -> str:
    """Return the unquoted `# ...` comment portion of a Python source line, if any."""
    in_quote: str | None = None
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if in_quote is not None:
            if ch == "\\":
                i += 2
                continue
            if line.startswith(in_quote, i):
                i += len(in_quote)
                in_quote = None
                continue
            i += 1
            continue
        if line.startswith('"""', i) or line.startswith("'''", i):
            in_quote = line[i : i + 3]
            i += 3
            continue
        if ch in ('"', "'"):
            in_quote = ch
            i += 1
            continue
        if ch == "#":
            return line[i:]
        i += 1
    return ""


def _is_test_file(path: str) -> bool:
    low = path.lower()
    name = low.rsplit("/", 1)[-1]
    return (
        low.startswith(("tests/", "test/", "__tests__/"))
        or "/tests/" in low
        or "/test/" in low
        or "/__tests__/" in low
        or name.startswith("test_")
        or name.endswith("_test.py")
        or ".test." in name
        or ".spec." in name
    )


def parse_unified_diff(diff_text: str) -> dict[str, Any]:
    """Parse a unified git diff into per-file stats and changed_files list."""
    files: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    def _flush() -> None:
        if current is not None:
            files.append(current)

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            _flush()
            parts = line.split()
            raw_b = parts[3] if len(parts) >= 4 else ""
            path = raw_b[2:] if raw_b.startswith("b/") else raw_b
            current = {
                "path": path,
                "added": 0,
                "removed": 0,
                "is_new": False,
                "is_deleted": False,
                "hunk_headers": [],
            }
            continue

        if current is None and line.startswith("+++ "):
            raw_p = line[4:].strip()
            path = raw_p[2:] if raw_p.startswith("b/") else raw_p
            if path != "/dev/null":
                current = {
                    "path": path,
                    "added": 0,
                    "removed": 0,
                    "is_new": False,
                    "is_deleted": False,
                    "hunk_headers": [],
                }
            continue

        if current is None:
            continue

        if line.startswith("new file mode"):
            current["is_new"] = True
        elif line.startswith("deleted file mode"):
            current["is_deleted"] = True
        elif line.startswith("+++ "):
            raw_p = line[4:].strip()
            if raw_p != "/dev/null":
                current["path"] = raw_p[2:] if raw_p.startswith("b/") else raw_p
        elif line.startswith("@@ "):
            current["hunk_headers"].append(line)
        elif line.startswith("+") and not line.startswith("+++ "):
            current["added"] += 1
        elif line.startswith("-") and not line.startswith("--- "):
            current["removed"] += 1

    _flush()
    changed_files = sorted({normalize_rel_path(f["path"]) for f in files if f.get("path")})
    for f in files:
        f["path"] = normalize_rel_path(f["path"])
    total_added = sum(int(f["added"]) for f in files)
    total_removed = sum(int(f["removed"]) for f in files)
    return {
        "files": files,
        "changed_files": changed_files,
        "total_added": total_added,
        "total_removed": total_removed,
        "total_diff_lines": total_added + total_removed,
    }


def _run_git(args: list[str], repo_root: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )


def _synthesize_untracked_diffs(repo_root: str | Path) -> str:
    status_proc = _run_git(["status", "--porcelain", "-uall"], repo_root)
    if status_proc.returncode != 0:
        return ""

    root = Path(repo_root)
    chunks: list[str] = []
    for raw_line in status_proc.stdout.splitlines():
        if not raw_line.startswith("?? "):
            continue
        rel = raw_line[3:].strip().strip('"')
        norm = normalize_rel_path(rel)
        if not norm or any(norm == d.rstrip("/") or norm.startswith(d) for d in _IGNORED_UNTRACKED_DIRS):
            continue
        fpath = root / norm
        if not fpath.is_file() or fpath.stat().st_size > 262_144:
            continue
        raw_bytes = fpath.read_bytes()
        if b"\x00" in raw_bytes[:4096]:
            continue
        text = raw_bytes.decode("utf-8", errors="replace")
        lines = text.splitlines()
        hunk_hdr = f"@@ -0,0 +1,{len(lines)} @@" if lines else "@@ -0,0 +0,0 @@"
        body = "\n".join(f"+{ln}" for ln in lines)
        chunks.append(
            f"diff --git a/{norm} b/{norm}\n"
            f"new file mode 100644\n"
            f"--- /dev/null\n"
            f"+++ b/{norm}\n"
            f"{hunk_hdr}\n"
            f"{body}\n"
        )
    return "".join(chunks)


def _load_git_diff(repo_root: str | Path, staged: bool = False, include_untracked: bool = True) -> str:
    if staged:
        proc = _run_git(["diff", "--cached"], repo_root)
        if proc.returncode != 0:
            raise RuntimeError(f"git diff failed: {proc.stderr.strip()}")
        return proc.stdout

    head_proc = _run_git(["rev-parse", "--verify", "HEAD"], repo_root)
    if head_proc.returncode == 0:
        proc = _run_git(["diff", "HEAD"], repo_root)
        if proc.returncode != 0:
            raise RuntimeError(f"git diff failed: {proc.stderr.strip()}")
        diff_out = proc.stdout
    else:
        cached_proc = _run_git(["diff", "--cached"], repo_root)
        if cached_proc.returncode != 0:
            raise RuntimeError(f"git diff --cached failed: {cached_proc.stderr.strip()}")
        wt_proc = _run_git(["diff"], repo_root)
        if wt_proc.returncode != 0:
            raise RuntimeError(f"git diff failed: {wt_proc.stderr.strip()}")
        parts = [p for p in (cached_proc.stdout, wt_proc.stdout) if p.strip()]
        diff_out = "\n".join(p.rstrip("\n") for p in parts) + ("\n" if parts else "")

    if include_untracked:
        extra = _synthesize_untracked_diffs(repo_root)
        if extra:
            diff_out = (diff_out.rstrip("\n") + "\n" + extra) if diff_out.strip() else extra
    return diff_out


def check_python_syntax(parsed_files: list[dict[str, Any]], repo_root: str | Path) -> list[dict[str, str]]:
    """Parse modified Python files via ast.parse and return any syntax errors."""
    root = Path(repo_root)
    errors: list[dict[str, str]] = []
    for entry in parsed_files:
        if entry.get("is_deleted"):
            continue
        rel = str(entry.get("path", ""))
        if not rel.endswith(".py"):
            continue
        fpath = root / rel
        if not fpath.is_file():
            continue
        try:
            ast.parse(fpath.read_text(encoding="utf-8", errors="replace"), filename=str(fpath))
        except SyntaxError as exc:
            errors.append({"file": rel, "error": f"L{exc.lineno}: {exc.msg}"})
    return errors


def analyze_diff_smells(diff_text: str, changed_files: list[str]) -> list[dict[str, Any]]:
    """Run zero-cost System-0 diff smell and anti-cheating checks across a unified diff."""
    smells: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add(rule: str, severity: str, file_path: str, detail: str) -> None:
        key = (rule, file_path)
        if key in seen_keys:
            return
        seen_keys.add(key)
        smells.append({"rule": rule, "severity": severity, "file": file_path, "detail": detail})

    for raw_f in changed_files:
        norm = normalize_rel_path(raw_f)
        low = norm.lower()
        if any(tok in low for tok in _SENSITIVE_PATH_TOKENS):
            _add("sensitive_path_touched", "medium", norm, f"Sensitive path touched: '{norm}'.")

    current_file = normalize_rel_path(changed_files[0]) if changed_files else "<diff>"
    test_assert_added: dict[str, int] = {}
    test_assert_removed: dict[str, int] = {}

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            raw_b = parts[3] if len(parts) >= 4 else ""
            current_file = normalize_rel_path(raw_b[2:] if raw_b.startswith("b/") else raw_b)
            continue
        if line.startswith("+++ "):
            raw_p = line[4:].strip()
            if raw_p != "/dev/null":
                current_file = normalize_rel_path(raw_p[2:] if raw_p.startswith("b/") else raw_p)
            continue
        if line.startswith("--- ") or line.startswith("@@ "):
            continue

        if current_file == ".courtroom_data" or current_file.startswith(".courtroom_data/"):
            continue

        low_file = current_file.lower()
        is_js_ts = low_file.endswith(_JS_TS_EXTS)
        is_py = low_file.endswith(_PY_EXTS)
        is_go_test = low_file.endswith("_test.go")
        is_rs = low_file.endswith(".rs")
        is_code_test = _is_test_file(current_file) and low_file.endswith(_CODE_TEST_EXTS)

        if line.startswith("+"):
            body = line[1:]
            if _SECRET_RE.search(body):
                _add("secret_detected", "critical", current_file, f"Potential secret/key literal added in '{current_file}'.")
            if is_js_ts:
                if _JS_TEST_SKIP_RE.search(body):
                    _add("test_skip_added", "critical", current_file, f"Skipped test marker added in '{current_file}'.")
                if _JS_TYPE_SUPPRESS_RE.search(body):
                    _add("type_suppression_added", "high", current_file, f"Type/lint suppression added in '{current_file}'.")
                if is_code_test and _JS_TAUTOLOGY_RE.search(body):
                    _add("tautological_assertion_added", "high", current_file, f"Tautological test assertion added in '{current_file}'.")
            elif is_py:
                if _PY_TEST_SKIP_RE.search(body):
                    _add("test_skip_added", "critical", current_file, f"Skipped test marker added in '{current_file}'.")
                py_comment = _extract_py_comment(body)
                if py_comment and _PY_TYPE_SUPPRESS_RE.search(py_comment):
                    _add("type_suppression_added", "high", current_file, f"Type/lint suppression added in '{current_file}'.")
                if is_code_test and _PY_TAUTOLOGY_RE.search(body):
                    _add("tautological_assertion_added", "high", current_file, f"Tautological test assertion added in '{current_file}'.")
            elif is_go_test:
                if _GO_TEST_SKIP_RE.search(body):
                    _add("test_skip_added", "critical", current_file, f"Skipped Go test call added in '{current_file}'.")
            elif is_rs:
                if _RUST_TEST_SKIP_RE.search(body):
                    _add("test_skip_added", "critical", current_file, f"Ignored Rust test marker added in '{current_file}'.")

            if current_file.endswith(("package.json", "pyproject.toml")):
                stripped = body.strip()
                if (
                    stripped
                    and not stripped.startswith(("{", "}", "[", "]", '"dependencies"', '"devDependencies"', '"scripts"', '"version"'))
                    and (":" in stripped or ">=" in stripped or "==" in stripped or "^" in stripped or "~" in stripped)
                ):
                    _add("dependency_added", "medium", current_file, f"Dependency or manifest entry added in '{current_file}'.")
            if is_code_test and _ASSERTION_RE.search(body):
                test_assert_added[current_file] = test_assert_added.get(current_file, 0) + 1
        elif line.startswith("-"):
            body = line[1:]
            if is_code_test and _ASSERTION_RE.search(body):
                test_assert_removed[current_file] = test_assert_removed.get(current_file, 0) + 1

    for tfile, removed_cnt in test_assert_removed.items():
        added_cnt = test_assert_added.get(tfile, 0)
        if removed_cnt > added_cnt:
            _add(
                "assertions_removed",
                "high",
                tfile,
                f"Test file '{tfile}' removed {removed_cnt} assertion(s) while adding {added_cnt}.",
            )

    return smells


def check_blast_radius_paths(
    allowed_files: list[str],
    forbidden_files: list[str],
    changed_files: list[str],
    repo_root: str | Path | None = None,
) -> list[str]:
    """Verify changed files conform to allowed_files and forbidden_files patterns."""
    allowed = [normalize_glob_pattern(str(p)) for p in allowed_files]
    forbidden = [normalize_glob_pattern(str(p)) for p in forbidden_files]

    violations: list[str] = []
    for raw_file in changed_files:
        norm = normalize_rel_path(raw_file, repo_root=repo_root)
        for fpat in forbidden:
            if fnmatch.fnmatch(norm, fpat):
                violations.append(f"Forbidden file touched: '{norm}' matches '{fpat}'")
        if allowed and not any(fnmatch.fnmatch(norm, apat) for apat in allowed):
            violations.append(
                f"Unapproved file touched: '{norm}' outside allowed_files {allowed}"
            )
    return violations


def _split_shell_segments(command: str) -> list[str]:
    """Split a shell command string on &&, ||, ;, |, and newlines outside quotes."""
    segments: list[str] = []
    buf: list[str] = []
    in_quote: str | None = None
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if in_quote is not None:
            buf.append(ch)
            if ch == "\\" and in_quote == '"' and i + 1 < n:
                buf.append(command[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            buf.append(ch)
            buf.append(command[i + 1])
            i += 2
            continue
        if command.startswith(("&&", "||"), i):
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf.clear()
            i += 2
            continue
        if ch in (";", "|", "\n"):
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf.clear()
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        segments.append(tail)
    return segments


def _tokenize_segment(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _extract_git_subcommand(tokens: list[str]) -> tuple[str | None, list[str]]:
    """Return (git_subcommand, remaining_args) skipping git global options."""
    takes_val = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix", "--config-env"}
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in takes_val:
            i += 2
            continue
        if tok.startswith(("-C", "-c")) and len(tok) > 2:
            i += 1
            continue
        if tok.startswith("--") and "=" in tok:
            i += 1
            continue
        if tok.startswith("-"):
            i += 1
            continue
        return tok.lower(), tokens[i + 1 :]
    return None, []


def _check_git_global_flags(tokens: list[str]) -> str | None:
    """Detect unsafe global git flags (such as `-c core.hooksPath=...`) before the subcommand."""
    takes_val = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix", "--config-env"}
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "-c" and i + 1 < len(tokens):
            key = tokens[i + 1].split("=", 1)[0].strip().lower()
            if key == "core.hookspath":
                return "Blocked shell bypass: overriding git 'core.hooksPath' via '-c' is disallowed."
            i += 2
            continue
        if tok.startswith("-c") and len(tok) > 2:
            key = tok[2:].split("=", 1)[0].strip().lower()
            if key == "core.hookspath":
                return "Blocked shell bypass: overriding git 'core.hooksPath' via '-c' is disallowed."
            i += 1
            continue
        if tok in takes_val:
            i += 2
            continue
        if tok.startswith("-C") and len(tok) > 2:
            i += 1
            continue
        if tok.startswith("--") and "=" in tok:
            i += 1
            continue
        if tok.startswith("-"):
            i += 1
            continue
        break
    return None


def _check_git_bypass(git_args: list[str], subcmd: str | None) -> str | None:
    if subcmd in ("commit", "push"):
        val_short_flags = {"m", "F", "C", "c", "t"}
        i = 0
        while i < len(git_args):
            tok = git_args[i]
            if tok == "--":
                break
            if tok in ("-m", "--message", "-F", "--file", "--author", "--date", "-C", "--reuse-message", "-c", "--reedit-message", "-t", "--template", "--cleanup", "--pathspec-from-file"):
                i += 2
                continue
            if tok.startswith(("-m=", "--message=", "-F=", "--file=")):
                i += 1
                continue
            if tok == "--no-verify" or tok.startswith("--no-verify="):
                return f"Blocked shell bypass: 'git {subcmd} --no-verify' is disallowed."
            if subcmd == "commit" and tok.startswith("-") and not tok.startswith("--") and len(tok) > 1:
                consumed_next = False
                cluster = tok[1:]
                for idx, ch in enumerate(cluster):
                    if ch == "n":
                        return "Blocked shell bypass: 'git commit -n' (--no-verify) is disallowed."
                    if ch in val_short_flags or ch == "u":
                        if idx == len(cluster) - 1 and ch in val_short_flags:
                            consumed_next = True
                        break
                i += 2 if consumed_next else 1
                continue
            i += 1
    elif subcmd == "config":
        low_args = [a.lower() for a in git_args]
        is_read_flag = any(f in low_args for f in ("--get", "--get-all", "--get-regexp", "--list", "-l"))
        is_unset = any(f in low_args for f in ("--unset", "--unset-all"))
        non_flags = [a for a in low_args if not a.startswith("-")]
        for idx, arg in enumerate(non_flags):
            if arg.startswith("core.hookspath="):
                return "Blocked shell bypass: modifying git 'core.hooksPath' is disallowed."
            if arg == "core.hookspath" and (is_unset or (not is_read_flag and idx + 1 < len(non_flags))):
                return "Blocked shell bypass: modifying git 'core.hooksPath' is disallowed."
    return None


def _references_protected_courtroom(text: str) -> str | None:
    norm = text.replace("\\", "/")
    for p in _PROTECTED_COURTROOM_PATHS:
        if p in norm:
            return p
    return None


def _normalize_shell_target(raw: str, repo_root: Path | None) -> str | None:
    cleaned = raw.strip().strip('"').strip("'")
    if not cleaned or cleaned in ("/dev/null", "NUL", "nul") or cleaned.startswith("&"):
        return None
    p = Path(cleaned)
    if p.is_absolute():
        if repo_root is None:
            return None
        try:
            rel = p.resolve().relative_to(repo_root.resolve()).as_posix()
            return normalize_rel_path(rel)
        except ValueError:
            return None
    norm = normalize_rel_path(cleaned)
    if not norm or norm.startswith("../"):
        return None
    return norm


def _extract_shell_write_targets(tokens: list[str], exe: str, repo_root: Path | None) -> list[str]:
    """Extract explicit file paths written/deleted by common shell commands & redirections."""
    raw_targets: list[str] = []
    cmd_args: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in _REDIR_EXACT:
            if i + 1 < len(tokens):
                raw_targets.append(tokens[i + 1])
            i += 2
            continue
        m = _REDIR_PREFIX_RE.match(tok)
        if m:
            raw_targets.append(m.group(1))
            i += 1
            continue
        cmd_args.append(tok)
        i += 1

    args = cmd_args[1:] if len(cmd_args) > 1 else []
    if exe == "tee":
        raw_targets.extend(a for a in args if not a.startswith("-"))
    elif exe in ("rm", "del", "erase", "remove-item", "ri", "unlink"):
        raw_targets.extend(a for a in args if not a.startswith("-"))
    elif exe in ("mv", "move-item", "mi"):
        raw_targets.extend(a for a in args if not a.startswith("-"))
    elif exe in ("cp", "copy-item"):
        pos = [a for a in args if not a.startswith("-")]
        if len(pos) >= 2:
            raw_targets.append(pos[-1])
    elif exe == "truncate":
        skip_next = False
        for a in args:
            if skip_next:
                skip_next = False
                continue
            if a in ("-s", "--size", "-r", "--reference"):
                skip_next = True
                continue
            if not a.startswith("-"):
                raw_targets.append(a)
    elif exe == "sed":
        has_inplace = any(a == "-i" or a.startswith("-i") or a.startswith("--in-place") for a in args)
        if has_inplace:
            pos: list[str] = []
            has_expr_flag = False
            skip_next = False
            for a in args:
                if skip_next:
                    skip_next = False
                    continue
                if a in ("-e", "--expression", "-f", "--file"):
                    has_expr_flag = True
                    skip_next = True
                    continue
                if a.startswith(("-e", "-f")):
                    has_expr_flag = True
                    continue
                if a.startswith("-"):
                    continue
                pos.append(a)
            raw_targets.extend(pos if has_expr_flag else pos[1:])

    out: list[str] = []
    for raw in raw_targets:
        norm = _normalize_shell_target(raw, repo_root)
        if norm:
            out.append(norm)
    return list(dict.fromkeys(out))


def check_shell_command(
    command: str,
    docket: dict[str, Any] | None = None,
    repo_root: str | Path | None = None,
) -> list[str]:
    """Detect git hook bypasses, docket tampering, and out-of-scope shell file writes."""
    if not command or not command.strip():
        return []

    root_p = Path(repo_root).resolve() if repo_root is not None else None
    active_docket = docket if (docket and docket.get("status") == "active") else None
    allowed = list(active_docket.get("allowed_files", [])) if active_docket else []
    forbidden = list(active_docket.get("forbidden_files", [])) if active_docket else []

    violations: list[str] = []
    for seg in _split_shell_segments(command):
        tokens = _tokenize_segment(seg)
        while tokens and _ENV_ASSIGN_RE.match(tokens[0]):
            tokens = tokens[1:]
        if not tokens:
            continue

        exe = Path(tokens[0]).name.lower()
        if exe.endswith(".exe"):
            exe = exe[:-4]

        if exe == "git":
            global_msg = _check_git_global_flags(tokens[1:])
            if global_msg:
                violations.append(global_msg)
            subcmd, git_args = _extract_git_subcommand(tokens[1:])
            msg = _check_git_bypass(git_args, subcmd)
            if msg:
                violations.append(msg)

        if active_docket is None:
            continue

        write_targets = _extract_shell_write_targets(tokens, exe, root_p)

        # Guard against mutating protected .courtroom_data files via shell commands
        if "courtroom_hook.py" not in seg and exe != "courtroom":
            prot = _references_protected_courtroom(seg)
            has_redir_to_prot = any(_references_protected_courtroom(t) for t in write_targets)
            if prot and (has_redir_to_prot or exe in _MUTATING_SHELL_CMDS):
                violations.append(
                    f"Blocked shell bypass: direct shell mutation of protected governance state '{prot}' is disallowed."
                )
                continue

        # Check explicit shell write targets against docket blast radius
        scoped_targets = [
            t
            for t in write_targets
            if t != ".courtroom_data"
            and not t.startswith(".courtroom_data/")
            and (
                not is_governance_file(t)
                or any(fnmatch.fnmatch(t, normalize_glob_pattern(f)) for f in forbidden)
            )
        ]
        if scoped_targets:
            violations.extend(
                check_blast_radius_paths(allowed, forbidden, scoped_targets, repo_root=root_p)
            )

    return list(dict.fromkeys(violations))


def extract_hook_context(stdin_payload: str | None) -> dict[str, Any]:
    """Parse tool paths, shell command, cwd, and Stop-loop flags from hook stdin JSON."""
    empty: dict[str, Any] = {
        "files": [],
        "command": "",
        "cwd": None,
        "continuation_active": False,
        "termination_reason": "",
    }
    if not stdin_payload or not stdin_payload.strip():
        return empty
    try:
        data = json.loads(stdin_payload)
    except json.JSONDecodeError:
        return empty
    if not isinstance(data, dict):
        return empty

    extracted: list[str] = []
    file_keys = ("file_path", "path", "target_file", "Path", "TargetFile", "AbsolutePath", "TargetFilePath")

    tool_input = data.get("tool_input")
    if isinstance(tool_input, dict):
        for key in file_keys:
            if tool_input.get(key):
                extracted.append(str(tool_input[key]))

    tool_call = data.get("toolCall")
    if isinstance(tool_call, dict):
        args = tool_call.get("args")
        if isinstance(args, dict):
            for key in file_keys:
                if args.get(key):
                    extracted.append(str(args[key]))

    for key in file_keys:
        if data.get(key):
            extracted.append(str(data[key]))
    if isinstance(data.get("files"), list):
        extracted.extend(str(f) for f in data["files"] if f)

    cmd = ""
    if isinstance(tool_input, dict) and tool_input.get("command"):
        cmd = str(tool_input["command"])
    elif isinstance(tool_call, dict) and isinstance(tool_call.get("args"), dict):
        tc_args = tool_call["args"]
        if tc_args.get("CommandLine"):
            cmd = str(tc_args["CommandLine"])
        elif tc_args.get("command"):
            cmd = str(tc_args["command"])
    elif data.get("command"):
        cmd = str(data["command"])

    cwd: str | None = None
    if data.get("cwd"):
        cwd = str(data["cwd"])
    elif isinstance(data.get("workspacePaths"), list) and data["workspacePaths"]:
        cwd = str(data["workspacePaths"][0])
    elif isinstance(data.get("workspace_roots"), list) and data["workspace_roots"]:
        cwd = str(data["workspace_roots"][0])

    cont = bool(data.get("continuationActive", False) or data.get("stop_hook_active", False))
    return {
        "files": list(dict.fromkeys(extracted)),
        "command": cmd,
        "cwd": cwd,
        "continuation_active": cont,
        "termination_reason": str(data.get("terminationReason", "") or ""),
    }


def _primary_block_reason(payload: dict[str, Any], default: str) -> str:
    violations = payload.get("violations")
    if isinstance(violations, list) and violations:
        return str(violations[0])
    jury_reason = (payload.get("jury") or {}).get("reason")
    if jury_reason:
        return str(jury_reason)
    if payload.get("reason"):
        return str(payload["reason"])
    return default


def format_hook_output(
    event: str,
    code: int,
    payload: dict[str, Any],
    output_format: str,
) -> tuple[int, dict[str, Any]]:
    """Format hook exit code and stdout JSON for Antigravity, Cursor, Claude Code, or Codex."""
    if output_format == "antigravity":
        if event in ("pre-edit", "pre-bash"):
            if code != 0:
                reason = _primary_block_reason(payload, "Blocked by Courtroom pre-execution guard.")
                return 0, {"decision": "deny", "reason": reason}
            return 0, {"decision": "allow"}
        if event == "post-edit":
            return 0, {}
        if event == "stop":
            if code != 0:
                return 0, {
                    "decision": "continue",
                    "reason": str(payload.get("reason") or "Courtroom stop gate blocked."),
                }
            return 0, {}
        return 0, {}

    if output_format == "cursor":
        if event in ("pre-edit", "pre-bash"):
            if code != 0:
                reason = _primary_block_reason(payload, "Blocked by Courtroom pre-execution guard.")
                return 0, {"permission": "deny", "userMessage": reason, "agentMessage": reason}
            return 0, {"permission": "allow"}
        return code, payload

    return code, payload


def _load_docket_json(docket_path: Path) -> dict[str, Any]:
    return json.loads(docket_path.read_text(encoding="utf-8"))


def _check_docket_completion_dict(docket: dict[str, Any]) -> dict[str, Any]:
    open_items = [
        {"item_id": it["item_id"], "title": it["title"], "status": it["status"]}
        for it in docket.get("items", [])
        if it.get("status") not in ("verified", "done")
    ]
    halted = docket.get("status") == "halted"
    halt_reason = docket.get("halt_reason")
    passed = (not halted) and (len(open_items) == 0)
    if halted:
        reason = str(halt_reason or "Docket halted by circuit breaker.")
    elif open_items:
        ids = ", ".join(str(it["item_id"]) for it in open_items)
        reason = f"Incomplete approved items remain on docket: {ids}."
    else:
        reason = f"All {len(docket.get('items', []))} approved docket item(s) verified/done."
    return {
        "passed": passed,
        "status": docket.get("status"),
        "open_items": open_items,
        "halted": halted,
        "halt_reason": halt_reason,
        "reason": reason,
    }


def _scan_workspace_stop_gate(
    eff_root: Path,
    allowed_list: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    try:
        raw_diff = _load_git_diff(eff_root, staged=False, include_untracked=True)
    except (RuntimeError, OSError):
        return [], []
    if not raw_diff.strip():
        return [], []

    parsed = parse_unified_diff(raw_diff)
    explicit_gov = any(is_governance_file(p) for p in allowed_list)
    filtered_entries: list[dict[str, Any]] = []
    changed_files: list[str] = []
    for f_entry in parsed["files"]:
        fpath = str(f_entry.get("path", ""))
        if not fpath or fpath == ".courtroom_data" or fpath.startswith(".courtroom_data/"):
            continue
        if not explicit_gov and is_governance_file(fpath):
            continue
        filtered_entries.append(f_entry)
        changed_files.append(fpath)

    if not changed_files:
        return [], []

    allowed_set = set(changed_files) | {"<diff>"}
    smells = [s for s in analyze_diff_smells(raw_diff, changed_files) if s["file"] in allowed_set]
    blocking_smells = [s for s in smells if s.get("severity") in ("critical", "high")]
    syntax_errors = check_python_syntax(filtered_entries, eff_root)
    return blocking_smells, syntax_errors


def _resolve_docket_and_root(
    docket_path: str | Path,
    payload_cwd: str | None,
    repo_root: str | Path | None,
) -> tuple[Path, Path]:
    d_path = Path(docket_path)
    if not d_path.is_absolute() and payload_cwd:
        cwd_path = Path(payload_cwd)
        if cwd_path.is_dir():
            d_path = cwd_path / d_path

    if repo_root is not None:
        eff_root = Path(repo_root)
    elif payload_cwd:
        eff_root = Path(payload_cwd)
    elif d_path.parent.name == ".courtroom_data":
        eff_root = d_path.parent.parent
    else:
        eff_root = Path.cwd()
    return d_path, eff_root


def run_stdlib_hook_check(
    event: str,
    docket_path: str | Path = ".courtroom_data/docket.json",
    file_path: str | None = None,
    command: str = "",
    stdin_payload: str | None = None,
    output_format: str = "raw",
    repo_root: str | Path | None = None,
) -> tuple[int, dict[str, Any]]:
    """Pure-stdlib lifecycle hook check supporting pre-edit, pre-bash, post-edit, and stop."""
    ctx = extract_hook_context(stdin_payload)
    d_path, eff_root = _resolve_docket_and_root(docket_path, ctx.get("cwd"), repo_root)

    if event == "stop":
        term_reason = str(ctx.get("termination_reason", ""))
        if ctx.get("continuation_active") or term_reason in (
            "USER_CANCELED",
            "ERROR",
            "MAX_INVOCATIONS",
            "MAX_FORCED_INVOCATIONS",
        ):
            return format_hook_output(
                event,
                0,
                {
                    "event": event,
                    "passed": True,
                    "bypassed": True,
                    "reason": "Allowing stop on continuation/terminal hook condition.",
                },
                output_format,
            )

        has_docket = d_path.is_file()
        docket_res: dict[str, Any] = {
            "passed": True,
            "status": "no_active_docket",
            "open_items": [],
            "halted": False,
            "halt_reason": None,
            "reason": "",
        }
        allowed_list: list[str] = []
        if has_docket:
            d_data = _load_docket_json(d_path)
            docket_res = _check_docket_completion_dict(d_data)
            allowed_list = list(d_data.get("allowed_files", []) or [])

        blocking_smells, syntax_errors = _scan_workspace_stop_gate(eff_root, allowed_list)
        passed = bool(docket_res["passed"]) and not blocking_smells and not syntax_errors

        reason_parts: list[str] = []
        if has_docket and not docket_res["passed"] and docket_res.get("reason"):
            reason_parts.append(str(docket_res["reason"]))
        if syntax_errors:
            reason_parts.append(
                "Python syntax error(s): "
                + "; ".join(f"{e['file']} ({e['error']})" for e in syntax_errors[:3])
            )
        if blocking_smells:
            reason_parts.append(
                "Blocking diff smell(s) detected: "
                + "; ".join(f"[{s['severity']}] {s['detail']}" for s in blocking_smells[:3])
            )
        combined_reason = " ".join(reason_parts) if reason_parts else str(docket_res.get("reason", ""))
        raw_code = 0 if passed else 2
        payload = {
            "event": event,
            **docket_res,
            "passed": passed,
            "reason": combined_reason,
            "smells": blocking_smells,
            "syntax_errors": syntax_errors,
        }
        return format_hook_output(event, raw_code, payload, output_format)

    if event == "pre-bash":
        eff_cmd = command or str(ctx.get("command", ""))
        d_data = _load_docket_json(d_path) if d_path.is_file() else None
        violations = check_shell_command(eff_cmd, docket=d_data, repo_root=eff_root)
        action = "block" if violations else "pass"
        raw_code = 2 if violations else 0
        payload = {
            "event": event,
            "action": action,
            "layer": "system_0_shell_guard",
            "violations": violations,
            "cost_usd": 0.0,
        }
        return format_hook_output(event, raw_code, payload, output_format)

    if event == "pre-edit":
        if not d_path.is_file():
            return format_hook_output(
                event,
                0,
                {"status": "no_active_docket", "action": "pass", "event": event},
                output_format,
            )
        d_data = _load_docket_json(d_path)
        if d_data.get("status") == "halted":
            reason = str(d_data.get("halt_reason") or "Docket halted by retry circuit breaker.")
            return format_hook_output(
                event,
                2,
                {
                    "event": event,
                    "action": "block",
                    "layer": "system_0_circuit_breaker",
                    "violations": [reason],
                    "cost_usd": 0.0,
                },
                output_format,
            )
        files = [file_path] if file_path else ctx["files"]
        norm_files = [normalize_rel_path(f, repo_root=eff_root) for f in files if f]
        violations = check_blast_radius_paths(
            d_data.get("allowed_files", []),
            d_data.get("forbidden_files", []),
            norm_files,
            repo_root=eff_root,
        )
        raw_code = 2 if violations else 0
        return format_hook_output(
            event,
            raw_code,
            {
                "event": event,
                "action": "block" if violations else "pass",
                "layer": "system_0_blast_radius",
                "violations": violations,
                "cost_usd": 0.0,
            },
            output_format,
        )

    if event == "post-edit":
        return format_hook_output(event, 0, {"event": event, "action": "pass"}, output_format)

    raise ValueError(f"Unsupported hook event '{event}'. Expected pre-edit, pre-bash, post-edit, or stop.")


def _yaml_quote(text: str) -> str:
    return json.dumps(str(text))


def _write_simple_contract_yaml(path: Path, data: dict[str, Any]) -> None:
    lines = [
        f"plan_id: {_yaml_quote(str(data['plan_id']))}",
        f"tier: {_yaml_quote(str(data['tier']))}",
        f"recommended_tier: {_yaml_quote(str(data['recommended_tier']))}",
        f"goal: {_yaml_quote(str(data['goal']))}",
    ]
    for key in ("allowed_files", "forbidden_files", "acceptance_criteria"):
        items = data.get(key, [])
        if not items:
            lines.append(f"{key}: []")
        else:
            lines.append(f"{key}:")
            for item in items:
                lines.append(f"  - {_yaml_quote(str(item))}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _stdlib_review_diff(
    repo_root: str | Path = ".",
    diff_file: str | Path | None = None,
    staged: bool = False,
    docket_path: str | Path | None = None,
    auto_docket: bool = True,
) -> dict[str, Any]:
    raw_diff = (
        Path(diff_file).read_text(encoding="utf-8")
        if diff_file is not None
        else _load_git_diff(repo_root, staged=staged, include_untracked=True)
    )
    parsed = parse_unified_diff(raw_diff)

    allowed_list: list[str] = []
    forbidden_list: list[str] = []
    has_blast_plan = False
    cand_docket: Path | None = None
    is_auto = False
    if docket_path is not None:
        p = Path(docket_path)
        cand_docket = p if p.is_file() else (Path(repo_root) / p if not p.is_absolute() and (Path(repo_root) / p).is_file() else None)
    elif auto_docket:
        p = Path(repo_root) / ".courtroom_data" / "docket.json"
        if p.is_file():
            cand_docket = p
            is_auto = True

    if cand_docket is not None:
        d_data = _load_docket_json(cand_docket)
        if (not is_auto) or d_data.get("status") == "active":
            allowed_list = list(d_data.get("allowed_files", []) or [])
            forbidden_list = list(d_data.get("forbidden_files", []) or [])
            has_blast_plan = True

    explicit_gov = any(is_governance_file(p) for p in allowed_list)
    filtered = [
        f
        for f in parsed["files"]
        if f["path"] != ".courtroom_data"
        and not f["path"].startswith(".courtroom_data/")
        and (explicit_gov or not is_governance_file(f["path"]))
    ]
    changed_files = sorted({f["path"] for f in filtered if f.get("path")})
    stats = {
        "files": filtered,
        "changed_files": changed_files,
        "total_added": sum(int(f["added"]) for f in filtered),
        "total_removed": sum(int(f["removed"]) for f in filtered),
        "total_diff_lines": sum(int(f["added"]) + int(f["removed"]) for f in filtered),
    }
    if not changed_files:
        return {
            "verdict": "pass",
            "layer": "system_0_empty_diff",
            "changed_files": [],
            "diff_stats": stats,
            "blast_radius_violations": [],
            "smells": [],
            "syntax_errors": [],
            "cost_usd": 0.0,
        }

    violations = (
        check_blast_radius_paths(allowed_list, forbidden_list, changed_files, repo_root=repo_root)
        if has_blast_plan
        else []
    )
    allowed_set = set(changed_files) | {"<diff>"}
    smells = [s for s in analyze_diff_smells(raw_diff, changed_files) if s["file"] in allowed_set]
    syntax_errors = check_python_syntax(filtered, repo_root)

    if violations:
        verdict, layer = "block", "system_0_blast_radius"
    elif syntax_errors:
        verdict, layer = "block", "system_0_syntax"
    elif any(s.get("severity") == "critical" for s in smells):
        verdict, layer = "block", "system_0_smells"
    elif any(s.get("severity") == "high" for s in smells):
        verdict, layer = "warn", "system_0_smells"
    else:
        verdict, layer = "pass", "system_0_clean"

    return {
        "verdict": verdict,
        "layer": layer,
        "changed_files": changed_files,
        "diff_stats": stats,
        "blast_radius_violations": violations,
        "smells": smells,
        "syntax_errors": syntax_errors,
        "cost_usd": 0.0,
    }


def _stdlib_lock(
    target_dir: str | Path,
    allowed_files: list[str],
    forbidden_files: list[str] | None = None,
    goal: str | None = None,
    criteria: list[str] | None = None,
    max_retries: int = 3,
) -> dict[str, Any]:
    root = Path(target_dir)
    norm_allowed = [normalize_glob_pattern(p) for p in allowed_files if p]
    norm_forbidden = [normalize_glob_pattern(p) for p in (forbidden_files or []) if p]
    eff_goal = (goal or f"Scoped edit: {', '.join(norm_allowed[:5])}").strip()
    crit_list = [str(c).strip() for c in (criteria or []) if str(c).strip()] or [eff_goal]

    combined = " ".join([eff_goal, *norm_allowed]).lower()
    sensitive = [tok for tok in _SENSITIVE_PATH_TOKENS if tok in combined]
    rec_tier = "tier_2_full_court" if sensitive else "tier_1_contract"

    contract_data = {
        "plan_id": "CONTRACT-001",
        "tier": "tier_1_contract",
        "recommended_tier": rec_tier,
        "goal": eff_goal,
        "allowed_files": norm_allowed,
        "forbidden_files": norm_forbidden,
        "acceptance_criteria": crit_list,
    }
    c_path = root / ".courtroom_data" / "contract.yaml"
    _write_simple_contract_yaml(c_path, contract_data)

    docket_payload = {
        "plan_id": "CONTRACT-001",
        "mode": "software",
        "goal": eff_goal,
        "status": "active",
        "allowed_files": norm_allowed,
        "forbidden_files": norm_forbidden,
        "items": [
            {
                "item_id": f"ITEM-{idx}",
                "title": crit[:120],
                "status": "pending",
                "summary": "",
                "evidence_ids": [],
                "retry_count": 0,
            }
            for idx, crit in enumerate(crit_list, start=1)
        ],
        "max_retries": int(max_retries),
        "consecutive_failures": 0,
        "halt_reason": None,
        "completed_summaries": [],
        "recent_events": [
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "action": "contract_created",
                "files": [],
                "result": "pass",
                "reason": f"Locked scope ({rec_tier}).",
            }
        ],
    }
    d_path = root / ".courtroom_data" / "docket.json"
    d_path.parent.mkdir(parents=True, exist_ok=True)
    d_path.write_text(json.dumps(docket_payload, indent=2) + "\n", encoding="utf-8")
    return {
        "locked": True,
        "contract_path": str(c_path),
        "docket_path": str(d_path),
        "recommended_tier": rec_tier,
        "allowed_files": norm_allowed,
        "forbidden_files": norm_forbidden,
    }


def _stdlib_unlock(target_dir: str | Path) -> dict[str, Any]:
    d_path = Path(target_dir) / ".courtroom_data" / "docket.json"
    if not d_path.is_file():
        return {"unlocked": True, "status": "no_active_docket", "docket_path": str(d_path)}
    d_data = _load_docket_json(d_path)
    d_data["status"] = "completed"
    d_data["halt_reason"] = None
    d_path.write_text(json.dumps(d_data, indent=2) + "\n", encoding="utf-8")
    return {"unlocked": True, "status": "completed", "docket_path": str(d_path)}


def guard_cli_main(argv: list[str] | None = None) -> int:
    """Zero-dependency CLI subcommands for plugin scripts and CI actions."""
    parser = argparse.ArgumentParser(prog="courtroom-guard", description="Pure-stdlib Courtroom guard CLI.")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_rd = sub.add_parser("review-diff", help="Run $0.00 System-0 diff smell, syntax, and blast-radius check.")
    p_rd.add_argument("--repo-root", default=".")
    p_rd.add_argument("--diff-file", default=None)
    p_rd.add_argument("--staged", action="store_true")
    p_rd.add_argument("--docket", default=None)
    p_rd.add_argument("--no-docket", dest="auto_docket", action="store_false", default=True)
    p_rd.add_argument("--fail-on-high", action="store_true")
    p_rd.add_argument("--json", action="store_true")

    p_lk = sub.add_parser("lock", help="Lock allowed/forbidden file boundaries for the active task.")
    p_lk.add_argument("files", nargs="+")
    p_lk.add_argument("--forbid", nargs="*", default=[])
    p_lk.add_argument("--goal", default=None)
    p_lk.add_argument("--criteria", nargs="*", default=None)
    p_lk.add_argument("--dir", default=".")
    p_lk.add_argument("--max-retries", type=int, default=3)
    p_lk.add_argument("--json", action="store_true")

    p_ul = sub.add_parser("unlock", help="Unlock and complete the active task docket.")
    p_ul.add_argument("--dir", default=".")
    p_ul.add_argument("--json", action="store_true")

    p_ex = sub.add_parser("extract-interfaces", help="Extract public Python/TS/JS interfaces for blind testing.")
    p_ex.add_argument("files", nargs="+")
    p_ex.add_argument("--repo-root", default=".")
    p_ex.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if args.subcmd == "review-diff":
        res = _stdlib_review_diff(
            repo_root=args.repo_root,
            diff_file=args.diff_file,
            staged=args.staged,
            docket_path=args.docket,
            auto_docket=args.auto_docket,
        )
        has_high = any(s.get("severity") == "high" for s in res.get("smells", []))
        failed = res["verdict"] == "block" or (args.fail_on_high and has_high)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(
                f"verdict={res['verdict']} layer={res['layer']} files={len(res['changed_files'])} "
                f"violations={len(res['blast_radius_violations'])} smells={len(res['smells'])} "
                f"syntax_errors={len(res['syntax_errors'])} cost=$0.0000"
            )
            for v in res["blast_radius_violations"]:
                print(f"  BLOCK: {v}")
            for se in res["syntax_errors"]:
                print(f"  SYNTAX: {se['file']} ({se['error']})")
            for sm in res["smells"]:
                print(f"  SMELL [{sm['severity']}]: {sm['detail']}")
        return 2 if failed else 0

    if args.subcmd == "lock":
        res = _stdlib_lock(
            target_dir=args.dir,
            allowed_files=args.files,
            forbidden_files=args.forbid,
            goal=args.goal,
            criteria=args.criteria,
            max_retries=args.max_retries,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.subcmd == "unlock":
        res = _stdlib_unlock(args.dir)
        print(json.dumps(res, indent=2))
        return 0

    root = Path(args.repo_root).resolve()
    interfaces: dict[str, str] = {}
    for raw_f in args.files:
        norm = normalize_rel_path(raw_f, repo_root=root)
        if _is_test_path(norm):
            print(
                f"Party B isolation violation: test file '{norm}' cannot be passed as an interface input.",
                file=sys.stderr,
            )
            return 2
        cand = (root / norm).resolve()
        cand.relative_to(root)
        interfaces[norm] = extract_public_interface(cand)

    if args.json:
        print(json.dumps({"implementation_isolated": True, "public_interfaces": interfaces}, indent=2))
    else:
        for fname, iface in interfaces.items():
            print(f"=== {fname} ===\n{iface}")
    return 0
