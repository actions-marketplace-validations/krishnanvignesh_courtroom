"""One-command workspace setup and scoped lock/unlock helpers (`courtroom setup`, `lock`, `unlock`)."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from courtroom.contract import create_contract
from courtroom.docket import load_docket, save_docket
from courtroom.doctor import run_doctor
from courtroom.hooks import install_hooks, resolve_courtroom_cmd


def _find_repo_skills_dir() -> Path:
    here = Path(__file__).resolve()
    bundled = here.parent / "_skills"
    if bundled.is_dir():
        return bundled
    for parent in here.parents:
        candidate = parent / "skills" / "courtroom"
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("Could not locate skills/courtroom directory.")


def _load_skill_template(skills_dir: Path, preset: str | None = None) -> str:
    if preset:
        preset_tmpl = skills_dir / "templates" / f"{preset}.SKILL.md"
        if preset_tmpl.is_file():
            return preset_tmpl.read_text(encoding="utf-8")
    generic_tmpl = skills_dir / "templates" / "generic.SKILL.md"
    if generic_tmpl.is_file():
        return generic_tmpl.read_text(encoding="utf-8")
    return (skills_dir / "SKILL.md").read_text(encoding="utf-8")


def render_skill_text(template_text: str, values: dict[str, str]) -> str:
    """Substitute {{PLACEHOLDER}} keys in SKILL.md template."""
    rendered = template_text
    for key, val in values.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", val)
    return rendered


def _detect_agents(root: Path, requested: str) -> list[str]:
    if requested == "all":
        return ["claude-code", "cursor", "antigravity"]
    if requested in ("claude-code", "cursor", "antigravity"):
        return [requested]
    if requested != "auto":
        raise ValueError(f"Unsupported agent '{requested}'.")

    detected: list[str] = []
    if (root / ".claude").is_dir():
        detected.append("claude-code")
    if (root / ".cursor").is_dir():
        detected.append("cursor")
    if (root / ".agents").is_dir():
        detected.append("antigravity")
    return detected or ["claude-code", "cursor", "antigravity"]


def _ensure_gitignore(root: Path) -> bool:
    gi_path = root / ".gitignore"
    if not gi_path.is_file() and not (root / ".git").exists():
        return False
    existing = gi_path.read_text(encoding="utf-8") if gi_path.is_file() else ""
    lines = {ln.strip() for ln in existing.splitlines()}
    if ".courtroom_data/" in lines or ".courtroom_data" in lines:
        return False
    prefix = existing.rstrip("\n")
    addition = ".courtroom_data/\n" if not prefix else f"{prefix}\n\n# Courtroom local harness state\n.courtroom_data/\n"
    gi_path.write_text(addition, encoding="utf-8")
    return True


def _format_cursor_mdc(rendered_skill: str) -> str:
    if rendered_skill.startswith("---\n"):
        end_idx = rendered_skill.find("\n---\n", 4)
        if end_idx != -1:
            fm = rendered_skill[4:end_idx]
            body = rendered_skill[end_idx + 5 :]
            if "alwaysApply:" not in fm:
                fm = f"{fm}\nalwaysApply: false"
            return f"---\n{fm}\n---\n{body}"
    return rendered_skill


def _build_zero_clone_mcp_entry(mcp_profile: str) -> tuple[str, list[str]]:
    if shutil.which("courtroom"):
        cmd = "courtroom"
        args = ["mcp"]
    else:
        cmd = "uvx"
        args = ["--from", "agent-courtroom", "courtroom", "mcp"]
    if mcp_profile == "minimal":
        args.extend(["--profile", "minimal"])
    return cmd, args


def setup_workspace(
    target_dir: str | Path = ".",
    agent: str = "auto",
    preset: str = "software-default",
    with_mcp: bool = False,
    mcp_profile: str = "minimal",
    courtroom_cmd: str | None = None,
) -> dict[str, Any]:
    """Configure hooks, skills, .gitignore, and optional zero-clone MCP for a project."""
    root = Path(target_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    agents = _detect_agents(root, agent)
    resolved_cmd = resolve_courtroom_cmd(courtroom_cmd)

    hook_files: list[str] = []
    for ag in agents:
        res = install_hooks(root, agent=ag, courtroom_cmd=resolved_cmd)
        hook_files.extend(res["files"])

    skills_dir = _find_repo_skills_dir()
    preset_file = skills_dir / "presets" / f"{preset}.json"
    if not preset_file.is_file():
        raise FileNotFoundError(f"Preset not found: {preset_file}")
    preset_data = json.loads(preset_file.read_text(encoding="utf-8"))
    rendered = render_skill_text(_load_skill_template(skills_dir, preset), preset_data)

    skill_files: list[str] = []
    for ag in agents:
        if ag == "claude-code":
            out_p = root / ".claude" / "skills" / "courtroom" / "SKILL.md"
            text = rendered
        elif ag == "cursor":
            out_p = root / ".cursor" / "rules" / "courtroom.mdc"
            text = _format_cursor_mdc(rendered)
        else:
            out_p = root / ".agents" / "skills" / "courtroom" / "SKILL.md"
            text = rendered
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text, encoding="utf-8")
        skill_files.append(str(out_p))

    gitignore_updated = _ensure_gitignore(root)

    mcp_files: list[str] = []
    mcp_snippet: dict[str, Any] | None = None
    claude_mcp_command: str | None = None
    if with_mcp:
        mcp_cmd, mcp_args = _build_zero_clone_mcp_entry(mcp_profile)
        mcp_snippet = {"mcpServers": {"courtroom": {"command": mcp_cmd, "args": mcp_args}}}
        claude_mcp_command = f"claude mcp add courtroom -- {mcp_cmd} {' '.join(mcp_args)}"
        if "cursor" in agents:
            cursor_mcp = root / ".cursor" / "mcp.json"
            existing: dict[str, Any] = {}
            if cursor_mcp.is_file():
                raw = cursor_mcp.read_text(encoding="utf-8").strip()
                if raw:
                    existing = json.loads(raw)
            servers = existing.setdefault("mcpServers", {})
            servers["courtroom"] = {"command": mcp_cmd, "args": mcp_args}
            cursor_mcp.parent.mkdir(parents=True, exist_ok=True)
            cursor_mcp.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
            mcp_files.append(str(cursor_mcp))

    doc = run_doctor(root)
    return {
        "ok": doc["ok"],
        "repo_root": str(root),
        "agents": agents,
        "preset": preset,
        "hook_command": resolved_cmd,
        "hook_files": hook_files,
        "skill_files": skill_files,
        "gitignore_updated": gitignore_updated,
        "mcp_files": mcp_files,
        "mcp_snippet": mcp_snippet,
        "claude_mcp_command": claude_mcp_command,
        "doctor": doc,
    }


def lock_scope(
    target_dir: str | Path,
    allowed_files: list[str],
    forbidden_files: list[str] | None = None,
    goal: str | None = None,
    criteria: list[str] | None = None,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Create a Task Docket and Tier-1 contract locking edits to allowed_files."""
    root = Path(target_dir).resolve()
    eff_goal = (goal or f"Scoped edit: {', '.join(allowed_files[:5])}").strip()
    res = create_contract(
        goal=eff_goal,
        allowed_files=allowed_files,
        forbidden_files=forbidden_files,
        criteria=criteria,
        contract_path=root / ".courtroom_data" / "contract.yaml",
        docket_path=root / ".courtroom_data" / "docket.json",
        max_retries=max_retries,
    )
    return {
        "locked": True,
        "contract_path": res["contract_path"],
        "docket_path": res["docket_path"],
        "recommended_tier": res["recommended_tier"],
        "advisories": res["advisories"],
        "allowed_files": res["contract"]["allowed_files"],
        "forbidden_files": res["contract"]["forbidden_files"],
    }


