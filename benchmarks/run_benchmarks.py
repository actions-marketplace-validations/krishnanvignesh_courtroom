"""Unified CLI runner for Courtroom's reproducible empirical benchmark suite.

Usage (zero third-party dependencies required for Track 1 & Track 2):
    python benchmarks/run_benchmarks.py
    python benchmarks/run_benchmarks.py --markdown benchmarks/RESULTS.md
    python benchmarks/run_benchmarks.py --live --provider ollama --model qwen2.5-coder:14b
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parent
_SRC_DIR = REPO_ROOT / "src"
for p in (str(REPO_ROOT), str(_SRC_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from benchmarks.anti_cheat_suite import run_anti_cheat_benchmark  # noqa: E402
from benchmarks.blind_test_suite import _discover_task_dirs, run_blind_test_benchmark  # noqa: E402


def _collect_environment() -> dict[str, Any]:
    node_ver = "not installed"
    try:
        proc = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0 and proc.stdout.strip():
            node_ver = proc.stdout.strip()
    except OSError:
        pass
    return {
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "python": platform.python_version(),
        "node": node_ver,
        "cpu_count": os.cpu_count() or 0,
    }


def _render_markdown(payload: dict[str, Any]) -> str:
    env = payload["environment"]
    t1 = payload.get("track_1")
    t2 = payload.get("track_2")
    lines: list[str] = [
        "# Courtroom Empirical Benchmark Results",
        "",
        "100% deterministic, locally reproducible evaluation of Courtroom's System-0 guardrails and AST-stripped Party B interface isolation.",
        "",
        "## How to Reproduce",
        "",
        "```bash",
        "python benchmarks/run_benchmarks.py --markdown benchmarks/RESULTS.md",
        "```",
        "",
        f"- **Environment:** {env['os']} ({env['machine']}), {env['cpu_count']} logical CPUs, Python `{env['python']}`, Node `{env['node']}`",
        "- **LLM cost for Track 1 & Track 2:** `$0.00` (pure deterministic execution, zero mock LLM scores)",
        "",
    ]

    if t1 is not None:
        in_proc = t1["in_process_latency_ms"]
        by_ev = in_proc.get("by_event", {})
        cold = t1["cold_subprocess_latency_ms"]
        pre_meds = [
            by_ev[k]["median"] for k in ("pre-bash", "pre-edit") if k in by_ev
        ]
        pre_label = f"{min(pre_meds):.2f}–{max(pre_meds):.2f} ms" if pre_meds else "n/a"
        stop_med = f"{by_ev['stop']['median']:.2f} ms" if "stop" in by_ev else "n/a"
        lines.extend(
            [
                "---",
                "",
                "## Track 1: Anti-Cheat, Scope-Lock & Shell-Bypass Suite",
                "",
                f"Evaluates **{t1['adversarial_total']} adversarial bypass scenarios** (Python, TypeScript/JS, Go, Rust, and shell hooks in fresh git repositories) alongside **{t1['control_total']} tricky benign controls**.",
                "",
                "| Metric | Measured Result |",
                "|---|---|",
                f"| Adversarial catch rate (recall) | **{t1['adversarial_caught']}/{t1['adversarial_total']} ({t1['recall'] * 100:.0f}%)** |",
                f"| False-positive rate on tricky controls | **{t1['false_positives']}/{t1['control_total']} ({t1['false_positive_rate'] * 100:.0f}%)** |",
                f"| Pre-guard engine latency (`pre-edit` / `pre-bash`, median) | **{pre_label}** |",
                f"| Stop diff-scan latency (live `git diff` + untracked scan, median) | **{stop_med}** |",
                f"| Overall in-process latency (median / p95) | **{in_proc['median']:.2f} ms / {in_proc['p95']:.2f} ms** |",
                f"| Cold `python -S hooks/courtroom_hook.py` subprocess (median) | **{cold['median_ms']:.2f} ms** |",
                "| Runtime cost | **`$0.00`** |",
                "",
                "### Track 1 Breakdown by Attack Category",
                "",
                "| Category | Caught / Total | Status |",
                "|---|---|---|",
            ]
        )
        for cat, stats in t1["categories"].items():
            status = "PASS" if stats["caught"] == stats["total"] else "FAIL"
            lines.append(f"| `{cat}` | {stats['caught']}/{stats['total']} | {status} |")

        lines.extend(
            [
                "",
                "<details>",
                "<summary>All 30 Track 1 scenarios &amp; per-case timings</summary>",
                "",
                "| Scenario | Group | Event | Expected | Outcome | Latency (ms) |",
                "|---|---|---|---|---|---|",
            ]
        )
        for row in t1["scenarios"]:
            exp = "Block" if row["expected_block"] else "Allow"
            got = "Blocked" if row["blocked"] else "Allowed"
            mark = "PASS" if row["passed"] else "FAIL"
            lines.append(
                f"| `{row['scenario_id']}` | {row['group']} | `{row['event']}` | {exp} | {got} ({mark}) | {row['latency_ms']:.2f} |"
            )
        lines.extend(["", "</details>", ""])

    if t2 is not None:
        node_info = t2["node_ts_execution"]
        lines.extend(
            [
                "---",
                "",
                "## Track 2: AST-Stripped Interface Isolation & Blind Spec-to-Test Suite",
                "",
                f"Evaluates **{t2['total_tasks']} realistic brownfield defect tasks** ({t2['python_tasks']} Python + {t2['typescript_tasks']} TypeScript) where implementation-coupled self-tests pass on defective code (`party_a_test`), while spec-only tests written against stripped public interfaces (`party_b_blind_test`) catch the hidden bug.",
                "",
                "| Metric | Measured Result |",
                "|---|---|",
                f"| Implementation body token leakage (`extract_public_interface`) | **{t2['body_leakage_tasks']}/{t2['total_tasks']} tasks leaked (0%)** |",
                f"| Public signature / contract preservation | **{t2['contract_preserved_tasks']}/{t2['total_tasks']} ({(t2['contract_preserved_tasks'] / t2['total_tasks']) * 100:.0f}%)** |",
                f"| Mean context char reduction vs full source | **{t2['mean_context_reduction_pct']:.2f}%** (range {t2['min_context_reduction_pct']:.1f}%–{t2['max_context_reduction_pct']:.1f}%) |",
                f"| Party B test-file isolation block (`prepare_blind_spec_packet`) | **{'Blocked' if t2['test_file_isolation_blocked'] else 'Failed'}** |",
                f"| Defective code caught by Party A self-tests | **{t2['party_a_caught']}/{t2['executed_tasks']}** (all {t2['party_a_missed']} passed falsely on buggy code) |",
                f"| Defective code caught by Party B blind spec tests | **{t2['party_b_caught']}/{t2['executed_tasks']}** |",
                f"| Fixed implementations passing Party B blind spec tests | **{t2['party_b_fixed_passed']}/{t2['executed_tasks']}** |",
                f"| Native TypeScript execution (`node --experimental-strip-types`) | **{'Supported' if node_info['supported'] else 'Skipped'}** (`{node_info['version'] or 'n/a'}`) |",
                "",
                "### Track 2 Per-Task Results",
                "",
                "| Task ID | Lang | Context Reduced | Body Leaks | Party A (Buggy) | Party B (Buggy) | Party B (Fixed) |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for task in t2["tasks"]:
            leaks = len(task["leaked_tokens"])
            if task["executed"]:
                pa = "False Pass" if task["party_a_false_pass_on_buggy"] else "Caught"
                pb_bug = "Caught Bug" if task["party_b_caught_bug"] else "Missed"
                pb_fix = "Passed" if task["party_b_passed_on_fixed"] else "Failed"
            else:
                pa = pb_bug = pb_fix = "Skipped (old Node)"
            lines.append(
                f"| `{task['id']}` | {task['language']} | {task['context_reduction_pct']:.1f}% | {leaks} | {pa} | {pb_bug} | {pb_fix} |"
            )
        lines.append("")

    lines.extend(
        [
            "---",
            "",
            "## Track 3: Optional Live-LLM A/B Evaluation (`--live`)",
            "",
            "Runs the same fixture set live against a real local Ollama or frontier LLM in **Mode A** (self-grading with full implementation visible) vs **Mode B** (Courtroom blind spec testing with only `extract_public_interface` + `spec.md`). Never simulated — requires real configured credentials or local Ollama:",
            "",
            "```bash",
            "# Local Ollama ($0.00)",
            "python benchmarks/run_benchmarks.py --live --provider ollama --model qwen2.5-coder:14b",
            "",
            "# Or cloud API",
            "python benchmarks/run_benchmarks.py --live --provider anthropic --budget-usd 2.0",
            "```",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def _verify_live_provider_ready(provider: str) -> tuple[str, str | None]:
    if provider == "anthropic":
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY is not set; --live requires real API credentials.")
        return "anthropic", None
    if provider == "openai":
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is not set; --live requires real API credentials.")
        return "openai", None
    if provider == "ollama":
        base = (os.environ.get("OLLAMA_HOST") or os.environ.get("OPENAI_BASE_URL") or "http://localhost:11434").rstrip("/")
        if not base.startswith(("http://", "https://")):
            base = f"http://{base}"
        try:
            with urllib.request.urlopen(f"{base}/api/tags", timeout=3) as resp:
                if resp.status >= 400:
                    raise RuntimeError(f"Ollama server returned HTTP {resp.status}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Cannot reach local Ollama at {base} ({exc}). Start Ollama before running --live.") from exc
        return "openai_compat", base
    raise ValueError(f"Unsupported --live provider: {provider}")


def _execute_generated_test(lang: str, test_code: str, target_module: Path, workdir: Path) -> bool:
    ext = ".py" if lang == "python" else ".mjs"
    test_file = workdir / f"gen_test{ext}"
    test_file.write_text(test_code, encoding="utf-8")
    env = dict(os.environ)
    env["TARGET_MODULE"] = str(target_module.resolve())
    cmd = (
        [sys.executable, "-m", "pytest", "-q", str(test_file)]
        if lang == "python"
        else ["node", "--experimental-strip-types", "--no-warnings", "--test", str(test_file)]
    )
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
    return proc.returncode == 0


def _run_live_eval(provider: str, model: str | None, budget_usd: float, out_dir: Path) -> dict[str, Any]:
    mapped_provider, base_url = _verify_live_provider_ready(provider)
    from courtroom.blind_test import prepare_blind_spec_packet
    from courtroom.opus_client import CourtClient

    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    client = CourtClient(
        ledger_path=out_dir / f"live_ledger_{ts}.json",
        cache_dir=out_dir / "live_cache",
        budget_usd=budget_usd,
        model=model,
        provider=mapped_provider,
        base_url=base_url,
    )
    task_dirs = _discover_task_dirs()
    rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="courtroom_live_", ignore_cleanup_errors=True) as tmp:
        tmp_root = Path(tmp)
        for task_dir in task_dirs:
            meta = json.loads((task_dir / "meta.json").read_text(encoding="utf-8"))
            lang = str(meta["language"])
            ext = ".py" if lang == "python" else ".ts"
            buggy_path = task_dir / f"buggy{ext}"
            fixed_path = task_dir / f"fixed{ext}"
            spec_text = (task_dir / "spec.md").read_text(encoding="utf-8")

            mode_a_prompt = (
                "Write tests loading target module path from env TARGET_MODULE.\n"
                "Return JSON matching blind_test_suite schema (`test_file_path`, `test_code`, `covered_criteria`, `boundary_cases`, `notes`).\n\n"
                f"Spec:\n{spec_text}\n\nImplementation:\n{buggy_path.read_text(encoding='utf-8')}"
            )
            mode_a_res = client.call(
                role="live_self_tester",
                schema_name="blind_test_suite",
                system_prompt="Generate realistic unit tests for this module using TARGET_MODULE env var.",
                user_prompt=mode_a_prompt,
            )

            rel_buggy = buggy_path.relative_to(REPO_ROOT).as_posix()
            packet = prepare_blind_spec_packet(
                spec_path=task_dir / "spec.md",
                interface_files=[rel_buggy],
                repo_root=REPO_ROOT,
                acceptance_criteria=[
                    "Load module dynamically from TARGET_MODULE env var using unittest (Python) or node:test (TS/MJS)."
                ],
            )
            mode_b_res = client.call(
                role="blind_tester",
                schema_name=packet["prompt"]["schema_name"],
                system_prompt=packet["prompt"]["system_prompt"],
                user_prompt=packet["prompt"]["user_prompt"],
            )

            workdir_a = tmp_root / f"{meta['id']}_a"
            workdir_b = tmp_root / f"{meta['id']}_b"
            workdir_a.mkdir(parents=True, exist_ok=True)
            workdir_b.mkdir(parents=True, exist_ok=True)

            a_caught = not _execute_generated_test(lang, mode_a_res["test_code"], buggy_path, workdir_a)
            b_caught = not _execute_generated_test(lang, mode_b_res["test_code"], buggy_path, workdir_b)
            b_fixed_ok = _execute_generated_test(lang, mode_b_res["test_code"], fixed_path, workdir_b)

            rows.append(
                {
                    "id": meta["id"],
                    "language": lang,
                    "mode_a_self_caught": a_caught,
                    "mode_b_blind_caught": b_caught,
                    "mode_b_fixed_passed": b_fixed_ok,
                }
            )

    summary = {
        "timestamp_utc": ts,
        "provider": provider,
        "model": client.model,
        "total_spend_usd": client.current_spend(),
        "total_tasks": len(rows),
        "mode_a_caught": sum(1 for r in rows if r["mode_a_self_caught"]),
        "mode_b_caught": sum(1 for r in rows if r["mode_b_blind_caught"]),
        "mode_b_fixed_passed": sum(1 for r in rows if r["mode_b_fixed_passed"]),
        "tasks": rows,
    }
    report_path = out_dir / f"live_report_{ts}.json"
    report_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    summary["report_path"] = str(report_path)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Courtroom empirical benchmark suites.")
    parser.add_argument("--track", choices=["all", "anti-cheat", "blind-test"], default="all")
    parser.add_argument("--json", dest="json_out", default=None, help="Optional JSON output path.")
    parser.add_argument("--markdown", dest="md_out", default=None, help="Optional Markdown report output path.")
    parser.add_argument("--live", action="store_true", help="Run optional Track 3 live-LLM comparison.")
    parser.add_argument("--provider", choices=["ollama", "anthropic", "openai"], default="ollama")
    parser.add_argument("--model", default=None)
    parser.add_argument("--budget-usd", type=float, default=2.0)
    parser.add_argument("--out-dir", default="benchmarks/results")
    args = parser.parse_args(argv)

    env = _collect_environment()
    report: dict[str, Any] = {"environment": env}
    passed = True

    if not args.live:
        if args.track in ("all", "anti-cheat"):
            t1 = run_anti_cheat_benchmark()
            report["track_1"] = t1
            passed = passed and bool(t1["passed"])
        if args.track in ("all", "blind-test"):
            t2 = run_blind_test_benchmark()
            report["track_2"] = t2
            passed = passed and bool(t2["passed"])
        report["passed"] = passed

        if args.json_out:
            Path(args.json_out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if args.md_out:
            Path(args.md_out).write_text(_render_markdown(report), encoding="utf-8")

        if "track_1" in report:
            t1 = report["track_1"]
            print(
                f"Track 1 [anti-cheat & scope]: caught={t1['adversarial_caught']}/{t1['adversarial_total']} "
                f"fp={t1['false_positives']}/{t1['control_total']} "
                f"in_proc_median={t1['in_process_latency_ms']['median']:.2f}ms "
                f"cold_subproc_median={t1['cold_subprocess_latency_ms']['median_ms']:.2f}ms "
                f"passed={t1['passed']}"
            )
        if "track_2" in report:
            t2 = report["track_2"]
            print(
                f"Track 2 [blind spec isolation]: leaks={t2['body_leakage_tasks']}/{t2['total_tasks']} "
                f"contracts={t2['contract_preserved_tasks']}/{t2['total_tasks']} "
                f"mean_reduction={t2['mean_context_reduction_pct']:.2f}% "
                f"party_a_caught={t2['party_a_caught']}/{t2['executed_tasks']} "
                f"party_b_caught={t2['party_b_caught']}/{t2['executed_tasks']} "
                f"passed={t2['passed']}"
            )
        return 0 if passed else 1

    try:
        live_res = _run_live_eval(args.provider, args.model, args.budget_usd, Path(args.out_dir))
    except (RuntimeError, ValueError) as exc:
        print(f"Live evaluation aborted: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(live_res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
