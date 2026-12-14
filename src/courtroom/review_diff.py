"""Zero-setup git diff / patch review across System-0 Bailiff, System-1 Jury, and optional System-2 Advocates."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable

from courtroom.agents import build_prompt, default_mock_factory
from courtroom.docket import load_docket
from courtroom.guard_core import (
    _load_git_diff,
    check_python_syntax as _check_python_syntax,
    parse_unified_diff,
)
from courtroom.jury import (
    _SENSITIVE_PATH_TOKENS,
    JuryClient,
    analyze_diff_smells,
    classify_fast_track,
)
from courtroom.law import route_law
from courtroom.markdown_compiler import compile_plan_file
from courtroom.opus_client import (
    CourtClient,
    HostDelegationRequired,
    resolve_provider_and_model,
)
from courtroom.paths import is_governance_file, normalize_rel_path
from courtroom.replay_gate import check_blast_radius
from courtroom.schemas import validate_schema


def build_structured_diff_context(
    raw_diff: str,
    parsed: dict[str, Any],
    smells: list[dict[str, Any]],
    max_chars: int = 4000,
) -> str:
    """Build a bounded diff summary prioritizing files with smells or sensitive paths."""
    header_lines = ["# Diff File Summary"]
    for f in parsed.get("files", []):
        header_lines.append(f"- {f['path']} (+{f['added']}/-{f['removed']})")
    if smells:
        header_lines.append("\n# System-0 Smells")
        for s in smells[:10]:
            header_lines.append(f"- [{s['severity']}] {s['rule']}: {s['detail']}")
    header = "\n".join(header_lines) + "\n\n# Prioritized Hunks\n"
    if len(header) >= max_chars:
        return header[:max_chars]

    sections = [seg for seg in raw_diff.split("diff --git ") if seg.strip()]
    if not sections:
        return (header + raw_diff)[:max_chars]

    smell_files = {s["file"] for s in smells}

    def _priority(seg: str) -> tuple[int, str]:
        first_line = seg.splitlines()[0]
        parts = first_line.split()
        raw_b = parts[1] if len(parts) >= 2 else first_line
        path = normalize_rel_path(raw_b[2:] if raw_b.startswith("b/") else raw_b)
        is_smell = path in smell_files
        is_sens = any(tok in path.lower() for tok in _SENSITIVE_PATH_TOKENS)
        rank = 0 if is_smell else (1 if is_sens else 2)
        return (rank, path)

    ordered = sorted(sections, key=_priority)
    buf = header
    for seg in ordered:
        block = "diff --git " + seg
        remaining = max_chars - len(buf)
        if remaining <= 40:
            break
        if len(block) <= remaining:
            buf += block
        else:
            buf += block[: remaining - 24] + "\n...[diff truncated]\n"
            break
    return buf


def review_diff(
    diff_text: str | None = None,
    diff_file: str | Path | None = None,
    repo_root: str | Path = ".",
    staged: bool = False,
    law_dir: str | Path | None = None,
    plan_path: str | Path | None = None,
    docket_path: str | Path | None = None,
    auto_docket: bool = True,
    jury_backend: str = "host",
    provider: str = "host",
    model: str | None = None,
    deep: bool = False,
    budget_usd: float = 1.0,
    ledger_path: str | Path = ".courtroom_data/ledger.json",
    cache_dir: str | Path = ".courtroom_data/cache",
    jury: JuryClient | None = None,
    client: CourtClient | None = None,
    response_factory: Callable[..., Any] | None = None,
    include_governance: bool = False,
    include_untracked: bool = True,
) -> dict[str, Any]:
    """Run zero-setup adversarial diff review across System 0, System 1, and optional System 2."""
    if diff_text is not None:
        raw_diff = diff_text
    elif diff_file is not None:
        raw_diff = Path(diff_file).read_text(encoding="utf-8")
    else:
        raw_diff = _load_git_diff(repo_root, staged=staged, include_untracked=include_untracked)

    parsed = parse_unified_diff(raw_diff)

    # Load plan / docket context first so we know if governance files are explicitly part of plan
    blast_plan: dict[str, Any] | None = None
    forbidden_files: list[str] = []
    plan_goal: str | None = None
    explicit_gov_allowed = False
    if plan_path is not None:
        blast_plan = compile_plan_file(plan_path)
        forbidden_files = list((blast_plan.get("blast_radius") or {}).get("forbidden_files", []))
        plan_goal = str(blast_plan.get("goal", "") or "") or None
        allowed_list = (blast_plan.get("blast_radius") or {}).get("allowed_files", [])
        explicit_gov_allowed = any(is_governance_file(p) for p in allowed_list)
    else:
        resolved_docket: Path | None = None
        is_auto_docket = False
        if docket_path is not None:
            cand = Path(docket_path)
            if not cand.is_file() and not cand.is_absolute():
                alt = Path(repo_root) / cand
                if alt.is_file():
                    cand = alt
            if cand.is_file():
                resolved_docket = cand
        elif auto_docket and diff_text is None:
            cand = Path(repo_root) / ".courtroom_data" / "docket.json"
            if cand.is_file():
                resolved_docket = cand
                is_auto_docket = True

        if resolved_docket is not None:
            d_data = load_docket(resolved_docket)
            if (not is_auto_docket) or d_data.get("status") == "active":
                forbidden_files = list(d_data.get("forbidden_files", []))
                plan_goal = str(d_data.get("goal", "") or "") or None
                allowed_list = d_data.get("allowed_files", [])
                explicit_gov_allowed = any(is_governance_file(p) for p in allowed_list)
                blast_plan = {
                    "goal": d_data.get("goal", ""),
                    "blast_radius": {
                        "allowed_files": allowed_list,
                        "forbidden_files": forbidden_files,
                    },
                }

    # Filter out .courtroom_data/** always, and governance artifacts unless requested/planned
    filtered_files: list[dict[str, Any]] = []
    for f_entry in parsed["files"]:
        fpath = f_entry["path"]
        if fpath == ".courtroom_data" or fpath.startswith(".courtroom_data/"):
            continue
        if not include_governance and not explicit_gov_allowed and is_governance_file(fpath):
            continue
        filtered_files.append(f_entry)

    parsed = {
        "files": filtered_files,
        "changed_files": sorted({f["path"] for f in filtered_files if f.get("path")}),
        "total_added": sum(int(f["added"]) for f in filtered_files),
        "total_removed": sum(int(f["removed"]) for f in filtered_files),
        "total_diff_lines": sum(int(f["added"]) + int(f["removed"]) for f in filtered_files),
    }
    changed_files = parsed["changed_files"]
    if not changed_files:
        return {
            "verdict": "pass",
            "layer": "system_0_empty_diff",
            "changed_files": [],
            "diff_stats": parsed,
            "fast_track": {"fast_track": True, "recommended_tier": "layer_0_only", "reason": "No changed files."},
            "blast_radius_violations": [],
            "smells": [],
            "syntax_errors": [],
            "routed_law_meta": None,
            "jury": None,
            "challenges": [],
            "awaiting_host_review": False,
            "host_deep_review_prompts": [],
            "cost_usd": 0.0,
        }

    # Layer 0: Blast radius, diff smells, Python syntax check, and fast-track triage
    violations = check_blast_radius(blast_plan, changed_files, repo_root=repo_root) if blast_plan else []
    allowed_set = set(changed_files) | {"<diff>"}
    smells = [s for s in analyze_diff_smells(raw_diff, changed_files) if s["file"] in allowed_set]
    syntax_errors = _check_python_syntax(filtered_files, repo_root=repo_root)
    fast_track = classify_fast_track(
        changed_files,
        parsed["total_diff_lines"],
        forbidden_files=forbidden_files,
        repo_root=repo_root,
    )
    if violations:
        return {
            "verdict": "block",
            "layer": "system_0_blast_radius",
            "changed_files": changed_files,
            "diff_stats": parsed,
            "fast_track": fast_track,
            "blast_radius_violations": violations,
            "smells": smells,
            "syntax_errors": syntax_errors,
            "routed_law_meta": None,
            "jury": None,
            "challenges": [],
            "awaiting_host_review": False,
            "host_deep_review_prompts": [],
            "cost_usd": 0.0,
        }

    if syntax_errors:
        return {
            "verdict": "block",
            "layer": "system_0_syntax",
            "changed_files": changed_files,
            "diff_stats": parsed,
            "fast_track": fast_track,
            "blast_radius_violations": [],
            "smells": smells,
            "syntax_errors": syntax_errors,
            "routed_law_meta": None,
            "jury": None,
            "challenges": [],
            "awaiting_host_review": False,
            "host_deep_review_prompts": [],
            "cost_usd": 0.0,
        }

    critical_smells = [s for s in smells if s["severity"] == "critical"]
    if critical_smells:
        return {
            "verdict": "block",
            "layer": "system_0_smells",
            "changed_files": changed_files,
            "diff_stats": parsed,
            "fast_track": fast_track,
            "blast_radius_violations": [],
            "smells": smells,
            "syntax_errors": [],
            "routed_law_meta": None,
            "jury": None,
            "challenges": [],
            "awaiting_host_review": False,
            "host_deep_review_prompts": [],
            "cost_usd": 0.0,
        }

    # Sparse MoE Law routing
    summary = (
        f"Review git diff across {', '.join(changed_files[:10])} "
        f"(+{parsed['total_added']}/-{parsed['total_removed']} lines)"
    )
    routed_law_text = ""
    routed_law_meta: dict[str, Any] | None = None
    if law_dir is not None and Path(law_dir).is_dir():
        routed = route_law(
            law_dir,
            changed_files=changed_files,
            query=plan_goal or summary,
            active_only=True,
            include_disabled=False,
        )
        routed_law_text = routed["law_text"]
        routed_law_meta = {k: v for k, v in routed.items() if k != "law_text"}

    has_high_smells = any(s["severity"] == "high" for s in smells)
    if fast_track["fast_track"] and not deep and not has_high_smells:
        return {
            "verdict": "pass",
            "layer": "system_0_fast_track",
            "changed_files": changed_files,
            "diff_stats": parsed,
            "fast_track": fast_track,
            "blast_radius_violations": [],
            "smells": smells,
            "syntax_errors": [],
            "routed_law_meta": routed_law_meta,
            "jury": None,
            "challenges": [],
            "awaiting_host_review": False,
            "host_deep_review_prompts": [],
            "cost_usd": 0.0,
        }

    # Layer 1: System-1 Jury
    resolved_prov, resolved_mod = resolve_provider_and_model(
        requested_provider=provider,
        requested_model=model,
        role_tier="judge",
    )
    court_client = client or CourtClient(
        ledger_path=ledger_path,
        cache_dir=cache_dir,
        budget_usd=budget_usd,
        model=resolved_mod,
        provider=resolved_prov,
    )
    spend_before = court_client.current_spend()

    jury_client = jury or JuryClient(
        backend=jury_backend,
        ledger_path=ledger_path,
        cache_dir=cache_dir,
        budget_usd=budget_usd,
    )
    jury_spend_before = jury_client.client.current_spend() if hasattr(jury_client, "client") else 0.0

    structured_diff = build_structured_diff_context(raw_diff, parsed, smells, max_chars=4000)
    packet = {
        "mode": "software",
        "goal": plan_goal or summary,
        "changed_files": changed_files,
        "action_summary": summary,
        "diff_excerpt": structured_diff,
        "routed_law": routed_law_text[:2000],
    }
    jury_res = jury_client.evaluate_drift(packet, response_factory=response_factory)
    jury_spend_after = jury_client.client.current_spend() if hasattr(jury_client, "client") else 0.0

    # Layer 2: Optional Prosecutor + Public Defender on non-trivial diffs or deep review
    challenges: list[dict[str, Any]] = []
    host_deep_prompts: list[dict[str, Any]] = []
    awaiting_host = False
    should_run_deep = deep or (
        jury_res["action"] in ("block", "escalate_judge") and not fast_track["fast_track"]
    )
    if should_run_deep:
        factory = response_factory or (default_mock_factory if court_client.provider == "mock" else None)
        synthetic_plan = {
            "plan_id": "PLAN-000",
            "mode": "software",
            "goal": plan_goal or summary,
            "blast_radius": {"allowed_files": changed_files, "forbidden_files": forbidden_files},
            "items": [
                {
                    "id": "ITEM-1",
                    "title": f"Diff across {len(changed_files)} file(s)",
                    "change": summary,
                    "rationale": "Uncommitted diff review",
                    "evidence_ids": ["E1"],
                    "risks": [],
                    "verification": "Automated diff review",
                }
            ],
            "evidence": [
                {
                    "id": "E1",
                    "source": changed_files[0],
                    "finding": summary,
                }
            ],
        }
        for role in ("prosecutor", "public_defender"):
            sys_p, usr_p, schema_name = build_prompt(
                role,
                mode="software",
                law=routed_law_text or "(No law dir provided)",
                plan=synthetic_plan,
                diff_excerpt=structured_diff,
                smells=smells,
            )
            try:
                res = court_client.call(
                    role=role,
                    system_prompt=sys_p,
                    user_prompt=usr_p,
                    schema_name=schema_name,
                    response_factory=factory,
                )
                validated = validate_schema(res, "challenge")
                challenges.extend(validated.get("objections", []))
            except HostDelegationRequired as exc:
                awaiting_host = True
                host_deep_prompts.append(exc.packet)

    spend_after = court_client.current_spend()
    total_cost = round(
        max(0.0, spend_after - spend_before) + max(0.0, jury_spend_after - jury_spend_before),
        6,
    )

    if jury_res["action"] in ("block", "escalate_judge") or any(
        c.get("severity") == "blocking" for c in challenges
    ):
        verdict = "block"
    elif jury_res["action"] == "warn" or challenges or has_high_smells or awaiting_host:
        verdict = "warn"
    else:
        verdict = "pass"

    layer = (
        "system_2_awaiting_host"
        if awaiting_host
        else ("system_2_advocates" if challenges else "system_1_jury")
    )
    return {
        "verdict": verdict,
        "layer": layer,
        "changed_files": changed_files,
        "diff_stats": parsed,
        "fast_track": fast_track,
        "blast_radius_violations": [],
        "smells": smells,
        "syntax_errors": [],
        "routed_law_meta": routed_law_meta,
        "jury": jury_res,
        "challenges": challenges,
        "awaiting_host_review": awaiting_host,
        "host_deep_review_prompts": host_deep_prompts,
        "cost_usd": total_cost,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-setup adversarial review of a git diff.")
    parser.add_argument("--diff-file", default=None, help="Read unified diff from file instead of git diff.")
    parser.add_argument("--repo-root", default=".", help="Git repository root.")
    parser.add_argument(
        "--staged",
        action="store_true",
        help="Inspect staged changes only (git diff --cached); default checks staged + unstaged + untracked.",
    )
    parser.add_argument("--law-dir", default=None, help="Optional law directory for sparse MoE routing.")
    parser.add_argument("--plan", default=None, help="Optional PLAN-NNN file for blast-radius checks.")
    parser.add_argument("--docket", default=None, help="Optional active docket.json for blast-radius checks.")
    parser.add_argument(
        "--no-docket",
        dest="auto_docket",
        action="store_false",
        default=True,
        help="Do not auto-detect .courtroom_data/docket.json under --repo-root.",
    )
    parser.add_argument("--jury-provider", default="host", choices=["auto", "mock", "host", "llm", "jev"])
    parser.add_argument(
        "--provider",
        default="host",
        choices=["auto", "mock", "host", "bedrock", "anthropic", "openai", "openai_compat"],
    )
    parser.add_argument("--model", default=None)
    parser.add_argument("--deep", action="store_true", help="Run Prosecutor + Public Defender in addition to Jury.")
    parser.add_argument("--include-governance", action="store_true", help="Include governance files (plans/, SKILL.md) in diff checks.")
    parser.add_argument("--budget-usd", type=float, default=1.0)
    parser.add_argument("--ledger", default=".courtroom_data/ledger.json")
    parser.add_argument("--cache-dir", default=".courtroom_data/cache")
    parser.add_argument("--json", action="store_true", help="Output full JSON payload.")
    args = parser.parse_args(argv)

    result = review_diff(
        diff_file=args.diff_file,
        repo_root=args.repo_root,
        staged=args.staged,
        law_dir=args.law_dir,
        plan_path=args.plan,
        docket_path=args.docket,
        auto_docket=args.auto_docket,
        jury_backend=args.jury_provider,
        provider=args.provider,
        model=args.model,
        deep=args.deep,
        budget_usd=args.budget_usd,
        ledger_path=args.ledger,
        cache_dir=args.cache_dir,
        include_governance=args.include_governance,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"verdict={result['verdict']} layer={result['layer']} files={len(result['changed_files'])} "
            f"violations={len(result['blast_radius_violations'])} smells={len(result.get('smells', []))} cost=${result['cost_usd']:.4f}"
        )
        for v in result["blast_radius_violations"]:
            print(f"  BLOCK: {v}")
        for se in result.get("syntax_errors", []):
            print(f"  SYNTAX: {se['file']} ({se['error']})")
        for sm in result.get("smells", []):
            print(f"  SMELL [{sm['severity']}]: {sm['detail']}")
        if result["jury"]:
            print(f"  jury[{result['jury']['backend']}]: {result['jury']['reason']}")
        if result.get("awaiting_host_review"):
            print(
                f"  host_review: {len(result['host_deep_review_prompts'])} prompt packet(s) ready "
                "(re-run with --json to inspect)."
            )
    return 0 if result["verdict"] != "block" else 2


if __name__ == "__main__":
    raise SystemExit(main())
