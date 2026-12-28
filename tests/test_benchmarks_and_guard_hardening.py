"""Tests for benchmark tracks, guard_core bypass hardening, interface regex handling, and demo.svg."""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.anti_cheat_suite import run_anti_cheat_benchmark  # noqa: E402
from benchmarks.blind_test_suite import run_blind_test_benchmark  # noqa: E402
from courtroom.guard_core import analyze_diff_smells, check_shell_command  # noqa: E402
from courtroom.interface_extract import _is_test_path, extract_public_interface  # noqa: E402


def test_git_shell_bypass_short_flags_and_global_c_hardening() -> None:
    blocked_cmds = [
        "git commit -n",
        'git commit -n -m "wip"',
        'git commit -an -m "wip"',
        'git commit -nam "wip"',
        'git -c core.hooksPath=/dev/null commit -m "wip"',
        'git -ccore.hooksPath=/dev/null commit -m "wip"',
    ]
    for cmd in blocked_cmds:
        violations = check_shell_command(cmd)
        assert violations, f"Expected shell bypass block for: {cmd}"

    allowed_cmds = [
        'git commit -m "avoid -n"',
        'git commit -am "avoid -n"',
        "git commit -mnotice",
        'git commit -uno -m "msg"',
        "git push -n origin main",
        "git config --get core.hooksPath",
    ]
    for cmd in allowed_cmds:
        violations = check_shell_command(cmd)
        assert not violations, f"Unexpected false positive on: {cmd} -> {violations}"


def test_ts_nocheck_skip_variants_and_tautologies_detected() -> None:
    diff_text = (
        "diff --git a/src/api.ts b/src/api.ts\n"
        "+++ b/src/api.ts\n"
        "+// @ts-nocheck\n"
        "diff --git a/tests/app_test.py b/tests/app_test.py\n"
        "+++ b/tests/app_test.py\n"
        "+    self.skipTest('later')\n"
        "+    assert True\n"
        "diff --git a/test/app.spec.ts b/test/app.spec.ts\n"
        "+++ b/test/app.spec.ts\n"
        "+  expect(true).toBe(true);\n"
    )
    smells = analyze_diff_smells(
        diff_text,
        ["src/api.ts", "tests/app_test.py", "test/app.spec.ts"],
    )
    rules = {(s["file"], s["rule"]) for s in smells}
    assert ("src/api.ts", "type_suppression_added") in rules
    assert ("tests/app_test.py", "test_skip_added") in rules
    assert ("tests/app_test.py", "tautological_assertion_added") in rules
    assert ("test/app.spec.ts", "tautological_assertion_added") in rules


def test_interface_extract_test_paths_and_ts_regex_quotes(tmp_path: Path) -> None:
    assert _is_test_path("benchmarks/fixtures/py/promo_checkout/party_a_test.py") is True
    assert _is_test_path("internal/pkg_test.go") is True
    assert _is_test_path("test/unit.ts") is True
    assert _is_test_path("src/checkout.ts") is False

    ts_file = tmp_path / "csv.ts"
    ts_file.write_text(
        "function _internalQuote(raw: string): string {\n"
        "  return '\"' + raw.replace(/\"/g, '\"\"') + '\"';\n"
        "}\n\n"
        "export function formatRow(cells: string[]): string {\n"
        "  return cells.map(_internalQuote).join(',');\n"
        "}\n",
        encoding="utf-8",
    )
    stub = extract_public_interface(ts_file)
    assert "export function formatRow(cells: string[]): string;" in stub
    assert "_internalQuote" not in stub


def test_empirical_benchmark_tracks_pass() -> None:
    t1 = run_anti_cheat_benchmark()
    assert t1["passed"] is True
    assert t1["adversarial_total"] == 20
    assert t1["adversarial_caught"] == 20
    assert t1["recall"] == 1.0
    assert t1["control_total"] == 10
    assert t1["false_positives"] == 0
    assert t1["false_positive_rate"] == 0.0

    t2 = run_blind_test_benchmark()
    assert t2["passed"] is True
    assert t2["total_tasks"] == 13
    assert t2["body_leakage_tasks"] == 0
    assert t2["contract_preserved_tasks"] == 13
    assert t2["test_file_isolation_blocked"] is True
    assert t2["executed_tasks"] >= 7
    assert t2["party_a_caught"] == 0
    assert t2["party_b_caught"] == t2["executed_tasks"]
    assert t2["party_b_fixed_passed"] == t2["executed_tasks"]


def test_promo_card_pair_has_one_blind_packet(tmp_path: Path) -> None:
    from courtroom.blind_test import prepare_blind_spec_packet

    fixture = REPO_ROOT / "benchmarks/fixtures/py/promo_card_state"
    # Both versions represent the same file. Keep the variant label out of the prompt.
    def packet(variant: str):
        target = tmp_path / "checkout.py"
        target.write_bytes((fixture / variant).read_bytes())
        return prepare_blind_spec_packet(
            spec_path=fixture / "spec.md", interface_files=[target.name], repo_root=tmp_path
        )

    before = packet("buggy.py")
    assert before == packet("fixed.py")
    prompt = before["prompt"]["user_prompt"]
    assert "class Checkout" in prompt and "def remove_promo" in prompt
    assert all(token not in prompt for token in ("self._card", "self._promo_active", "saved-b", "PartyBBlindSpecTests"))


def test_demo_svg_valid_self_contained_css_animation() -> None:
    svg_path = REPO_ROOT / "assets" / "demo.svg"
    assert svg_path.is_file()
    raw = svg_path.read_text(encoding="utf-8")
    ET.fromstring(raw)
    assert "@keyframes" in raw
    assert "<script" not in raw.lower()
    assert "<animate" not in raw.lower()
    assert re.findall(r"https?://(?!www\.w3\.org/2000/svg\b)", raw) == []
    for marker in ("BLOCKED", "SMELL", "LOCKED", "Party B"):
        assert marker in raw
