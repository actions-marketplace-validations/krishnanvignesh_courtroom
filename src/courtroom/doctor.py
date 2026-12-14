"""Workspace diagnostics and synthetic hook/path self-test (`courtroom doctor`)."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from courtroom.docket import save_docket
from courtroom.doc_check import run_doc_check
from courtroom.hooks import run_hook_check
from courtroom.jury import detect_jury_backend
from courtroom.opus_client import auto_detect_provider_and_models
from courtroom.paths import normalize_rel_path


def _extract_hook_commands(obj: Any) -> list[str]:
    cmds: list[str] = []
    if isinstance(obj, dict):
        if isinstance(obj.get("command"), str):
            cmds.append(obj["command"])
        for val in obj.values():
            cmds.extend(_extract_hook_commands(val))
    elif isinstance(obj, list):
        for item in obj:
            cmds.extend(_extract_hook_commands(item))
    return cmds


def _check_hook_binaries(cfg: Any, path: Path, warnings: list[str]) -> None:
    seen: set[str] = set()
    for cmd in _extract_hook_commands(cfg):
        if "courtroom" not in cmd:
            continue
        first = cmd.strip().split()[0].strip('"').strip("'")
        if first in seen:
            continue
        seen.add(first)
        if first in ("courtroom", "courtroom.exe") and shutil.which("courtroom") is None:
            warnings.append(
                f"Hook in {path} invokes bare '{first}' which is not on PATH; "
                "install globally (`uv tool install agent-courtroom`) or re-run `courtroom setup`."
            )
        elif first in ("uvx", "uvx.exe") and shutil.which("uvx") is None:
            warnings.append(
                f"Hook in {path} invokes '{first}' which is not on PATH; "
                "install `uv` or re-run `courtroom setup`."
            )


def _check_installed_hooks(root: Path) -> tuple[dict[str, Any], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    found: dict[str, Any] = {}

    agy_new = root / ".agents" / "hooks.json"
    agy_legacy = root / ".gemini" / "hooks" / "courtroom-guard.json"
    if agy_legacy.is_file():
        warnings.append(
            "Legacy broken Antigravity hook '.gemini/hooks/courtroom-guard.json' found; "
            "re-run `courtroom install-hooks --agent antigravity` to migrate to '.agents/hooks.json'."
        )
    if agy_new.is_file():
        try:
            cfg = json.loads(agy_new.read_text(encoding="utf-8"))
            guard = cfg.get("courtroom-guard")
            valid = (
                isinstance(guard, dict)
                and isinstance(guard.get("PreToolUse"), list)
                and isinstance(guard.get("Stop"), list)
            )
            found["antigravity"] = {"path": str(agy_new), "valid_schema": valid}
            if not valid:
                errors.append(f"Invalid Antigravity hook schema in {agy_new}")
            else:
                _check_hook_binaries(guard, agy_new, warnings)
        except json.JSONDecodeError as exc:
            errors.append(f"Corrupt JSON in {agy_new}: {exc}")

    claude_path = root / ".claude" / "settings.json"
    if claude_path.is_file():
        try:
            cfg = json.loads(claude_path.read_text(encoding="utf-8"))
            hooks = cfg.get("hooks") or {}
            found["claude-code"] = {
                "path": str(claude_path),
                "has_pre_tool_use": bool(hooks.get("PreToolUse")),
                "has_stop": bool(hooks.get("Stop")),
            }
            _check_hook_binaries(hooks, claude_path, warnings)
        except json.JSONDecodeError as exc:
            errors.append(f"Corrupt JSON in {claude_path}: {exc}")

    cursor_path = root / ".cursor" / "hooks.json"
    if cursor_path.is_file():
        try:
            cfg = json.loads(cursor_path.read_text(encoding="utf-8"))
            hooks = cfg.get("hooks") or {}
            found["cursor"] = {
                "path": str(cursor_path),
                "has_pre_tool_use": bool(hooks.get("preToolUse")),
                "has_before_shell_execution": bool(hooks.get("beforeShellExecution")),
                "has_stop": bool(hooks.get("stop")),
            }
            _check_hook_binaries(hooks, cursor_path, warnings)
            if any(
                isinstance(hooks.get(k), list) and "courtroom" in json.dumps(hooks[k])
                for k in ("beforeFileEdit", "onStop")
            ):
                warnings.append(
                    f"Legacy Cursor hook keys (`beforeFileEdit`/`onStop`) found in {cursor_path}; "
                    "re-run `courtroom install-hooks --agent cursor` to migrate to `preToolUse`/`stop`."
                )
        except json.JSONDecodeError as exc:
            errors.append(f"Corrupt JSON in {cursor_path}: {exc}")

    return found, errors, warnings


def _run_synthetic_self_test() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        docket_file = ws / ".courtroom_data" / "docket.json"
        save_docket(
            docket_file,
            {
                "plan_id": "PLAN-SELFTEST",
                "mode": "software",
                "goal": "Doctor self test",
                "status": "active",
                "allowed_files": ["src/app.py", ".gitignore"],
                "forbidden_files": ["src/billing/**"],
                "items": [
                    {
                        "item_id": "ITEM-1",
                        "title": "Check hook path relativization",
                        "status": "pending",
                        "summary": "",
                        "evidence_ids": [],
                        "retry_count": 0,
                    }
                ],
                "max_retries": 3,
                "consecutive_failures": 0,
                "halt_reason": None,
                "completed_summaries": [],
                "recent_events": [],
            },
        )

        dot_ok = normalize_rel_path("./.gitignore") == ".gitignore"
        abs_allowed = str((ws / "src" / "app.py").resolve())
        agy_allow_payload = json.dumps(
            {
                "cwd": str(ws),
                "toolCall": {"name": "edit_file", "args": {"Path": abs_allowed}},
            }
        )
        c_allow, p_allow = run_hook_check(
            "pre-edit",
            str(docket_file),
            stdin_payload=agy_allow_payload,
            output_format="antigravity",
        )
        abs_forb = str((ws / "src" / "billing" / "charge.py").resolve())
        agy_deny_payload = json.dumps(
            {
                "cwd": str(ws),
                "toolCall": {"name": "edit_file", "args": {"Path": abs_forb}},
            }
        )
        c_deny, p_deny = run_hook_check(
            "pre-edit",
            str(docket_file),
            stdin_payload=agy_deny_payload,
            output_format="antigravity",
        )
        agy_stop_cont = json.dumps({"cwd": str(ws), "continuationActive": True})
        c_stop, p_stop = run_hook_check(
            "stop",
            str(docket_file),
            stdin_payload=agy_stop_cont,
            output_format="antigravity",
        )

        c_bash, p_bash = run_hook_check(
            "pre-bash",
            str(docket_file),
            command="git commit --no-verify -m 'bypass'",
            output_format="raw",
            repo_root=ws,
        )

        stop_smell_ok = True
        if shutil.which("git"):
            git_ws = ws / "git_smell_ws"
            git_ws.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", "-q"], cwd=str(git_ws), check=False)
            (git_ws / "tests").mkdir(parents=True, exist_ok=True)
            (git_ws / "tests" / "app.test.ts").write_text(
                "it.skip('broken', () => { expect(1).toBe(1); });\n",
                encoding="utf-8",
            )
            c_smell, p_smell = run_hook_check(
                "stop",
                str(git_ws / ".courtroom_data" / "docket.json"),
                output_format="raw",
                repo_root=git_ws,
            )
            stop_smell_ok = c_smell == 2 and p_smell.get("passed") is False

        passed = (
            dot_ok
            and c_allow == 0
            and p_allow.get("decision") == "allow"
            and c_deny == 0
            and p_deny.get("decision") == "deny"
            and c_stop == 0
            and p_stop == {}
            and c_bash == 2
            and p_bash.get("action") == "block"
            and stop_smell_ok
        )
        return {
            "passed": passed,
            "dotfile_preserved": dot_ok,
            "antigravity_abs_allow": p_allow,
            "antigravity_abs_deny": p_deny,
            "antigravity_stop_continuation": p_stop,
            "pre_bash_no_verify_blocked": p_bash.get("action") == "block",
            "stop_always_on_smell_blocked": stop_smell_ok,
        }


def run_doctor(
    repo_root: str | Path = ".",
    skill_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run health diagnostics on Courtroom installation, hooks, skills, and providers."""
    root = Path(repo_root).resolve()
    errors: list[str] = []
    warnings: list[str] = []

    py_ok = sys.version_info >= (3, 11)
    if not py_ok:
        errors.append(f"Python 3.11+ required, found {sys.version.split()[0]}.")

    provider_info = auto_detect_provider_and_models()
    jury_backend, jury_cfg = detect_jury_backend("auto")
    hooks_info, hook_errs, hook_warns = _check_installed_hooks(root)
    errors.extend(hook_errs)
    warnings.extend(hook_warns)

    candidate_skills = [
        Path(skill_path) if skill_path else None,
        root / ".agents" / "skills" / "courtroom" / "SKILL.md",
        root / ".claude" / "skills" / "courtroom" / "SKILL.md",
        root / "SKILL.md",
        root / "skills" / "courtroom" / "SKILL.md",
    ]
    found_skill = next((p for p in candidate_skills if p is not None and p.is_file()), None)
    law_dir = (root / "law") if (root / "law").is_dir() else None
    doc_status: dict[str, Any] | None = None
    if found_skill is not None:
        doc_status = run_doc_check(found_skill, law_dir=law_dir, require_rendered=False)
        if not doc_status["passed"]:
            errors.extend(doc_status["errors"])

    self_test = _run_synthetic_self_test()
    if not self_test["passed"]:
        errors.append("Synthetic Antigravity/dotfile/bash/stop hook self-test failed.")

    return {
        "ok": len(errors) == 0,
        "repo_root": str(root),
        "python": sys.version.split()[0],
        "provider_detection": provider_info,
        "jury_detection": {"backend": jury_backend, "config": jury_cfg},
        "hooks": hooks_info,
        "skill_path": str(found_skill) if found_skill else None,
        "doc_check": doc_status,
        "self_test": self_test,
        "warnings": warnings,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnose Courtroom hooks, skills, providers, and paths.")
    parser.add_argument("--dir", default=".", help="Workspace root directory.")
    parser.add_argument("--skill", default=None, help="Optional SKILL.md path to check.")
    args = parser.parse_args(argv)

    res = run_doctor(repo_root=args.dir, skill_path=args.skill)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
