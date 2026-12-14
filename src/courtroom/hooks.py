"""Automatic lifecycle hook installers and runners for Claude Code, Cursor, Codex, and Antigravity."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from courtroom.docket import check_checkpoint
from courtroom.guard_core import format_hook_output, run_stdlib_hook_check
from courtroom.jury import JuryClient


def resolve_courtroom_cmd(explicit_cmd: str | None = None) -> str:
    """Return a working courtroom CLI invocation without assuming a local clone."""
    if explicit_cmd and explicit_cmd.strip():
        return explicit_cmd.strip()
    if shutil.which("courtroom"):
        return "courtroom"
    if shutil.which("uvx"):
        return "uvx --from agent-courtroom courtroom"
    return f'"{sys.executable}" -m courtroom.cli'


def _load_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def _write_json_dict(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _install_claude_hooks(root: Path, docket_path: str, cmd: str) -> Path:
    settings_path = root / ".claude" / "settings.json"
    data = _load_json_dict(settings_path)
    hooks = data.setdefault("hooks", {})

    pre_edit_cmd = f"{cmd} hook-check --event pre-edit --format claude-code --stdin --docket {docket_path}"
    pre_bash_cmd = f"{cmd} hook-check --event pre-bash --format claude-code --stdin --docket {docket_path}"
    stop_cmd = f"{cmd} hook-check --event stop --format claude-code --stdin --docket {docket_path}"

    pre_list = list(hooks.get("PreToolUse", []))
    if not any("courtroom" in json.dumps(entry) and "pre-edit" in json.dumps(entry) for entry in pre_list):
        pre_list.append(
            {
                "matcher": "Edit|Write|MultiEdit",
                "hooks": [{"type": "command", "command": pre_edit_cmd}],
            }
        )
    if not any("courtroom" in json.dumps(entry) and "pre-bash" in json.dumps(entry) for entry in pre_list):
        pre_list.append(
            {
                "matcher": "Bash",
                "hooks": [{"type": "command", "command": pre_bash_cmd}],
            }
        )
    hooks["PreToolUse"] = pre_list

    stop_list = list(hooks.get("Stop", []))
    if not any("courtroom" in json.dumps(entry) and "stop" in json.dumps(entry) for entry in stop_list):
        stop_list.append({"hooks": [{"type": "command", "command": stop_cmd}]})
    hooks["Stop"] = stop_list

    _write_json_dict(settings_path, data)
    return settings_path


def _install_cursor_hooks(root: Path, docket_path: str, cmd: str) -> Path:
    hooks_path = root / ".cursor" / "hooks.json"
    data = _load_json_dict(hooks_path)
    data.setdefault("version", 1)
    hooks = data.setdefault("hooks", {})

    pre_edit_cmd = f"{cmd} hook-check --event pre-edit --format cursor --stdin --docket {docket_path}"
    pre_bash_cmd = f"{cmd} hook-check --event pre-bash --format cursor --stdin --docket {docket_path}"
    stop_cmd = f"{cmd} hook-check --event stop --format cursor --stdin --docket {docket_path}"

    pre_list = list(hooks.get("preToolUse", []))
    if not any("courtroom" in json.dumps(entry) and "pre-edit" in json.dumps(entry) for entry in pre_list):
        pre_list.append(
            {
                "command": pre_edit_cmd,
                "matcher": "Write|StrReplace|Delete",
                "failClosed": True,
            }
        )
    hooks["preToolUse"] = pre_list

    shell_list = list(hooks.get("beforeShellExecution", []))
    if not any("courtroom" in json.dumps(entry) and "pre-bash" in json.dumps(entry) for entry in shell_list):
        shell_list.append({"command": pre_bash_cmd})
    hooks["beforeShellExecution"] = shell_list

    stop_list = list(hooks.get("stop", []))
    if not any("courtroom" in json.dumps(entry) and "stop" in json.dumps(entry) for entry in stop_list):
        stop_list.append({"command": stop_cmd})
    hooks["stop"] = stop_list

    for legacy_key in ("beforeFileEdit", "onStop"):
        if legacy_key in hooks and isinstance(hooks[legacy_key], list):
            kept = [entry for entry in hooks[legacy_key] if "courtroom" not in json.dumps(entry)]
            if kept:
                hooks[legacy_key] = kept
            else:
                del hooks[legacy_key]

    _write_json_dict(hooks_path, data)
    return hooks_path


def _install_antigravity_hooks(root: Path, docket_path: str, cmd: str) -> Path:
    hooks_path = root / ".agents" / "hooks.json"
    data = _load_json_dict(hooks_path)
    pre_edit_cmd = f"{cmd} hook-check --event pre-edit --format antigravity --stdin --docket {docket_path}"
    pre_bash_cmd = f"{cmd} hook-check --event pre-bash --format antigravity --stdin --docket {docket_path}"
    stop_cmd = f"{cmd} hook-check --event stop --format antigravity --stdin --docket {docket_path}"
    data["courtroom-guard"] = {
        "PreToolUse": [
            {
                "matcher": "edit_file|write_file|replace_file_content|multi_replace_file_content|write_to_file",
                "hooks": [{"type": "command", "command": pre_edit_cmd, "timeout": 10}],
            },
            {
                "matcher": "run_command",
                "hooks": [{"type": "command", "command": pre_bash_cmd, "timeout": 10}],
            },
        ],
        "Stop": [
            {
                "type": "command",
                "command": stop_cmd,
                "timeout": 10,
            }
        ],
    }
    _write_json_dict(hooks_path, data)
    return hooks_path


def install_hooks(
    target_dir: str | Path,
    agent: str = "all",
    docket_path: str = ".courtroom_data/docket.json",
    courtroom_cmd: str | None = None,
) -> dict[str, Any]:
    """Install idempotent Courtroom anti-drift hooks for Claude Code, Cursor, and/or Antigravity."""
    valid = ("claude-code", "cursor", "antigravity", "all")
    if agent not in valid:
        raise ValueError(f"Unsupported agent '{agent}'. Expected one of {valid}.")

    cmd = resolve_courtroom_cmd(courtroom_cmd)
    root = Path(target_dir)
    agents = ["claude-code", "cursor", "antigravity"] if agent == "all" else [agent]
    files: list[str] = []

    for name in agents:
        if name == "claude-code":
            files.append(str(_install_claude_hooks(root, docket_path, cmd)))
        elif name == "cursor":
            files.append(str(_install_cursor_hooks(root, docket_path, cmd)))
        elif name == "antigravity":
            files.append(str(_install_antigravity_hooks(root, docket_path, cmd)))

    return {"installed_agents": agents, "command": cmd, "files": files}


def run_hook_check(
    event: str,
    docket_path: str | Path,
    file_path: str | None = None,
    action_summary: str = "",
    stdin_payload: str | None = None,
    law_dir: str | Path | None = None,
    jury_backend: str = "none",
    output_format: str = "raw",
    repo_root: str | Path | None = None,
    command: str = "",
) -> tuple[int, dict[str, Any]]:
    """Execute a hook check for pre-edit, pre-bash, post-edit, or stop events."""
    if event in ("pre-bash", "stop"):
        return run_stdlib_hook_check(
            event=event,
            docket_path=docket_path,
            file_path=file_path,
            command=command,
            stdin_payload=stdin_payload,
            output_format=output_format,
            repo_root=repo_root,
        )

    from courtroom.guard_core import _resolve_docket_and_root, extract_hook_context

    ctx = extract_hook_context(stdin_payload)
    d_path, eff_root = _resolve_docket_and_root(docket_path, ctx.get("cwd"), repo_root)

    if not d_path.is_file():
        return format_hook_output(
            event,
            0,
            {"status": "no_active_docket", "action": "pass", "event": event},
            output_format,
        )

    l_path: str | Path | None = law_dir
    if law_dir is not None and ctx.get("cwd"):
        lp = Path(law_dir)
        if not lp.is_absolute():
            cand_l = Path(str(ctx["cwd"])) / lp
            if cand_l.is_dir():
                l_path = cand_l

    files = [file_path] if file_path else ctx["files"]
    if event == "pre-edit":
        res = check_checkpoint(
            d_path,
            changed_files=files,
            action_summary=action_summary or "pre-edit hook",
            law_dir=l_path,
            jury=None,
            repo_root=eff_root,
        )
        raw_code = 2 if res["action"] in ("block", "escalate_judge") else 0
        return format_hook_output(event, raw_code, {"event": event, **res}, output_format)

    if event == "post-edit":
        jury = None if jury_backend == "none" else JuryClient(backend=jury_backend)
        res = check_checkpoint(
            d_path,
            changed_files=files,
            action_summary=action_summary or "post-edit hook",
            law_dir=l_path,
            jury=jury,
            repo_root=eff_root,
        )
        raw_code = 2 if res["action"] in ("block", "escalate_judge") else 0
        return format_hook_output(event, raw_code, {"event": event, **res}, output_format)

    raise ValueError(f"Unsupported hook event '{event}'. Expected pre-edit, pre-bash, post-edit, or stop.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install Courtroom anti-drift hooks for AI coding agents.")
    parser.add_argument("--dir", default=".", help="Target repository directory.")
    parser.add_argument(
        "--agent",
        default="all",
        choices=["claude-code", "cursor", "antigravity", "all"],
        help="Agent platform to configure.",
    )
    parser.add_argument("--docket", default=".courtroom_data/docket.json", help="Path to active docket.")
    parser.add_argument(
        "--cmd",
        default=None,
        help="Courtroom CLI executable prefix (auto-detects courtroom / uvx / python when omitted).",
    )
    args = parser.parse_args(argv)

    res = install_hooks(
        target_dir=args.dir,
        agent=args.agent,
        docket_path=args.docket,
        courtroom_cmd=args.cmd,
    )
    print(json.dumps(res, indent=2))
    return 0


def hook_check_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Courtroom lifecycle hook check.")
    parser.add_argument("--event", required=True, choices=["pre-edit", "pre-bash", "post-edit", "stop"])
    parser.add_argument("--docket", default=".courtroom_data/docket.json")
    parser.add_argument("--file", default=None, help="Target file path being edited.")
    parser.add_argument("--command", default="", help="Shell command for pre-bash checks.")
    parser.add_argument("--action", default="", help="Optional action summary.")
    parser.add_argument("--law-dir", default=None)
    parser.add_argument("--repo-root", default=None)
    parser.add_argument("--jury-provider", default="none", choices=["none", "auto", "mock", "host", "llm", "jev"])
    parser.add_argument(
        "--format",
        dest="output_format",
        default="raw",
        choices=["raw", "antigravity", "claude-code", "codex", "cursor"],
        help="Hook stdout/exit protocol format.",
    )
    parser.add_argument(
        "--stdin",
        dest="read_stdin",
        action="store_true",
        help="Read JSON hook payload from stdin (enabled in installed hooks).",
    )
    args = parser.parse_args(argv)

    stdin_text = sys.stdin.read() if args.read_stdin else None
    code, payload = run_hook_check(
        event=args.event,
        docket_path=args.docket,
        file_path=args.file,
        action_summary=args.action,
        stdin_payload=stdin_text,
        law_dir=args.law_dir,
        jury_backend=args.jury_provider,
        output_format=args.output_format,
        repo_root=args.repo_root,
        command=args.command,
    )
    if code != 0:
        from courtroom.guard_core import _primary_block_reason

        msg = _primary_block_reason(payload, "Blocked by Courtroom guardrail.")
        print(f"Courtroom [{args.event}]: {msg}", file=sys.stderr)
    print(json.dumps(payload, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
