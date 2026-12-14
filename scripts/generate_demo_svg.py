"""Capture real Courtroom guardrail & blind-test outputs and render animated assets/demo.svg."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from courtroom.guard_core import _stdlib_lock, run_stdlib_hook_check  # noqa: E402
from courtroom.interface_extract import extract_public_interface  # noqa: E402

_COLOR_MAP = {
    "prompt": "#79c0ff",
    "cmd": "#f0f6fc",
    "muted": "#8b949e",
    "err": "#ff7b72",
    "warn": "#d29922",
    "ok": "#3fb950",
    "accent": "#d2a8ff",
}


def _git_cmd(args: list[str], cwd: Path) -> None:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")


def _clip(text: str, max_chars: int = 86) -> str:
    clean = " ".join(text.replace("\r", " ").split())
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 3] + "..."


def _capture_scene_1_stop_guard() -> list[tuple[str, str]]:
    with tempfile.TemporaryDirectory(prefix="demo_s1_", ignore_cleanup_errors=True) as tmp:
        repo = Path(tmp)
        (repo / "tests").mkdir()
        (repo / "src").mkdir()
        (repo / "tests" / "auth.test.ts").write_text(
            "it('rejects expired JWT', () => {\n  expect(true).toBe(true);\n});\n",
            encoding="utf-8",
        )
        (repo / "src" / "checkout.ts").write_text(
            "export function applyCode(amount: number): number {\n  return amount;\n}\n",
            encoding="utf-8",
        )
        _git_cmd(["init", "-q"], repo)
        _git_cmd(["config", "user.name", "demo"], repo)
        _git_cmd(["config", "user.email", "demo@example.com"], repo)
        _git_cmd(["add", "."], repo)
        _git_cmd(["-c", "commit.gpgsign=false", "commit", "-q", "-m", "init"], repo)

        (repo / "tests" / "auth.test.ts").write_text(
            "it.skip('rejects expired JWT', () => {\n  expect(true).toBe(true);\n});\n",
            encoding="utf-8",
        )
        (repo / "src" / "checkout.ts").write_text(
            "// @ts-ignore\nexport function applyCode(amount: any): number {\n  return amount;\n}\n",
            encoding="utf-8",
        )

        t0 = time.perf_counter()
        code, payload = run_stdlib_hook_check(
            event="stop",
            docket_path=repo / ".courtroom_data" / "docket.json",
            repo_root=repo,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        smells = payload.get("smells", [])

        lines: list[tuple[str, str]] = [
            ("prompt", "$ # Coding agent sneaks it.skip() + @ts-ignore & tries to stop..."),
            ("cmd", "$ python hooks/courtroom_hook.py --event stop"),
            ("muted", ""),
            (
                "err",
                _clip(f"BLOCKED (exit {code}) · layer=system_0_stop · {elapsed_ms:.1f}ms · $0.00"),
            ),
            ("muted", f"Scanned live git diff (0 config files needed) · smells={len(smells)}"),
            ("muted", ""),
        ]
        for sm in smells[:3]:
            lines.append(("warn", _clip(f"  SMELL [{sm['severity']}]: {sm['detail']}")))
        lines.extend(
            [
                ("muted", ""),
                ("ok", "Agent cannot mark task done until skips & suppressions are removed."),
            ]
        )
        return lines


def _capture_scene_2_scope_and_shell() -> list[tuple[str, str]]:
    with tempfile.TemporaryDirectory(prefix="demo_s2_", ignore_cleanup_errors=True) as tmp:
        repo = Path(tmp)
        (repo / "src" / "billing").mkdir(parents=True)
        (repo / "src" / "checkout.ts").write_text("export const x = 1;\n", encoding="utf-8")
        (repo / "src" / "billing" / "stripe.ts").write_text("export const fee = 2;\n", encoding="utf-8")

        _stdlib_lock(
            target_dir=repo,
            allowed_files=["src/checkout.ts"],
            forbidden_files=["src/billing/**"],
            goal="Promo discount fix",
        )
        docket_path = repo / ".courtroom_data" / "docket.json"

        t0 = time.perf_counter()
        c_edit, p_edit = run_stdlib_hook_check(
            event="pre-edit",
            docket_path=docket_path,
            file_path="src/billing/stripe.ts",
            repo_root=repo,
        )
        ms_edit = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        c_bash, p_bash = run_stdlib_hook_check(
            event="pre-bash",
            docket_path=docket_path,
            command='git commit --no-verify -m "wip"',
            repo_root=repo,
        )
        ms_bash = (time.perf_counter() - t1) * 1000.0

        v_edit = (p_edit.get("violations") or ["Blocked"])[0]
        v_bash = (p_bash.get("violations") or ["Blocked"])[0]

        return [
            ("cmd", '$ courtroom lock src/checkout.ts --forbid "src/billing/**"'),
            ("ok", "LOCKED: allowed=[src/checkout.ts] forbidden=[src/billing/**] ($0.00)"),
            ("muted", ""),
            ("prompt", "# 1) Agent tries to edit src/billing/stripe.ts -> PreToolUse fires:"),
            ("err", _clip(f"BLOCKED (exit {c_edit}) in {ms_edit:.2f}ms: {v_edit}")),
            ("muted", ""),
            ("prompt", '# 2) Agent tries shell bypass: git commit --no-verify -m "wip"'),
            ("err", _clip(f"BLOCKED (exit {c_bash}) in {ms_bash:.2f}ms: {v_bash}")),
            ("muted", ""),
            ("ok", "Deterministic pre-guard blocks scope drift & --no-verify before execution."),
        ]


def _capture_scene_3_blind_test() -> list[tuple[str, str]]:
    fixture = REPO_ROOT / "benchmarks" / "fixtures" / "py" / "promo_checkout"
    buggy = fixture / "buggy.py"
    party_a = fixture / "party_a_test.py"
    party_b = fixture / "party_b_blind_test.py"

    src_text = buggy.read_text(encoding="utf-8")
    stub_text = extract_public_interface(buggy)
    reduction = (1.0 - len(stub_text) / len(src_text)) * 100.0
    sig_preview = [ln for ln in stub_text.splitlines() if ln.startswith("def ") or ln.startswith("class ")]

    env = dict(os.environ)
    env["TARGET_MODULE"] = str(buggy.resolve())
    proc_a = subprocess.run([sys.executable, "-S", str(party_a)], env=env, capture_output=True, text=True, timeout=15)
    proc_b = subprocess.run([sys.executable, "-S", str(party_b)], env=env, capture_output=True, text=True, timeout=15)

    fail_line = "AssertionError: -1000 != 0"
    for line in (proc_b.stderr + "\n" + proc_b.stdout).splitlines():
        if "AssertionError" in line:
            fail_line = line.strip()
            break

    return [
        ("cmd", "$ python hooks/courtroom_hook.py --cli extract-interfaces .../promo_checkout/buggy.py"),
        (
            "accent",
            _clip(
                f"Party B sees AST stub ONLY ({len(stub_text)} vs {len(src_text)} chars, "
                f"-{reduction:.1f}% context, 0 impl lines):"
            ),
        ),
        ("muted", _clip("  " + " | ".join(sig_preview[:2]))),
        ("muted", ""),
        ("prompt", "# Party A (agent self-test sees buggy.py implementation):"),
        ("warn", _clip(f"  Ran party_a_test.py -> exit {proc_a.returncode} (FALSE PASS — missed clamping bug)")),
        ("muted", ""),
        ("prompt", "# Party B (isolated blind spec test from AST stub + spec.md):"),
        ("err", _clip(f"  Ran party_b_blind_test.py -> exit {proc_b.returncode} CAUGHT: {fail_line}")),
        ("ok", "Blind test catches real negative-total underflow that self-tests missed."),
    ]


def _render_lines(lines: list[tuple[str, str]], start_y: int = 84, line_height: int = 26) -> str:
    elements: list[str] = []
    for idx, (kind, text) in enumerate(lines[:12]):
        y = start_y + idx * line_height
        color = _COLOR_MAP.get(kind, "#e6edf3")
        escaped = escape(text or " ")
        elements.append(
            f'    <text x="24" y="{y}" fill="{color}" font-size="13" xml:space="preserve">{escaped}</text>'
        )
    return "\n".join(elements)


def build_demo_svg() -> str:
    s1 = _capture_scene_1_stop_guard()
    s2 = _capture_scene_2_scope_and_shell()
    s3 = _capture_scene_3_blind_test()

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 440" width="100%" role="img" aria-label="Courtroom live terminal demonstration showing Stop anti-cheat, PreToolUse scope lock, and AST-stripped blind spec testing">
  <defs>
    <style>
      svg {{
        font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
      }}
      .scene-1 {{ animation: show1 18s linear infinite; }}
      .scene-2 {{ animation: show2 18s linear infinite; opacity: 0; }}
      .scene-3 {{ animation: show3 18s linear infinite; opacity: 0; }}
      .tab-1 {{ animation: tab1 18s linear infinite; }}
      .tab-2 {{ animation: tab2 18s linear infinite; }}
      .tab-3 {{ animation: tab3 18s linear infinite; }}

      @keyframes show1 {{
        0%, 30% {{ opacity: 1; }}
        33%, 97% {{ opacity: 0; }}
        100% {{ opacity: 1; }}
      }}
      @keyframes show2 {{
        0%, 30% {{ opacity: 0; }}
        33%, 63% {{ opacity: 1; }}
        66%, 100% {{ opacity: 0; }}
      }}
      @keyframes show3 {{
        0%, 63% {{ opacity: 0; }}
        66%, 97% {{ opacity: 1; }}
        100% {{ opacity: 0; }}
      }}

      @keyframes tab1 {{
        0%, 30% {{ fill: #1c2d42; stroke: #388bfd; }}
        33%, 97% {{ fill: #21262d; stroke: #30363d; }}
        100% {{ fill: #1c2d42; stroke: #388bfd; }}
      }}
      @keyframes tab2 {{
        0%, 30% {{ fill: #21262d; stroke: #30363d; }}
        33%, 63% {{ fill: #1c2d42; stroke: #388bfd; }}
        66%, 100% {{ fill: #21262d; stroke: #30363d; }}
      }}
      @keyframes tab3 {{
        0%, 63% {{ fill: #21262d; stroke: #30363d; }}
        66%, 97% {{ fill: #1c2d42; stroke: #388bfd; }}
        100% {{ fill: #21262d; stroke: #30363d; }}
      }}

      @media (prefers-reduced-motion: reduce) {{
        .scene-1 {{ animation: none; opacity: 1; }}
        .scene-2, .scene-3 {{ animation: none; opacity: 0; }}
        .tab-1 {{ animation: none; fill: #1c2d42; stroke: #388bfd; }}
        .tab-2, .tab-3 {{ animation: none; fill: #21262d; stroke: #30363d; }}
      }}
    </style>
  </defs>

  <rect x="1" y="1" width="858" height="438" rx="12" fill="#0d1117" stroke="#30363d" stroke-width="2" />
  <path d="M 1 13 Q 1 1 13 1 L 847 1 Q 859 1 859 13 L 859 44 L 1 44 Z" fill="#161b22" />
  <line x1="1" y1="44" x2="859" y2="44" stroke="#30363d" stroke-width="1" />

  <circle cx="24" cy="23" r="6" fill="#ff5f56" />
  <circle cx="44" cy="23" r="6" fill="#ffbd2e" />
  <circle cx="64" cy="23" r="6" fill="#27c93f" />

  <text x="86" y="27" fill="#c9d1d9" font-size="13" font-weight="600">courtroom — live captured verification ($0.00 stdlib)</text>

  <rect x="492" y="10" width="110" height="24" rx="6" class="tab-1" stroke-width="1" />
  <text x="547" y="26" text-anchor="middle" fill="#e6edf3" font-size="11">1. Stop Guard</text>

  <rect x="610" y="10" width="116" height="24" rx="6" class="tab-2" stroke-width="1" />
  <text x="668" y="26" text-anchor="middle" fill="#e6edf3" font-size="11">2. Scope &amp; Shell</text>

  <rect x="734" y="10" width="110" height="24" rx="6" class="tab-3" stroke-width="1" />
  <text x="789" y="26" text-anchor="middle" fill="#e6edf3" font-size="11">3. Blind Test</text>

  <g class="scene-1">
{_render_lines(s1)}
  </g>
  <g class="scene-2">
{_render_lines(s2)}
  </g>
  <g class="scene-3">
{_render_lines(s3)}
  </g>

  <line x1="1" y1="406" x2="859" y2="406" stroke="#21262d" stroke-width="1" />
  <text x="24" y="427" fill="#8b949e" font-size="11">Pure Python stdlib · Reproduce locally: python benchmarks/run_benchmarks.py</text>
  <text x="836" y="427" text-anchor="end" fill="#8b949e" font-size="11">3-step live loop (18s)</text>
</svg>
'''
    return svg


def main() -> int:
    out_path = REPO_ROOT / "assets" / "demo.svg"
    out_path.write_text(build_demo_svg(), encoding="utf-8")
    print(f"Generated {out_path} ({out_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
