"""Zero-dependency stdio JSON-RPC MCP server exposing Courtroom tools."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

from courtroom import __version__
from courtroom.blind_test import run_blind_test
from courtroom.closing import run_closing_hearing
from courtroom.contract import check_contract, create_contract
from courtroom.court import run_court_round
from courtroom.docket import check_checkpoint, check_completion_gate
from courtroom.evidence import verify_exhibit
from courtroom.law import assemble_law, route_law
from courtroom.jury import JuryClient
from courtroom.opus_client import CourtClient, resolve_provider_and_model
from courtroom.plan_court import challenge, judge
from courtroom.replay_gate import run_replay_gate
from courtroom.review_diff import review_diff

SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")
DEFAULT_PROTOCOL_VERSION = "2025-06-18"

SERVER_INSTRUCTIONS = (
    "Agent Courtroom is an adversarial verification and anti-drift governance harness for AI coding agents.\n\n"
    "Tool groups and cost behavior:\n"
    "- Read-only local checks ($0.00, no LLM): `court_verify_evidence` (verify quotes, Python AST / TS/JS symbols, and command receipts), "
    "`court_assemble_law` (load full repository rules), `court_route_law` (load O(1) file-scoped rules), and "
    "`court_replay_gate` (verify expected diff paths and allowed/forbidden file boundaries).\n"
    "- Everyday software workflow: start scoped tasks with `court_contract` (`action='create'`) or full plans (`court_challenge` -> `court_judge`); "
    "check active edits with `court_docket_checkpoint` or `court_review_diff`; run isolated spec-to-test verification with `court_blind_test`.\n"
    "- Batch evaluation & closing: run `court_trial_round` across manifest items followed by `court_closing` to record lessons.\n\n"
    "Host delegation & budget safety: when `provider='auto'` and no external API key is configured, LLM tools safely emit "
    "`awaiting_host_review` prompt packets at $0.00 spend (or invoke MCP `sampling/createMessage` if supported by the client). "
    "Paid LLM calls enforce the `budget_usd` cap before execution and raise `BudgetExceededError` (returned with `isError=true`) if exceeded."
)

_PROVIDER_ENUM = ["auto", "host", "mock", "anthropic", "openai", "openai_compat", "bedrock"]
_JURY_BACKEND_ENUM = ["auto", "host", "llm", "jev", "mock"]
MINIMAL_TOOL_NAMES = frozenset({"court_review_diff", "court_contract", "court_blind_test"})


def _llm_params(default_budget: float = 5.0) -> dict[str, dict[str, Any]]:
    """Shared optional LLM provider, model, budget, cache, and ledger schema properties."""
    return {
        "budget_usd": {
            "type": "number",
            "minimum": 0.0,
            "default": default_budget,
            "description": f"Maximum allowed USD spend for this call before aborting with BudgetExceededError (default: {default_budget}).",
        },
        "provider": {
            "type": "string",
            "enum": _PROVIDER_ENUM,
            "default": "auto",
            "description": "LLM backend: 'auto' detects configured API keys or falls back to zero-spend 'host' prompt delegation; 'mock' runs deterministic $0.00 offline output.",
        },
        "model": {
            "type": "string",
            "description": "Optional provider-specific model identifier override (defaults to the active provider's standard judge/adversary model).",
        },
        "ledger_path": {
            "type": "string",
            "default": ".courtroom_data/ledger.json",
            "description": "Path to the JSON spend ledger file updated with call token and cost records.",
        },
        "cache_dir": {
            "type": "string",
            "default": ".courtroom_data/cache",
            "description": "Directory for SHA-256 disk response caching ($0.00 on cache hits).",
        },
    }


def _annotations(
    title: str,
    *,
    read_only: bool,
    idempotent: bool,
    open_world: bool,
) -> dict[str, Any]:
    return {
        "title": title,
        "readOnlyHint": read_only,
        "destructiveHint": False,
        "idempotentHint": idempotent,
        "openWorldHint": open_world,
    }


def _out_schema(props: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "additionalProperties": True,
    }


MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "court_verify_evidence",
        "description": (
            "Verify a single evidence exhibit deterministically in pure Python ($0.00, no LLM) against source files or saved SHA-256 command receipts. "
            "Read-only and side-effect-free; inspects quote text, Python AST or TypeScript/JavaScript symbols and line ranges, or command receipt JSONs. "
            "Returns a structured result with `status` set to `'VERIFIED'` or `'UNVERIFIED'` and an explanation `reason` on mismatches (sets `isError=true` only if `exhibit` is missing or malformed). "
            "Use this to fact-check specific citations; use `court_replay_gate` to compare baseline vs. candidate diff outputs, or `court_review_diff` to scan a git patch."
        ),
        "annotations": _annotations("Verify Evidence Exhibit", read_only=True, idempotent=True, open_world=False),
        "inputSchema": {
            "type": "object",
            "properties": {
                "exhibit": {
                    "type": "object",
                    "description": "Evidence exhibit object specifying a file quote, AST/symbol reference, or command receipt to verify.",
                    "properties": {
                        "id": {"type": "string", "description": "Identifier for this exhibit (for example 'E1')."},
                        "source": {"type": "string", "description": "Relative file path or source document ID containing the quoted text."},
                        "quote": {"type": "string", "description": "Verbatim substring expected to appear in `source` (normalized for whitespace)."},
                        "ast_ref": {"type": "string", "description": "Python or JS/TS reference formatted as `path/to/file.py:SymbolName` or `path/to/file.py:10-25`."},
                        "command": {"type": "string", "description": "Shell command string previously recorded via `courtroom bailiff run`."},
                        "exit_code": {"type": "integer", "description": "Expected process exit code for a command exhibit (defaults to 0 when omitted)."},
                        "receipt_path": {"type": "string", "description": "Optional path to a `.courtroom_data/exhibits/<sha256>.json` receipt file."},
                        "output_sha256": {"type": "string", "description": "Optional SHA-256 hex digest of recorded stdout/stderr for receipt verification."},
                        "finding": {"type": "string", "description": "Optional prose summary accompanying the exhibit."},
                    },
                    "additionalProperties": True,
                },
                "repo_root": {
                    "type": "string",
                    "description": "Repository root directory used to resolve relative `source`, `ast_ref`, and receipt paths (required when verifying files on disk without `source_lookup`).",
                },
                "source_lookup": {
                    "type": "object",
                    "description": "Optional in-memory mapping of `{source_id: text}` used to verify quote exhibits without reading files from disk.",
                    "additionalProperties": {"type": "string"},
                },
                "require_receipt": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, command exhibits must match a recorded `.courtroom_data/exhibits/<sha256>.json` receipt file on disk to pass.",
                },
            },
            "required": ["exhibit"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "id": {"type": "string", "description": "Exhibit identifier echoed from the input."},
                "status": {"type": "string", "description": "Verification status: 'VERIFIED' or 'UNVERIFIED'."},
                "reason": {"type": "string", "description": "Human-readable verification summary or failure reason."},
                "quote": {"type": "string", "description": "Verified or checked quote text if applicable."},
                "command": {"type": "string", "description": "Command string if checking a command exhibit."},
                "exit_code": {"type": "integer", "description": "Recorded command exit code when present."},
                "receipt_verified": {"type": "boolean", "description": "Whether a cryptographic command receipt on disk matched."},
            }
        ),
    },
    {
        "name": "court_assemble_law",
        "description": (
            "Load and format the complete repository Law text from `law_dir` ($0.00, read-only, no LLM). "
            "Reads `owner_decisions.md`, `CASE_LAW.json`, enabled rules from `rulebook.json`, and `conventions.md` without modifying files. "
            "Returns the full assembled `law` string; raises an error (`isError=true`) if `law_dir` or required law files cannot be read. "
            "Use this only when the full rulebook is needed (small rulebooks or audits); prefer `court_route_law` during normal coding tasks to keep context O(1) and omit superseded rulings."
        ),
        "annotations": _annotations("Assemble Full Law", read_only=True, idempotent=True, open_world=False),
        "inputSchema": {
            "type": "object",
            "properties": {
                "law_dir": {
                    "type": "string",
                    "description": "Path to the directory containing `owner_decisions.md`, `CASE_LAW.json`, `rulebook.json`, and `conventions.md`.",
                },
            },
            "required": ["law_dir"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "law": {"type": "string", "description": "Complete formatted text combining all Parts 0-3 Law sources in priority order."},
            }
        ),
    },
    {
        "name": "court_route_law",
        "description": (
            "Retrieve only the active, file-scoped repository rules, precedents, and episodic lessons relevant to your current edits under an O(1) character budget ($0.00, read-only, no LLM). "
            "Purely read-only; omits `[SUPERSEDED]` owner decisions and scores rules by path glob and keyword match against `changed_files` and `query`. "
            "Returns bounded `law_text`, matched IDs, and estimated token usage (sets `isError=true` if `law_dir` is invalid). "
            "Use this by default before planning or editing; use `court_assemble_law` only when you explicitly require every active rule and decision unpruned."
        ),
        "annotations": _annotations("Route Sparse Law", read_only=True, idempotent=True, open_world=False),
        "inputSchema": {
            "type": "object",
            "properties": {
                "law_dir": {
                    "type": "string",
                    "description": "Path to the governance `law/` directory.",
                },
                "changed_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of relative file paths being modified; used to activate matching scoped rules and precedents.",
                },
                "query": {
                    "type": "string",
                    "description": "Task goal or search keywords used to rank relevant precedents and episodic lessons.",
                },
                "top_k": {
                    "type": "integer",
                    "minimum": 1,
                    "default": 6,
                    "description": "Maximum number of scoped rules and precedents to include after global invariants.",
                },
                "active_only": {
                    "type": "boolean",
                    "default": True,
                    "description": "When true, exclude `[SUPERSEDED]` entries from `owner_decisions.md` in the returned text.",
                },
                "include_disabled": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, also include non-binding `DISABLED` rule proposals for inspection.",
                },
                "max_chars": {
                    "type": "integer",
                    "minimum": 200,
                    "default": 8000,
                    "description": "Hard character ceiling on the returned `law_text` packet to enforce O(1) prompt size.",
                },
            },
            "required": ["law_dir"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "law_text": {"type": "string", "description": "Bounded prompt-ready text of global invariants plus Top-K matched rules and lessons."},
                "estimated_tokens": {"type": "integer", "description": "Approximate token count of `law_text`."},
                "selected_rule_ids": {"type": "array", "items": {"type": "string"}, "description": "Enabled rule IDs selected for this context."},
                "selected_precedent_ids": {"type": "array", "items": {"type": "string"}, "description": "Precedent IDs selected for this context."},
            }
        ),
    },
    {
        "name": "court_challenge",
        "description": (
            "Run an adversarial Prosecutor (risk/correctness) and Public Defender (simplicity/YAGNI) challenge against an implementation plan before coding begins. "
            "Verifies cited plan evidence via the Bailiff first, then writes either a `.challenge.json` file or (when `provider='auto'` with no API key) a `.host_challenge_request.json` prompt packet (`status='awaiting_host_review'`) at $0.00, updating `ledger_path` and `cache_dir` for paid runs. "
            "Raises `isError=true` if the plan file is invalid or `budget_usd` would be exceeded. "
            "Run this before `court_judge`; for smaller brownfield tasks that do not need multi-file plan hearings, use `court_contract` instead."
        ),
        "annotations": _annotations("Challenge Implementation Plan", read_only=False, idempotent=False, open_world=True),
        "inputSchema": {
            "type": "object",
            "properties": {
                "plan_path": {
                    "type": "string",
                    "description": "Path to the implementation plan file (`.json`, `.md`, or `.yaml`) containing items, blast radius, and `E#` evidence exhibits.",
                },
                "law_dir": {
                    "type": "string",
                    "description": "Path to the repository `law/` directory providing active rules and precedents.",
                },
                "repo_root": {
                    "type": "string",
                    "description": "Repository root path used by the Bailiff to verify file quotes, AST symbols, and command receipts.",
                },
                "out_path": {
                    "type": "string",
                    "description": "Optional output path for the generated challenge artifact (defaults to `<plan_stem>.challenge.json`).",
                },
                "full_law": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, bypass O(1) sparse law routing and pass the entire active rulebook.",
                },
                **_llm_params(default_budget=5.0),
            },
            "required": ["plan_path", "law_dir"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "plan_id": {"type": "string", "description": "Plan identifier from the input plan file."},
                "status": {"type": "string", "description": "Set to `'awaiting_host_review'` when returning isolated host subagent prompts, or omitted when completed directly."},
                "objections": {"type": "array", "items": {"type": "object"}, "description": "List of Prosecutor and Public Defender objections (empty while awaiting host review)."},
                "bailiff_evidence_audit": {"type": "array", "items": {"type": "object"}, "description": "Deterministic Bailiff verification status for every `E#` exhibit cited in the plan."},
                "request_path": {"type": "string", "description": "Path to the host challenge request JSON when awaiting host subagent evaluation."},
            }
        ),
    },
    {
        "name": "court_judge",
        "description": (
            "Adjudicate an implementation plan against its challenges and written rebuttal, enforcing deterministic Bailiff evidence gates and optionally creating an anti-drift `docket.json`. "
            "Any defended item or plan citing `UNVERIFIED` evidence is deterministically rejected (`overall='rejected'`) across all providers before approving scope; writes `.verdict.json` (or `.host_judge_request.json` when awaiting host subagent evaluation) and optionally `docket_path`. "
            "Sets `isError=true` if input files fail validation or `budget_usd` is exceeded. "
            "Prerequisite: run `court_challenge` and author a rebuttal file first; use `court_contract` if you only need a lightweight file-boundary contract."
        ),
        "annotations": _annotations("Judge Implementation Plan", read_only=False, idempotent=False, open_world=True),
        "inputSchema": {
            "type": "object",
            "properties": {
                "plan_path": {"type": "string", "description": "Path to the implementation plan file (`.json`, `.md`, or `.yaml`)."},
                "rebuttal_path": {"type": "string", "description": "Path to the rebuttal file responding to every `major` objection with amendments or `VERIFIED` evidence IDs."},
                "challenge_path": {"type": "string", "description": "Path to the `.challenge.json` artifact produced by `court_challenge` or `plan record-challenge`."},
                "law_dir": {"type": "string", "description": "Path to the repository `law/` directory."},
                "repo_root": {"type": "string", "description": "Repository root path for deterministic Bailiff evidence verification."},
                "docket_path": {
                    "type": "string",
                    "description": "Optional path to auto-create the active Task Docket JSON (`docket.json`) when the plan is approved.",
                },
                "out_path": {
                    "type": "string",
                    "description": "Optional output path for the verdict file (defaults to `<plan_stem>.verdict.json`).",
                },
                "full_law": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, inject the full active Law instead of O(1) sparse file-scoped Law.",
                },
                **_llm_params(default_budget=5.0),
            },
            "required": ["plan_path", "rebuttal_path", "challenge_path", "law_dir"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "plan_id": {"type": "string", "description": "Evaluated plan identifier."},
                "overall": {"type": "string", "description": "Verdict outcome: `'approved'`, `'approved_with_conditions'`, `'rejected'`, or `'awaiting_host_review'`."},
                "item_rulings": {"type": "array", "items": {"type": "object"}, "description": "Per-item verdicts and binding conditions."},
                "binding_conditions": {"type": "array", "items": {"type": "string"}, "description": "Conditions that must hold during implementation."},
                "new_precedents": {"type": "array", "items": {"type": "object"}, "description": "Any new case-law precedents recorded from this ruling."},
            }
        ),
    },
    {
        "name": "court_replay_gate",
        "description": (
            "Verify deterministic pipeline output diffs and file blast-radius compliance between baseline and candidate JSON artifacts ($0.00, read-only, no LLM). "
            "Reads JSON/plan files on disk without mutating state, checking whether diffs match `expectations` and whether `changed_files` stay inside the plan's `allowed_files`/`forbidden_files`. "
            "Returns structured results with `passed` (`true`/`false`), `unpredicted_diffs`, and `blast_radius_violations` (`isError=true` only on unreadable files). "
            "Use this for comparing JSON extraction outputs against a baseline; use `court_review_diff` for git unified diffs or `court_docket_checkpoint` during live code edits."
        ),
        "annotations": _annotations("Run Replay & Blast-Radius Gate", read_only=True, idempotent=True, open_world=False),
        "inputSchema": {
            "type": "object",
            "properties": {
                "baseline_path": {"type": "string", "description": "Path to the reference baseline JSON artifact."},
                "candidate_path": {"type": "string", "description": "Path to the newly generated candidate JSON artifact."},
                "expectations": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Expected field transitions formatted as `DOC_ID.field=VALUE` (for example `DOC-001.status=GRANTED`).",
                },
                "plan_path": {
                    "type": "string",
                    "description": "Optional approved plan file whose `blast_radius` (`allowed_files`/`forbidden_files`) validates `changed_files`.",
                },
                "changed_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of relative file paths touched during the run, checked against `plan_path` blast radius.",
                },
            },
            "required": ["baseline_path", "candidate_path"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "passed": {"type": "boolean", "description": "True when all expectations matched, no unpredicted diffs appeared, and zero blast-radius violations occurred."},
                "total_diffs": {"type": "integer", "description": "Total field-level differences detected between baseline and candidate."},
                "expected_matched": {"type": "array", "items": {"type": "string"}, "description": "Expectations that matched the candidate diff."},
                "missing_expectations": {"type": "array", "items": {"type": "string"}, "description": "Declared expectations that were not satisfied."},
                "unpredicted_diffs": {"type": "array", "items": {"type": "object"}, "description": "Unexpected changes outside `expectations`."},
                "blast_radius_violations": {"type": "array", "items": {"type": "string"}, "description": "Changed files violating `allowed_files` or `forbidden_files`."},
            }
        ),
    },
    {
        "name": "court_trial_round",
        "description": (
            "Run blinded adversarial evaluation trials comparing Party A candidate outputs against an independent Party B across a manifest corpus, grounded in Bailiff verification and active Law. "
            "Provenance labels are stripped and A/B slots randomized on non-mock runs; writes per-item JSON trials and `summary.json` into `out_dir`, updating `ledger_path` and `cache_dir`. "
            "Sets `isError=true` on missing manifests or `budget_usd` exhaustion. "
            "Use this for multi-item batch/pipeline evaluations (`mode='pipeline'`); for software code verification against specs, prefer `court_blind_test` followed by `court_review_diff`."
        ),
        "annotations": _annotations("Run Blinded Trial Round", read_only=False, idempotent=False, open_world=True),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ours_path": {"type": "string", "description": "Path to Party A's candidate outputs JSON file."},
                "manifest_path": {"type": "string", "description": "Path to the evaluation manifest JSON listing sample items and source paths."},
                "law_dir": {"type": "string", "description": "Path to the repository `law/` directory."},
                "out_dir": {"type": "string", "description": "Output directory where trial records and `summary.json` will be written."},
                "reuse_b_dir": {
                    "type": "string",
                    "description": "Optional prior round directory from which to reuse independent Party B outputs instead of re-generating them.",
                },
                "previous_round_dir": {
                    "type": "string",
                    "description": "Optional previous round directory used to track deltas and baseline stability.",
                },
                "appeals_path": {
                    "type": "string",
                    "description": "Optional JSON file containing grounded appeals for contested items.",
                },
                "mode": {
                    "type": "string",
                    "enum": ["pipeline", "software", "architecture"],
                    "default": "pipeline",
                    "description": "Evaluation jurisdiction mode (`pipeline`, `software`, or `architecture`).",
                },
                **_llm_params(default_budget=5.0),
            },
            "required": ["ours_path", "manifest_path", "law_dir", "out_dir"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "round_id": {"type": "string", "description": "Round directory identifier."},
                "mode": {"type": "string", "description": "Jurisdiction mode evaluated."},
                "total_docs": {"type": "integer", "description": "Total manifest items evaluated."},
                "agreements": {"type": "integer", "description": "Count of items where Party A and Party B agreed."},
                "contested": {"type": "integer", "description": "Count of disputed items sent to adversarial trial."},
                "party_a_losses": {"type": "array", "items": {"type": "string"}, "description": "Item IDs ruled against Party A."},
                "round_cost_usd": {"type": "number", "description": "Actual USD spent during this round ($0.00 on mock/host/cache hits)."},
                "simulated_cost_usd": {"type": "number", "description": "Estimated simulated cost when running with `provider='mock'`."},
                "baseline_check": {"type": "string", "description": "Baseline stability status summary."},
            }
        ),
    },
    {
        "name": "court_closing",
        "description": (
            "Convene a closing hearing over grouped losses from a completed trial round (`round_dir`) and a submitted `ClosingBrief` (`brief_path`), distilling recurring fixes into `MEMORY_INDEX.json`. "
            "Writes `closing_verdict.json` (or `host_closing_request.json` when awaiting host delegation) inside `round_dir`, optionally appends to `tracker_path`, and updates scoped episodic memory in `law_dir`. "
            "Sets `isError=true` if the brief fails schema validation or `budget_usd` is exceeded. "
            "Prerequisite: run `court_trial_round` first; do not call this for single-diff git reviews (use `court_review_diff`)."
        ),
        "annotations": _annotations("Run Closing Hearing", read_only=False, idempotent=False, open_world=True),
        "inputSchema": {
            "type": "object",
            "properties": {
                "round_dir": {"type": "string", "description": "Completed trial round directory containing `summary.json` and trial JSONs."},
                "brief_path": {"type": "string", "description": "Path to the structured closing brief JSON (`BRIEF.json`) grouping `party_a_losses` by root cause."},
                "law_dir": {"type": "string", "description": "Path to the repository `law/` directory where distilled lessons are recorded."},
                "tracker_path": {"type": "string", "description": "Optional path to `tracker.md` to append the closing decision summary."},
                **_llm_params(default_budget=5.0),
            },
            "required": ["round_dir", "brief_path", "law_dir"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "round_id": {"type": "string", "description": "Evaluated trial round identifier."},
                "decision": {"type": "string", "description": "Closing verdict: `'continue'` or `'consensus'` (present when judgment completed)."},
                "status": {"type": "string", "description": "Set to `'awaiting_host_review'` when emitting a host delegation prompt packet."},
                "require_fix": {"type": "array", "items": {"type": "object"}, "description": "Ordered list of required rule or code follow-up actions."},
                "summary": {"type": "string", "description": "Judge's closing rationale summary."},
            }
        ),
    },
    {
        "name": "court_docket_checkpoint",
        "description": (
            "Enforce Task Docket file boundaries (`allowed_files` / `forbidden_files`), diff-smell scans, retry circuit breakers, and task completion gates against an active `docket.json`. "
            "Updates `docket_path` in place with event history and failure counts (`$0.00` locally unless `jury_backend` invokes a paid LLM); when `check_completion=true`, checks whether all docket items are verified/done before finishing. "
            "Returns structured `action` (`'pass'`, `'warn'`, or `'block'`) with exact `violations` or `open_items`; sets `isError=true` only if `docket_path` is missing or unreadable. "
            "Use this mid-task when tracking an approved plan or contract; use `court_review_diff` when no `docket.json` exists."
        ),
        "annotations": _annotations("Enforce Docket Checkpoint", read_only=False, idempotent=False, open_world=True),
        "inputSchema": {
            "type": "object",
            "properties": {
                "docket_path": {
                    "type": "string",
                    "description": "Path to the active `docket.json` created by `court_judge` or `court_contract`.",
                },
                "changed_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Relative paths of files modified or about to be edited; validated against docket blast radius.",
                },
                "action_summary": {
                    "type": "string",
                    "default": "",
                    "description": "Short 1-line summary of the current edit or action for drift evaluation.",
                },
                "law_dir": {
                    "type": "string",
                    "description": "Optional path to `law/` so `route_law` can supply file-scoped invariants when `jury_backend` is enabled.",
                },
                "jury_backend": {
                    "type": "string",
                    "enum": ["none", *_JURY_BACKEND_ENUM],
                    "default": "none",
                    "description": "Optional Jury drift-scoring backend: `'none'` runs deterministic $0.00 local checks only; `'host'`/`'auto'`/`'llm'`/`'jev'`/`'mock'` enable Jury checks.",
                },
                "diff_text": {
                    "type": "string",
                    "default": "",
                    "description": "Optional unified diff snippet scanned for test skips, type suppressions, deleted assertions, secrets, and Python syntax errors.",
                },
                "check_completion": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, run the completion gate verifying zero open docket items remain and the circuit breaker is not halted.",
                },
            },
            "required": ["docket_path"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "action": {"type": "string", "description": "Checkpoint outcome: `'pass'`, `'warn'`, or `'block'`."},
                "layer": {"type": "string", "description": "Guardrail layer that produced the decision (for example `'system_0_blast_radius'`)."},
                "violations": {"type": "array", "items": {"type": "string"}, "description": "List of blast-radius, smell, or syntax violations detected."},
                "passed": {"type": "boolean", "description": "Completion-gate pass flag (returned when `check_completion=true`)."},
                "open_items": {"type": "array", "items": {"type": "string"}, "description": "Remaining incomplete docket item IDs (when `check_completion=true`)."},
                "halted": {"type": "boolean", "description": "True if consecutive failures tripped the docket circuit breaker."},
                "cost_usd": {"type": "number", "description": "LLM spend incurred ($0.00 for deterministic or host/mock checks)."},
            }
        ),
    },
    {
        "name": "court_jury_evaluate",
        "description": (
            "Score whether a proposed or in-progress code edit stays aligned with the task goal without scope creep using the pluggable Jury evaluator. "
            "Auto-detects zero-key host heuristics (`backend='host'`), fast single-key LLM, local Ollama, opt-in Jev SDK, or offline `mock`, updating ledger/cache on paid calls without modifying repository source files. "
            "Returns calibrated `on_track`, `scope_creep`, `drift_type`, and `action` (`'pass'`, `'warn'`, `'block'`, or `'escalate_judge'`). "
            "Use this for direct scoring of a custom JSON context `packet`; prefer `court_review_diff` for git patches or `court_docket_checkpoint` for docket-tracked edits."
        ),
        "annotations": _annotations("Evaluate Task Drift (Jury)", read_only=False, idempotent=False, open_world=True),
        "inputSchema": {
            "type": "object",
            "properties": {
                "packet": {
                    "type": "object",
                    "description": "Compact context packet describing the goal, modified files, and diff excerpt to evaluate for drift.",
                    "properties": {
                        "goal": {"type": "string", "description": "Approved task goal or plan objective."},
                        "changed_files": {"type": "array", "items": {"type": "string"}, "description": "List of modified relative file paths."},
                        "action_summary": {"type": "string", "description": "Short summary of what this edit does."},
                        "diff_excerpt": {"type": "string", "description": "Bounded unified diff snippet."},
                        "routed_law": {"type": "string", "description": "Optional O(1) scoped Law invariants."},
                        "mode": {"type": "string", "enum": ["software", "architecture", "pipeline"], "description": "Jurisdiction mode."},
                        "open_items": {"type": "array", "items": {"type": "string"}, "description": "Remaining open Task Docket items."},
                    },
                    "additionalProperties": True,
                },
                "backend": {
                    "type": "string",
                    "enum": _JURY_BACKEND_ENUM,
                    "default": "auto",
                    "description": "Jury backend selector (`'auto'`, `'host'`, `'llm'`, `'jev'`, or `'mock'`).",
                },
                "on_track_threshold": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.0,
                    "default": 0.70,
                    "description": "Minimum `on_track` score (0.0-1.0) required to pass without warning/escalation.",
                },
                "scope_creep_threshold": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.0,
                    "default": 0.65,
                    "description": "Maximum `scope_creep` score (0.0-1.0) allowed before flagging off-task edits.",
                },
                "budget_usd": {
                    "type": "number",
                    "minimum": 0.0,
                    "default": 2.0,
                    "description": "Maximum allowed USD spend if a paid LLM backend is selected.",
                },
            },
            "required": ["packet"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "backend": {"type": "string", "description": "Resolved Jury backend (`host`, `llm`, `jev`, or `mock`)."},
                "on_track": {"type": "number", "description": "Alignment score from 0.0 (off-task) to 1.0 (fully aligned)."},
                "scope_creep": {"type": "number", "description": "Scope-creep probability from 0.0 to 1.0."},
                "drift_type": {"type": "string", "description": "Classification: `aligned`, `tangential_refactor`, `gold_plating`, `stuck_loop`, or `law_violation`."},
                "risk_level": {"type": "string", "description": "Severity level: `low`, `medium`, `high`, or `critical`."},
                "confidence": {"type": "number", "description": "Evaluator confidence score (0.0-1.0)."},
                "action": {"type": "string", "description": "Recommended action: `pass`, `warn`, `block`, or `escalate_judge`."},
                "reason": {"type": "string", "description": "Concise explanation of the ruling."},
            }
        ),
    },
    {
        "name": "court_review_diff",
        "description": (
            "Review a unified diff or git working-tree/staged changes (including untracked files) for anti-cheating diff smells, Python syntax errors (`ast.parse`), file blast-radius violations, and optional adversarial review. "
            "Runs local deterministic checks at $0.00 across staged + unstaged + untracked changes by default, auto-detects active `.courtroom_data/docket.json`, and defaults `jury_backend` and `provider` to local-only `'host'` so diffs never leave the machine unless `'auto'` or an LLM provider is explicitly chosen (use project linters or `court_verify_evidence` for non-Python syntax/symbols). "
            "Returns `verdict` (`'pass'`, `'warn'`, or `'block'`), `smells`, `syntax_errors`, `blast_radius_violations`, and `cost_usd` while never mutating repo source files."
        ),
        "annotations": _annotations("Review Git Diff", read_only=False, idempotent=False, open_world=True),
        "inputSchema": {
            "type": "object",
            "properties": {
                "diff_text": {
                    "type": "string",
                    "description": "Raw unified diff string to inspect directly; takes precedence over `diff_file` and git working-tree lookup.",
                },
                "diff_file": {
                    "type": "string",
                    "description": "Path to a saved `.diff`/`.patch` file; used when `diff_text` is omitted.",
                },
                "repo_root": {
                    "type": "string",
                    "default": ".",
                    "description": "Git repository root directory used to read uncommitted/staged changes when neither `diff_text` nor `diff_file` is supplied.",
                },
                "staged": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true and reading from git, inspect staged changes (`git diff --cached`) only; default checks staged + unstaged + untracked changes.",
                },
                "law_dir": {
                    "type": "string",
                    "description": "Optional path to `law/` for O(1) sparse rule injection during Jury and deep review.",
                },
                "plan_path": {
                    "type": "string",
                    "description": "Optional plan file supplying `allowed_files`/`forbidden_files` for blast-radius checking when no docket is provided.",
                },
                "docket_path": {
                    "type": "string",
                    "description": "Optional active `docket.json` path supplying blast-radius boundaries (auto-detected from `.courtroom_data/docket.json` when omitted).",
                },
                "auto_docket": {
                    "type": "boolean",
                    "default": True,
                    "description": "Auto-detect active `.courtroom_data/docket.json` under `repo_root` when `plan_path` and `docket_path` are omitted.",
                },
                "jury_backend": {
                    "type": "string",
                    "enum": _JURY_BACKEND_ENUM,
                    "default": "host",
                    "description": "Jury drift evaluator backend (`'host'` default for local zero-egress review, or `'auto'`, `'llm'`, `'jev'`, `'mock'`).",
                },
                "provider": {
                    "type": "string",
                    "enum": _PROVIDER_ENUM,
                    "default": "host",
                    "description": "LLM provider for optional deep Prosecutor/Defender challenge (`'host'` default for local zero-egress prompts, or explicit provider).",
                },
                "model": {
                    "type": "string",
                    "description": "Optional model override for deep review.",
                },
                "deep": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, force Prosecutor + Public Defender review even on small diffs (emits host prompts if no API key is present).",
                },
                "include_governance": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true, include harness config files (`.claude/`, `.cursor/`, `.agents/`, `plans/`, `SKILL.md`) in diff checks instead of filtering them.",
                },
                "budget_usd": {
                    "type": "number",
                    "minimum": 0.0,
                    "default": 1.0,
                    "description": "Maximum allowed USD spend if paid Jury/Advocate calls execute (default: 1.0).",
                },
            },
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "verdict": {"type": "string", "description": "Overall review result: `'pass'`, `'warn'`, or `'block'`."},
                "layer": {"type": "string", "description": "Stopping layer (for example `'system_0_fast_track'`, `'system_0_smells'`, `'system_0_blast_radius'`, or `'system_2_awaiting_host'`)."},
                "changed_files": {"type": "array", "items": {"type": "string"}, "description": "Normalized list of changed files inspected."},
                "blast_radius_violations": {"type": "array", "items": {"type": "string"}, "description": "Detected out-of-scope or forbidden file modifications."},
                "smells": {"type": "array", "items": {"type": "object"}, "description": "Detected anti-cheating or security smells (`.skip`, `@ts-ignore`, `as any`, deleted assertions, secrets)."},
                "syntax_errors": {"type": "array", "items": {"type": "object"}, "description": "Python syntax errors detected in changed files."},
                "awaiting_host_review": {"type": "boolean", "description": "True when deep review emitted host subagent prompt packets instead of calling a paid API."},
                "cost_usd": {"type": "number", "description": "Actual USD spent ($0.00 on System-0, mock, or host runs)."},
            }
        ),
    },
    {
        "name": "court_blind_test",
        "description": (
            "Run isolated black-box spec-to-test verification in software repositories in three sequential actions (`prepare`, `generate`, `verify`). "
            "`prepare` extracts ONLY public interfaces and spec criteria into `.courtroom_data/blind_test_request.json` without exposing implementation bodies or existing tests; `generate` calls an LLM (or returns host prompts) and optionally writes `write_test_path`; `verify` executes `test_command` and saves a SHA-256 command receipt in `.courtroom_data/exhibits/`. "
            "Returns structured isolation status, generated test metadata, or command verification results (`isError=true` if required paths/commands are invalid or `budget_usd` is exceeded). "
            "Use `prepare` -> `generate` -> `verify` for independent testing of new features; use `court_trial_round` for manifest data pipelines."
        ),
        "annotations": _annotations("Blind Spec-to-Test Runner", read_only=False, idempotent=False, open_world=True),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["prepare", "generate", "verify"],
                    "description": "Lifecycle phase: `'prepare'` creates an isolated interface-only prompt packet; `'generate'` produces tests via LLM (or host fallback); `'verify'` executes `test_command` and records a SHA-256 Bailiff receipt.",
                },
                "spec_path": {
                    "type": "string",
                    "description": "Path to the spec, `contract.yaml`, or `PLAN-NNN` file (required for `action='prepare'` or `'generate'`).",
                },
                "interface_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Source files from which ONLY public interfaces/signatures are extracted (implementation bodies are stripped).",
                },
                "law_dir": {
                    "type": "string",
                    "description": "Optional path to `law/` for injecting file-scoped invariants into the blind test prompt.",
                },
                "repo_root": {
                    "type": "string",
                    "default": ".",
                    "description": "Repository root path used to resolve files and confine generated test paths.",
                },
                "acceptance_criteria": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Explicit behavioral acceptance criteria for the blind tester to assert.",
                },
                "test_command": {
                    "type": "string",
                    "description": "Test shell command executed via the Bailiff (`required` for `action='verify'`, optional post-generation run in `'generate'`).",
                },
                "write_test_path": {
                    "type": "string",
                    "description": "Optional relative destination inside `repo_root` where `action='generate'` writes the generated blind test file.",
                },
                "provider": {
                    "type": "string",
                    "enum": _PROVIDER_ENUM,
                    "default": "auto",
                    "description": "LLM backend for `action='generate'`; `'auto'` without keys falls back cleanly to `'awaiting_host_generation'`.",
                },
                "model": {
                    "type": "string",
                    "description": "Optional model identifier override for `action='generate'`.",
                },
                "budget_usd": {
                    "type": "number",
                    "minimum": 0.0,
                    "default": 2.0,
                    "description": "Maximum USD spend permitted when `action='generate'` calls a paid LLM.",
                },
            },
            "required": ["action"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "status": {"type": "string", "description": "Outcome status (`awaiting_host_generation`, `generated`, `VERIFIED`, or `UNVERIFIED`)."},
                "implementation_isolated": {"type": "boolean", "description": "True when only public interfaces/specs were exposed without implementation bodies."},
                "request_path": {"type": "string", "description": "Path to `.courtroom_data/blind_test_request.json` when prepared for host generation."},
                "written_test_path": {"type": "string", "description": "Path where generated blind test code was saved, if requested."},
                "passed": {"type": "boolean", "description": "True when `test_command` exited with code 0 (returned by `action='verify'`)."},
                "exit_code": {"type": "integer", "description": "Executed test command exit code (when `verify` runs)."},
                "output_sha256": {"type": "string", "description": "SHA-256 digest of the blind test command output."},
                "receipt_path": {"type": "string", "description": "Path to the saved `.courtroom_data/exhibits/<sha256>.json` receipt."},
            }
        ),
    },
    {
        "name": "court_contract",
        "description": (
            "Create or verify a lightweight brownfield file-scope contract without multi-file JSON plan hearings ($0.00, pure Python, no LLM). "
            "`action='create'` writes `contract_path` (`.courtroom_data/contract.yaml`) and initializes `docket_path` (`.courtroom_data/docket.json`), recommending escalation if `allowed_files` touches sensitive paths (`auth`, `billing`, `migrations`, workflows); `action='check'` verifies current git changes against the contract and docket. "
            "Returns `contract_path`, `recommended_tier`, or `passed` (`false` on blast-radius or smell failures); sets `isError=true` on missing files or invalid actions. "
            "Use this for ordinary brownfield features; use `court_challenge` + `court_judge` instead for high-stakes architecture RFCs or sensitive security modules."
        ),
        "annotations": _annotations("Create or Check Scope Contract", read_only=False, idempotent=False, open_world=False),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["create", "check"],
                    "description": "`'create'` writes `contract.yaml` + `docket.json` from `goal` and file globs; `'check'` verifies current git changes against the active contract.",
                },
                "goal": {
                    "type": "string",
                    "description": "Plain-English task goal recorded in the contract (used by `action='create'`).",
                },
                "allowed_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Glob patterns or file paths permitted for modification (`action='create'`).",
                },
                "forbidden_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Glob patterns or file paths explicitly barred from modification (`action='create'`).",
                },
                "criteria": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Acceptance criteria checklist items tracked on the generated docket (`action='create'`).",
                },
                "contract_path": {
                    "type": "string",
                    "default": ".courtroom_data/contract.yaml",
                    "description": "Path where the YAML contract is written (`create`) or read from (`check`).",
                },
                "docket_path": {
                    "type": "string",
                    "default": ".courtroom_data/docket.json",
                    "description": "Path to the synchronized Task Docket JSON.",
                },
                "repo_root": {
                    "type": "string",
                    "default": ".",
                    "description": "Git repository root inspected during `action='check'`.",
                },
                "staged": {
                    "type": "boolean",
                    "default": False,
                    "description": "When true during `action='check'`, verify staged git changes rather than unstaged working-tree diffs.",
                },
            },
            "required": ["action"],
            "additionalProperties": False,
        },
        "outputSchema": _out_schema(
            {
                "contract_path": {"type": "string", "description": "Path to the YAML contract file (when `action='create'`)."},
                "docket_path": {"type": "string", "description": "Path to the created docket file (when `action='create'`)."},
                "recommended_tier": {"type": "string", "description": "Suggested governance tier (`'tier_1_contract'` or `'tier_2_full_court'` if sensitive paths are targeted)."},
                "advisories": {"type": "array", "items": {"type": "string"}, "description": "Sensitive-path warnings or setup notes."},
                "passed": {"type": "boolean", "description": "True when git changes conform to the contract with zero high/critical smells (`action='check'`)."},
                "blast_radius_violations": {"type": "array", "items": {"type": "string"}, "description": "Out-of-contract modified files (`action='check'`)."},
                "smells": {"type": "array", "items": {"type": "object"}, "description": "Detected diff smells (`action='check'`)."},
                "cost_usd": {"type": "number", "description": "Always `0.0` (deterministic local check)."},
            }
        ),
    },
]


def _make_client(
    args: dict[str, Any],
    sampling_fn: Callable[[str, str, str], Any] | None = None,
) -> CourtClient:
    prov, mod = resolve_provider_and_model(
        requested_provider=str(args.get("provider", "auto")),
        requested_model=str(args["model"]) if args.get("model") else None,
        role_tier="judge",
    )
    return CourtClient(
        ledger_path=args.get("ledger_path", ".courtroom_data/ledger.json"),
        cache_dir=args.get("cache_dir", ".courtroom_data/cache"),
        budget_usd=float(args.get("budget_usd", 5.0)),
        model=mod,
        provider=prov,
        sampling_fn=sampling_fn,
    )


def dispatch_tool(
    name: str,
    args: dict[str, Any],
    sampling_fn: Callable[[str, str, str], Any] | None = None,
) -> Any:
    """Execute a registered MCP courtroom tool by name."""
    if name == "court_verify_evidence":
        repo_root = Path(args["repo_root"]) if args.get("repo_root") else None
        return verify_exhibit(
            args["exhibit"],
            repo_root=repo_root,
            source_lookup=args.get("source_lookup"),
            require_receipt=bool(args.get("require_receipt", False)),
        )
    if name == "court_assemble_law":
        return {"law": assemble_law(args["law_dir"])}
    if name == "court_challenge":
        return challenge(
            plan_path=args["plan_path"],
            law_dir=args["law_dir"],
            client=_make_client(args, sampling_fn=sampling_fn),
            out_path=args.get("out_path"),
            repo_root=args.get("repo_root"),
            full_law=bool(args.get("full_law", False)),
        )
    if name == "court_judge":
        return judge(
            plan_path=args["plan_path"],
            rebuttal_path=args["rebuttal_path"],
            challenge_path=args["challenge_path"],
            law_dir=args["law_dir"],
            client=_make_client(args, sampling_fn=sampling_fn),
            out_path=args.get("out_path"),
            repo_root=args.get("repo_root"),
            docket_path=args.get("docket_path"),
            full_law=bool(args.get("full_law", False)),
        )
    if name == "court_replay_gate":
        return run_replay_gate(
            baseline_path=args["baseline_path"],
            candidate_path=args["candidate_path"],
            expectations=args.get("expectations"),
            plan_path=args.get("plan_path"),
            changed_files=args.get("changed_files"),
        )
    if name == "court_trial_round":
        return run_court_round(
            ours_path=args["ours_path"],
            manifest_path=args["manifest_path"],
            law_dir=args["law_dir"],
            out_dir=args["out_dir"],
            client=_make_client(args, sampling_fn=sampling_fn),
            reuse_b_dir=args.get("reuse_b_dir"),
            previous_round_dir=args.get("previous_round_dir"),
            appeals_path=args.get("appeals_path"),
            mode=args.get("mode", "pipeline"),
        )
    if name == "court_closing":
        return run_closing_hearing(
            round_dir=args["round_dir"],
            brief_path=args["brief_path"],
            law_dir=args["law_dir"],
            client=_make_client(args, sampling_fn=sampling_fn),
            tracker_path=args.get("tracker_path"),
        )
    if name == "court_route_law":
        return route_law(
            law_dir=args["law_dir"],
            changed_files=args.get("changed_files"),
            query=args.get("query"),
            top_k=int(args.get("top_k", 6)),
            active_only=bool(args.get("active_only", True)),
            include_disabled=bool(args.get("include_disabled", False)),
            max_chars=int(args.get("max_chars", 8000)),
        )
    if name == "court_docket_checkpoint":
        if args.get("check_completion"):
            return check_completion_gate(args["docket_path"])
        jury_backend = str(args.get("jury_backend", "none"))
        jury_client = None if jury_backend == "none" else JuryClient(backend=jury_backend)
        return check_checkpoint(
            docket_path=args["docket_path"],
            changed_files=list(args.get("changed_files") or []),
            action_summary=str(args.get("action_summary", "")),
            law_dir=args.get("law_dir"),
            jury=jury_client,
            diff_text=str(args.get("diff_text", "")),
        )
    if name == "court_jury_evaluate":
        jury_client = JuryClient(
            backend=str(args.get("backend", "auto")),
            budget_usd=float(args.get("budget_usd", 2.0)),
        )
        return jury_client.evaluate_drift(
            packet=dict(args["packet"]),
            on_track_threshold=float(args.get("on_track_threshold", 0.70)),
            scope_creep_threshold=float(args.get("scope_creep_threshold", 0.65)),
        )
    if name == "court_review_diff":
        return review_diff(
            diff_text=args.get("diff_text"),
            diff_file=args.get("diff_file"),
            repo_root=args.get("repo_root", "."),
            staged=bool(args.get("staged", False)),
            law_dir=args.get("law_dir"),
            plan_path=args.get("plan_path"),
            docket_path=args.get("docket_path"),
            auto_docket=bool(args.get("auto_docket", True)),
            jury_backend=str(args.get("jury_backend", "host")),
            provider=str(args.get("provider", "host")),
            model=args.get("model"),
            deep=bool(args.get("deep", False)),
            include_governance=bool(args.get("include_governance", False)),
            budget_usd=float(args.get("budget_usd", 1.0)),
        )
    if name == "court_blind_test":
        return run_blind_test(
            action=str(args["action"]),
            spec_path=args.get("spec_path"),
            interface_files=args.get("interface_files"),
            law_dir=args.get("law_dir"),
            repo_root=args.get("repo_root", "."),
            acceptance_criteria=args.get("acceptance_criteria"),
            test_command=args.get("test_command"),
            write_test_path=args.get("write_test_path"),
            provider=str(args.get("provider", "auto")),
            model=args.get("model"),
            budget_usd=float(args.get("budget_usd", 2.0)),
        )
    if name == "court_contract":
        act = str(args["action"])
        if act == "create":
            return create_contract(
                goal=str(args.get("goal", "")),
                allowed_files=list(args.get("allowed_files") or []),
                forbidden_files=list(args.get("forbidden_files") or []),
                criteria=list(args.get("criteria") or []),
                contract_path=args.get("contract_path", ".courtroom_data/contract.yaml"),
                docket_path=args.get("docket_path", ".courtroom_data/docket.json"),
            )
        if act == "check":
            return check_contract(
                contract_path=args.get("contract_path", ".courtroom_data/contract.yaml"),
                repo_root=args.get("repo_root", "."),
                docket_path=args.get("docket_path", ".courtroom_data/docket.json"),
                staged=bool(args.get("staged", False)),
            )
        raise ValueError(f"Unsupported court_contract action '{act}'. Expected 'create' or 'check'.")
    raise KeyError(f"Unknown MCP tool: '{name}'")


def get_tools_for_profile(profile: str = "full") -> list[dict[str, Any]]:
    """Return all 13 MCP tools ('full') or the lean 3-tool core ('minimal')."""
    if profile == "minimal":
        return [t for t in MCP_TOOLS if t["name"] in MINIMAL_TOOL_NAMES]
    if profile == "full":
        return MCP_TOOLS
    raise ValueError(f"Unknown MCP profile '{profile}'. Expected 'full' or 'minimal'.")


def handle_request(
    request: dict[str, Any],
    sampling_fn: Callable[[str, str, str], Any] | None = None,
    profile: str = "full",
) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 MCP message and return response dict (or None for notifications)."""
    req_id = request.get("id")
    method = request.get("method", "")
    params = request.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        requested_ver = str(params.get("protocolVersion") or "")
        protocol_version = (
            requested_ver if requested_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
        )
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": protocol_version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "agent-courtroom", "version": __version__},
                "instructions": SERVER_INSTRUCTIONS,
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": get_tools_for_profile(profile)},
        }

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        if profile == "minimal" and tool_name not in MINIMAL_TOOL_NAMES:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": f"Error: Tool '{tool_name}' is disabled under MCP profile='minimal'.",
                        }
                    ],
                    "isError": True,
                },
            }
        try:
            output = dispatch_tool(tool_name, tool_args, sampling_fn=sampling_fn)
            result_payload: dict[str, Any] = {
                "content": [{"type": "text", "text": json.dumps(output, indent=2)}],
                "isError": False,
            }
            if isinstance(output, dict):
                result_payload["structuredContent"] = output
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": result_payload,
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(profile: str = "full") -> int:
    """Run line-delimited JSON-RPC MCP server on stdin/stdout with optional sampling support."""
    client_supports_sampling = False
    sampling_seq = 0

    def _stdio_sampling(role: str, system_prompt: str, user_prompt: str) -> str:
        nonlocal sampling_seq
        sampling_seq += 1
        rpc_id = f"courtroom-sample-{sampling_seq}"
        req_msg = {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "method": "sampling/createMessage",
            "params": {
                "systemPrompt": system_prompt,
                "messages": [{"role": "user", "content": {"type": "text", "text": user_prompt}}],
                "maxTokens": 2048,
                "temperature": 0.0,
            },
        }
        sys.stdout.write(json.dumps(req_msg) + "\n")
        sys.stdout.flush()
        for resp_line in sys.stdin:
            stripped = resp_line.strip()
            if not stripped:
                continue
            msg = json.loads(stripped)
            if msg.get("id") == rpc_id:
                if "error" in msg:
                    raise RuntimeError(f"MCP sampling error: {msg['error']}")
                content = (msg.get("result") or {}).get("content")
                if isinstance(content, dict):
                    return str(content.get("text", "{}"))
                if isinstance(content, list):
                    return "".join(str(c.get("text", "")) for c in content if isinstance(c, dict))
                return str(content or "{}")
        raise RuntimeError("EOF while waiting for MCP sampling response.")

    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        req = json.loads(stripped)
        if req.get("method") == "initialize":
            caps = (req.get("params") or {}).get("capabilities") or {}
            client_supports_sampling = (
                "sampling" in caps
                and caps.get("sampling") is not None
                and caps.get("sampling") is not False
            )
        resp = handle_request(
            req,
            sampling_fn=(_stdio_sampling if client_supports_sampling else None),
            profile=profile,
        )
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Courtroom stdio JSON-RPC MCP server.")
    parser.add_argument(
        "--profile",
        default="full",
        choices=["full", "minimal"],
        help="Expose all 13 tools ('full') or the 3-tool core ('minimal').",
    )
    args = parser.parse_args(argv)
    return serve_stdio(profile=args.profile)


if __name__ == "__main__":
    raise SystemExit(main())