def unlock_scope(target_dir: str | Path = ".") -> dict[str, Any]:
    """Mark the active Task Docket completed so file locks lift cleanly."""
    root = Path(target_dir).resolve()
    d_path = root / ".courtroom_data" / "docket.json"
    if not d_path.is_file():
        return {"unlocked": True, "status": "no_active_docket", "docket_path": str(d_path)}
    d_data = load_docket(d_path)
    d_data["status"] = "completed"
    d_data["halt_reason"] = None
    save_docket(d_path, d_data)
    return {"unlocked": True, "status": "completed", "docket_path": str(d_path)}


def setup_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="One-command Courtroom setup for AI coding agents.")
    parser.add_argument("--dir", default=".", help="Target project root directory.")
    parser.add_argument(
        "--agent",
        default="auto",
        choices=["auto", "claude-code", "cursor", "antigravity", "all"],
        help="Agent platform(s) to configure (default: auto-detect or all).",
    )
    parser.add_argument(
        "--preset",
        default="software-default",
        choices=["software-default", "arch-default", "boe-pipeline", "react-frontend"],
        help="Domain preset for rendered skill/rule files.",
    )
    parser.add_argument("--with-mcp", action="store_true", help="Also configure zero-clone MCP server.")
    parser.add_argument(
        "--mcp-profile",
        default="minimal",
        choices=["minimal", "full"],
        help="MCP toolset when --with-mcp is passed (default: minimal 3-tool core).",
    )
    parser.add_argument("--cmd", default=None, help="Explicit courtroom executable prefix override.")
    parser.add_argument("--json", action="store_true", help="Print JSON summary.")
    args = parser.parse_args(argv)

    res = setup_workspace(
        target_dir=args.dir,
        agent=args.agent,
        preset=args.preset,
        with_mcp=args.with_mcp,
        mcp_profile=args.mcp_profile,
        courtroom_cmd=args.cmd,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Courtroom setup complete for {', '.join(res['agents'])} (preset={res['preset']})")
        print(f"  Hook command: {res['hook_command']}")
        for p in res["hook_files"]:
            print(f"  Hook config:  {p}")
        for p in res["skill_files"]:
            print(f"  Skill/rule:   {p}")
        if res["gitignore_updated"]:
            print("  .gitignore:   added .courtroom_data/")
        for p in res["mcp_files"]:
            print(f"  MCP config:   {p}")
        if res["claude_mcp_command"] and "claude-code" in res["agents"]:
            print(f"  Claude MCP:   {res['claude_mcp_command']}")
        if res["doctor"]["warnings"]:
            for w in res["doctor"]["warnings"]:
                print(f"  WARNING: {w}")
        print(f"  Doctor:       {'OK' if res['ok'] else 'ERRORS FOUND'}")
    return 0 if res["ok"] else 1


def lock_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lock task file boundaries (.courtroom_data/docket.json).")
    parser.add_argument("files", nargs="+", help="Allowed file paths or glob patterns.")
    parser.add_argument("--forbid", nargs="*", default=[], help="Forbidden file paths or glob patterns.")
    parser.add_argument("--goal", default=None, help="Task goal description.")
    parser.add_argument("--criteria", nargs="*", default=None, help="Acceptance criteria checklist.")
    parser.add_argument("--dir", default=".", help="Target repository directory.")
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    res = lock_scope(
        target_dir=args.dir,
        allowed_files=args.files,
        forbidden_files=args.forbid,
        goal=args.goal,
        criteria=args.criteria,
        max_retries=args.max_retries,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Locked scope ({res['recommended_tier']}): allowed={res['allowed_files']}")
        if res["forbidden_files"]:
            print(f"  Forbidden: {res['forbidden_files']}")
        for adv in res["advisories"]:
            print(f"  Advisory:  {adv}")
    return 0


def unlock_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unlock active Courtroom file boundaries.")
    parser.add_argument("--dir", default=".", help="Target repository directory.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    res = unlock_scope(args.dir)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Courtroom scope unlocked (status={res['status']}).")
    return 0
