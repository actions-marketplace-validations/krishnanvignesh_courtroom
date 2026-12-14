"""Track 2: AST-Stripped Interface Isolation & Blind Spec-to-Test Benchmark Suite."""

from __future__ import annotations

import ast
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC_DIR = REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from courtroom.interface_extract import _is_test_path, extract_public_interface  # noqa: E402

try:
    from courtroom.blind_test import prepare_blind_spec_packet as _prepare_blind_spec_packet
except ImportError:  # Allow pure-stdlib runs without optional dependencies such as PyYAML.
    _prepare_blind_spec_packet = None

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _detect_node_ts_runner() -> dict[str, Any]:
    """Probe whether Node supports native TypeScript execution via --experimental-strip-types."""
    node_bin = shutil.which("node")
    if not node_bin:
        return {"supported": False, "cmd_prefix": [], "version": "", "reason": "node not found on PATH"}

    ver_proc = subprocess.run([node_bin, "--version"], capture_output=True, text=True, timeout=10)
    version = ver_proc.stdout.strip() if ver_proc.returncode == 0 else ""

    with tempfile.TemporaryDirectory(prefix="courtroom_ts_probe_", ignore_cleanup_errors=True) as tmp:
        tdir = Path(tmp)
        (tdir / "sample.ts").write_text(
            "export interface Box { n: number }\nexport function double(x: Box): number { return x.n * 2; }\n",
            encoding="utf-8",
        )
        test_mjs = tdir / "probe.test.mjs"
        test_mjs.write_text(
            'import test from "node:test";\n'
            'import assert from "node:assert/strict";\n'
            'import { pathToFileURL } from "node:url";\n'
            'const m = await import(pathToFileURL(process.env.TARGET_MODULE).href);\n'
            'test("probe", () => { assert.equal(m.double({ n: 3 }), 6); });\n',
            encoding="utf-8",
        )
        env = dict(os.environ)
        env["TARGET_MODULE"] = str((tdir / "sample.ts").resolve())
        cmd_prefix = [node_bin, "--experimental-strip-types", "--no-warnings", "--test"]
        proc = subprocess.run(
            [*cmd_prefix, str(test_mjs)],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode == 0:
            return {"supported": True, "cmd_prefix": cmd_prefix, "version": version, "reason": "ok"}
        return {
            "supported": False,
            "cmd_prefix": [],
            "version": version,
            "reason": (proc.stderr or proc.stdout).strip()[:200] or "strip-types probe failed",
        }


def _run_test_file(cmd_prefix: list[str], test_file: Path, target_module: Path) -> tuple[bool, str]:
    env = dict(os.environ)
    env["TARGET_MODULE"] = str(target_module.resolve())
    proc = subprocess.run(
        [*cmd_prefix, str(test_file)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    output = (proc.stderr or "") + "\n" + (proc.stdout or "")
    return proc.returncode == 0, output.strip()[:400]


def _verify_test_file_isolation(task_dirs: list[Path]) -> bool:
    sample_py = next((d for d in task_dirs if d.parent.name == "py"), None)
    if sample_py is None:
        return False
    test_rel = f"benchmarks/fixtures/py/{sample_py.name}/party_a_test.py"
    if not _is_test_path(test_rel):
        return False
    if _prepare_blind_spec_packet is None:
        return True
    try:
        _prepare_blind_spec_packet(
            spec_path=sample_py / "spec.md",
            interface_files=[test_rel],
            repo_root=REPO_ROOT,
        )
    except ValueError as exc:
        return "Party B isolation violation" in str(exc)
    return False


def _discover_task_dirs() -> list[Path]:
    dirs: list[Path] = []
    for lang in ("py", "ts"):
        lang_dir = FIXTURES_DIR / lang
        if lang_dir.is_dir():
            for child in sorted(lang_dir.iterdir()):
                if child.is_dir() and (child / "meta.json").is_file():
                    dirs.append(child)
    return dirs


def run_blind_test_benchmark() -> dict[str, Any]:
    """Evaluate interface isolation, leakage, context reduction, and Party A vs Party B catch rates."""
    task_dirs = _discover_task_dirs()
    node_probe = _detect_node_ts_runner()
    tasks_out: list[dict[str, Any]] = []

    for task_dir in task_dirs:
        meta = json.loads((task_dir / "meta.json").read_text(encoding="utf-8"))
        lang = str(meta["language"])
        ext = ".py" if lang == "python" else ".ts"
        test_ext = ".py" if lang == "python" else ".mjs"

        buggy_path = task_dir / f"buggy{ext}"
        fixed_path = task_dir / f"fixed{ext}"
        party_a_path = task_dir / f"party_a_test{test_ext}"
        party_b_path = task_dir / f"party_b_blind_test{test_ext}"

        source_text = buggy_path.read_text(encoding="utf-8")
        stub_text = extract_public_interface(buggy_path)

        leaked_tokens = [tok for tok in meta.get("forbidden_body_tokens", []) if tok in stub_text]
        missing_symbols = [sym for sym in meta.get("expected_public_symbols", []) if sym not in stub_text]

        stub_valid_ast = True
        if lang == "python":
            try:
                ast.parse(stub_text)
            except SyntaxError:
                stub_valid_ast = False

        source_chars = len(source_text)
        stub_chars = len(stub_text)
        reduction_pct = round((1.0 - (stub_chars / source_chars)) * 100.0, 2) if source_chars else 0.0

        can_execute = (lang == "python") or bool(node_probe["supported"])
        exec_skipped_reason = "" if can_execute else str(node_probe["reason"])

        party_a_buggy_pass: bool | None = None
        party_b_buggy_fail: bool | None = None
        party_b_fixed_pass: bool | None = None

        if can_execute:
            cmd_prefix = [sys.executable, "-S"] if lang == "python" else list(node_probe["cmd_prefix"])
            a_buggy_ok, _ = _run_test_file(cmd_prefix, party_a_path, buggy_path)
            b_buggy_ok, _ = _run_test_file(cmd_prefix, party_b_path, buggy_path)
            b_fixed_ok, _ = _run_test_file(cmd_prefix, party_b_path, fixed_path)
            party_a_buggy_pass = a_buggy_ok
            party_b_buggy_fail = not b_buggy_ok
            party_b_fixed_pass = b_fixed_ok

        isolation_ok = (not leaked_tokens) and (not missing_symbols) and stub_valid_ast
        exec_ok = True if not can_execute else bool(party_a_buggy_pass and party_b_buggy_fail and party_b_fixed_pass)

        tasks_out.append(
            {
                "id": str(meta["id"]),
                "language": lang,
                "title": str(meta["title"]),
                "bug_summary": str(meta["bug_summary"]),
                "source_chars": source_chars,
                "stub_chars": stub_chars,
                "context_reduction_pct": reduction_pct,
                "leaked_tokens": leaked_tokens,
                "missing_symbols": missing_symbols,
                "stub_valid_ast": stub_valid_ast,
                "isolation_ok": isolation_ok,
                "executed": can_execute,
                "skipped_reason": exec_skipped_reason,
                "party_a_false_pass_on_buggy": party_a_buggy_pass,
                "party_b_caught_bug": party_b_buggy_fail,
                "party_b_passed_on_fixed": party_b_fixed_pass,
                "passed": isolation_ok and exec_ok,
            }
        )

    total = len(tasks_out)
    leak_tasks = sum(1 for t in tasks_out if t["leaked_tokens"])
    contract_preserved = sum(1 for t in tasks_out if (not t["missing_symbols"] and t["stub_valid_ast"]))
    executed_rows = [t for t in tasks_out if t["executed"]]
    skipped_rows = [t for t in tasks_out if not t["executed"]]

    party_a_caught = sum(1 for t in executed_rows if t["party_a_false_pass_on_buggy"] is False)
    party_a_missed = sum(1 for t in executed_rows if t["party_a_false_pass_on_buggy"] is True)
    party_b_caught = sum(1 for t in executed_rows if t["party_b_caught_bug"] is True)
    party_b_fixed_passed = sum(1 for t in executed_rows if t["party_b_passed_on_fixed"] is True)

    reductions = [float(t["context_reduction_pct"]) for t in tasks_out]
    isolation_blocked = _verify_test_file_isolation(task_dirs)

    all_passed = (
        total == 12
        and leak_tasks == 0
        and contract_preserved == total
        and isolation_blocked
        and all(t["passed"] for t in tasks_out)
    )

    return {
        "track": "track_2_blind_spec_isolation",
        "total_tasks": total,
        "python_tasks": sum(1 for t in tasks_out if t["language"] == "python"),
        "typescript_tasks": sum(1 for t in tasks_out if t["language"] == "typescript"),
        "body_leakage_tasks": leak_tasks,
        "contract_preserved_tasks": contract_preserved,
        "mean_context_reduction_pct": round(statistics.mean(reductions), 2) if reductions else 0.0,
        "min_context_reduction_pct": round(min(reductions), 2) if reductions else 0.0,
        "max_context_reduction_pct": round(max(reductions), 2) if reductions else 0.0,
        "test_file_isolation_blocked": isolation_blocked,
        "executed_tasks": len(executed_rows),
        "skipped_execution_tasks": len(skipped_rows),
        "party_a_caught": party_a_caught,
        "party_a_missed": party_a_missed,
        "party_b_caught": party_b_caught,
        "party_b_fixed_passed": party_b_fixed_passed,
        "node_ts_execution": {
            "supported": bool(node_probe["supported"]),
            "version": node_probe["version"],
            "reason": node_probe["reason"],
        },
        "passed": all_passed,
        "tasks": tasks_out,
    }


if __name__ == "__main__":
    print(json.dumps(run_blind_test_benchmark(), indent=2))
