"""Tests for v0.4.0 multi-agent plugins, stdlib hooks, shell guard, setup CLI, MCP profile, and PR action."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import courtroom
from courtroom.cli import main as cli_main
from courtroom.doctor import run_doctor
from courtroom.guard_core import analyze_diff_smells, check_shell_command
from courtroom.hooks import install_hooks, resolve_courtroom_cmd
from courtroom.mcp_server import MINIMAL_TOOL_NAMES, handle_request

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOK_SCRIPT = REPO_ROOT / "hooks" / "courtroom_hook.py"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _run_stdlib_hook(
    args: list[str],
    *,
    cwd: Path | None = None,
    stdin_data: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-S", str(HOOK_SCRIPT), *args],
        cwd=str(cwd or REPO_ROOT),
        input=stdin_data,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )


def test_native_plugin_manifests_skills_and_hook_configs_valid() -> None:
    ver = courtroom.__version__
    assert ver == "0.4.0"

    # Never ship root plugin.json (would shadow Codex .codex-plugin/plugin.json and disable hooks)
    assert not (REPO_ROOT / "plugin.json").exists()
    assert (REPO_ROOT / "assets" / "logo.svg").is_file()

    # Claude Code
    cc_plugin = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert cc_plugin["name"] == "courtroom"
    assert cc_plugin["version"] == ver
    assert "hooks" not in cc_plugin  # Claude Code v2.1+ auto-loads hooks/hooks.json

    cc_mkt = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert cc_mkt["plugins"][0]["name"] == "courtroom"
    assert cc_mkt["plugins"][0]["version"] == ver

    # Codex
    cx_plugin = json.loads((REPO_ROOT / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert cx_plugin["name"] == "courtroom"
    assert cx_plugin["version"] == ver
    assert (REPO_ROOT / cx_plugin["hooks"]).is_file()
    assert (REPO_ROOT / cx_plugin["interface"]["logo"]).is_file()

    cx_mkt = json.loads((REPO_ROOT / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
    assert cx_mkt["plugins"][0]["name"] == "courtroom"

    # Cursor
    cur_plugin = json.loads((REPO_ROOT / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert cur_plugin["name"] == "courtroom"
    assert cur_plugin["version"] == ver
    assert (REPO_ROOT / cur_plugin["hooks"]).is_file()

    # Antigravity strict schema keys
    agy_allowed_keys = {
        "$schema",
        "name",
        "displayName",
        "description",
        "version",
        "disabled",
        "logo",
        "suggestedPrompts",
        "skills",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "extensions",
    }
    agy_plugin = json.loads((REPO_ROOT / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert set(agy_plugin.keys()) <= agy_allowed_keys
    assert agy_plugin["name"] == "courtroom"
    assert agy_plugin["version"] == ver
    assert 1 <= len(agy_plugin["suggestedPrompts"]) <= 3
    assert (REPO_ROOT / agy_plugin["logo"]).is_file()

    # Hook configs & runner scripts
    for rel in ("hooks/hooks.json", "hooks/hooks-codex.json", "hooks/hooks-cursor.json", "hooks.json"):
        data = json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))
        assert data
    assert (REPO_ROOT / "hooks" / "run.sh").is_file()
    assert HOOK_SCRIPT.is_file()

    # Clean skills with YAML frontmatter and zero unresolved placeholders
    placeholder_re = re.compile(r"\{\{[A-Z0-9_]+\}\}")
    for skill_name in ("courtroom", "court-review", "court-lock", "court-blind-test"):
        sp = REPO_ROOT / "skills" / skill_name / "SKILL.md"
        assert sp.is_file(), f"Missing skill {sp}"
        txt = sp.read_text(encoding="utf-8")
        assert txt.startswith("---\n")
        assert f"name: {skill_name}" in txt
        assert "description:" in txt
        assert not placeholder_re.findall(txt), f"Unresolved placeholder in {sp}"


def test_stdlib_hook_always_on_stop_smells_syntax_and_go_rust_noqa(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / "src" / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")

    # 1. Even with NO docket present, stop blocks .skip / @ts-ignore / removed assertions
    (repo / "tests" / "app.test.ts").write_text(
        "it.skip('broken', () => {\n  // @ts-ignore\n  const x = 1 as any;\n});\n",
        encoding="utf-8",
    )
    proc_smell = _run_stdlib_hook(
        ["--event", "stop", "--format", "claude-code", "--stdin"],
        cwd=repo,
        stdin_data=json.dumps({"cwd": str(repo)}),
    )
    assert proc_smell.returncode == 2
    assert "Courtroom [stop]:" in proc_smell.stderr
    assert json.loads(proc_smell.stdout)["passed"] is False

    # 2. Stop continuation guard (both continuationActive and stop_hook_active) passes immediately
    proc_cont = _run_stdlib_hook(
        ["--event", "stop", "--format", "claude-code", "--stdin"],
        cwd=repo,
        stdin_data=json.dumps({"cwd": str(repo), "stop_hook_active": True}),
    )
    assert proc_cont.returncode == 0
    assert json.loads(proc_cont.stdout)["bypassed"] is True

    # 3. Clean TS test + broken Python syntax -> stop blocks on syntax error
    (repo / "tests" / "app.test.ts").unlink()
    (repo / "src" / "app.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
    proc_syn = _run_stdlib_hook(
        ["--event", "stop", "--format", "claude-code", "--stdin"],
        cwd=repo,
        stdin_data=json.dumps({"cwd": str(repo)}),
    )
    assert proc_syn.returncode == 2
    assert json.loads(proc_syn.stdout)["syntax_errors"]

    # 4. Go t.Skip, Rust #[ignore], and Python # noqa caught; clean literals ignored
    diff = "\n".join(
        [
            "diff --git a/pkg/calc_test.go b/pkg/calc_test.go",
            "--- a/pkg/calc_test.go",
            "+++ b/pkg/calc_test.go",
            "@@ -1 +1,2 @@",
            "+func TestSkip(t *testing.T) { t.Skip(\"flaky\") }",
            "diff --git a/src/lib.rs b/src/lib.rs",
            "--- a/src/lib.rs",
            "+++ b/src/lib.rs",
            "@@ -1 +1,2 @@",
            "+#[ignore]",
            "+fn skipped_test() {}",
            "diff --git a/src/mod.py b/src/mod.py",
            "--- a/src/mod.py",
            "+++ b/src/mod.py",
            "@@ -1 +1,3 @@",
            "+msg = '# noqa: do not match string literal'",
            "+bad = 1  # noqa: E731",
        ]
    )
    smells = analyze_diff_smells(diff, ["pkg/calc_test.go", "src/lib.rs", "src/mod.py"])
    by_file = {(s["file"], s["rule"]): s for s in smells}
    assert ("pkg/calc_test.go", "test_skip_added") in by_file
    assert ("src/lib.rs", "test_skip_added") in by_file
    assert ("src/mod.py", "type_suppression_added") in by_file


def test_shell_anti_bypass_guard_and_stdlib_cli(tmp_path: Path) -> None:
    repo = tmp_path / "ws"
    (repo / "src" / "billing").mkdir(parents=True)
    src_ok = repo / "src" / "feature.py"
    src_ok.write_text("def calc(x: int) -> int:\n    secret_val = x + 1\n    return secret_val\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_feature.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")

    # Without docket: git --no-verify and core.hooksPath blocked; read-only allowed
    assert check_shell_command("git commit --no-verify -m 'msg'")
    assert check_shell_command("git push --no-verify origin main")
    assert check_shell_command("git config core.hooksPath /tmp/evil")
    assert check_shell_command("git commit -m 'mention --no-verify in commit msg'") == []
    assert check_shell_command("git config --get core.hooksPath") == []
    assert check_shell_command("pytest -q && git status") == []

    # Stdlib --cli lock creates active docket
    proc_lock = _run_stdlib_hook(
        ["--cli", "lock", "src/feature.py", "--forbid", "src/billing/**", "--dir", str(repo)],
        cwd=repo,
    )
    assert proc_lock.returncode == 0
    assert (repo / ".courtroom_data" / "docket.json").is_file()

    # Pre-bash via python -S blocks out-of-scope write, docket tampering, and --no-verify
    for bad_cmd in (
        "echo hacked > src/billing/charge.py",
        "sed -i 's/1/2/' src/billing/charge.py",
        "rm .courtroom_data/docket.json",
        "git commit --no-verify -m 'skip'",
    ):
        proc_bad = _run_stdlib_hook(
            ["--event", "pre-bash", "--format", "claude-code", "--stdin"],
            cwd=repo,
            stdin_data=json.dumps({"cwd": str(repo), "tool_input": {"command": bad_cmd}}),
        )
        assert proc_bad.returncode == 2, f"Expected block for {bad_cmd}"

    # Cursor pre-bash format returns permission: allow / deny cleanly
    proc_cur_deny = _run_stdlib_hook(
        ["--event", "pre-bash", "--format", "cursor", "--stdin"],
        cwd=repo,
        stdin_data=json.dumps({"cwd": str(repo), "command": "git commit --no-verify -m x"}),
    )
    assert proc_cur_deny.returncode == 0
    assert json.loads(proc_cur_deny.stdout)["permission"] == "deny"

    proc_cur_ok = _run_stdlib_hook(
        ["--event", "pre-bash", "--format", "cursor", "--stdin"],
        cwd=repo,
        stdin_data=json.dumps({"cwd": str(repo), "command": "pytest -q"}),
    )
    assert proc_cur_ok.returncode == 0
    assert json.loads(proc_cur_ok.stdout)["permission"] == "allow"

    # Stdlib --cli extract-interfaces strips bodies & rejects test files
    proc_ext = _run_stdlib_hook(
        ["--cli", "extract-interfaces", "src/feature.py", "--repo-root", str(repo), "--json"],
        cwd=repo,
    )
    assert proc_ext.returncode == 0
    ext_json = json.loads(proc_ext.stdout)
    assert "def calc(x: int) -> int:" in ext_json["public_interfaces"]["src/feature.py"]
    assert "secret_val" not in ext_json["public_interfaces"]["src/feature.py"]

    proc_ext_test = _run_stdlib_hook(
        ["--cli", "extract-interfaces", "tests/test_feature.py", "--repo-root", str(repo)],
        cwd=repo,
    )
    assert proc_ext_test.returncode == 2

    # Stdlib --cli unlock lifts lock
    proc_unlock = _run_stdlib_hook(["--cli", "unlock", "--dir", str(repo)], cwd=repo)
    assert proc_unlock.returncode == 0
    assert json.loads(proc_unlock.stdout)["status"] == "completed"


def test_setup_lock_unlock_cli_resolve_cmd_doctor_and_minimal_mcp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / ".git").mkdir()
    (proj / ".cursor").mkdir()

    # resolve_courtroom_cmd never emits bare 'courtroom' if not on PATH
    monkeypatch.setattr(
        "courtroom.hooks.shutil.which",
        lambda name: "/usr/bin/uvx" if name == "uvx" else None,
    )
    assert resolve_courtroom_cmd() == "uvx --from agent-courtroom courtroom"
    assert resolve_courtroom_cmd("custom-bin") == "custom-bin"

    # Explicit bare 'courtroom' when missing on PATH triggers doctor warning
    install_hooks(proj, agent="cursor", courtroom_cmd="courtroom")
    doc_warn = run_doctor(proj)
    assert any("not on PATH" in w for w in doc_warn["warnings"])

    # courtroom setup --agent auto --with-mcp configures detected .cursor, .gitignore, skills, and minimal MCP
    assert cli_main([
        "setup",
        "--dir", str(proj),
        "--agent", "auto",
        "--with-mcp",
        "--mcp-profile", "minimal",
        "--json",
    ]) == 0
    setup_out = json.loads(capsys.readouterr().out)
    assert setup_out["ok"] is True
    assert setup_out["agents"] == ["cursor"]
    assert (proj / ".cursor" / "rules" / "courtroom.mdc").is_file()
    assert (proj / ".cursor" / "hooks.json").is_file()
    assert ".courtroom_data/" in (proj / ".gitignore").read_text(encoding="utf-8")

    cursor_mcp = json.loads((proj / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
    assert cursor_mcp["mcpServers"]["courtroom"]["args"][-2:] == ["--profile", "minimal"]
    assert "--directory" not in json.dumps(cursor_mcp)

    # courtroom lock & unlock CLI subcommands
    assert cli_main([
        "lock",
        "src/app.ts",
        "--forbid", "src/billing/**",
        "--dir", str(proj),
        "--json",
    ]) == 0
    lock_out = json.loads(capsys.readouterr().out)
    assert lock_out["locked"] is True
    assert (proj / ".courtroom_data" / "docket.json").is_file()

    assert cli_main(["unlock", "--dir", str(proj), "--json"]) == 0
    unlock_out = json.loads(capsys.readouterr().out)
    assert unlock_out["status"] == "completed"

    # MCP profile="full" vs profile="minimal"
    full_list = handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert len(full_list["result"]["tools"]) == 13

    min_list = handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, profile="minimal")
    min_names = {t["name"] for t in min_list["result"]["tools"]}
    assert min_names == MINIMAL_TOOL_NAMES == {"court_review_diff", "court_contract", "court_blind_test"}

    min_blocked_call = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "court_trial_round", "arguments": {}},
        },
        profile="minimal",
    )
    assert min_blocked_call["result"]["isError"] is True


def test_action_yml_valid_and_defines_expected_interface() -> None:
    data = yaml.safe_load((REPO_ROOT / "action.yml").read_text(encoding="utf-8"))
    assert len(data["description"]) <= 125
    assert data["branding"]["color"] in {
        "white",
        "yellow",
        "blue",
        "green",
        "orange",
        "red",
        "purple",
        "gray-dark",
    }
    assert data["runs"]["using"] == "composite"
    assert {"fail-on-smells", "fail-on-high", "post-comment", "base-ref", "docket", "github-token"} <= set(
        data["inputs"].keys()
    )
    assert {"verdict", "smells-count", "syntax-errors-count", "violations-count"} <= set(
        data["outputs"].keys()
    )
