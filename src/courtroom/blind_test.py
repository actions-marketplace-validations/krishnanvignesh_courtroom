"""Software-mode Blind Spec-to-Test Trial Runner (Party B Isolation + Bailiff Receipts)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable

import yaml

from courtroom.agents import build_prompt, default_mock_factory
from courtroom.evidence import run_command_exhibit
from courtroom.interface_extract import _is_test_path, extract_public_interface
from courtroom.law import route_law
from courtroom.opus_client import (
    CourtClient,
    blind_payload,
    resolve_provider_and_model,
)
from courtroom.paths import normalize_rel_path
from courtroom.schemas import validate_schema

EDGE_CASE_MATRIX: list[dict[str, str]] = [
    {
        "id": "blank_optional_inputs",
        "requirement": "Clearing or omitting optional numeric/text inputs defaults cleanly without NaN or blocking form submission.",
    },
    {
        "id": "numeric_bounds_clamping",
        "requirement": "Min/max rate and amount bounds are clamped consistently across UI validation and pure domain math.",
    },
    {
        "id": "state_transition_preservation",
        "requirement": "Editing an existing draft/entity preserves draft-save actions and valid status transitions.",
    },
    {
        "id": "immutability_guards",
        "requirement": "Locked/paid/immutable records reject mutations at both UI and domain boundaries.",
    },
    {
        "id": "corrupted_legacy_storage",
        "requirement": "Legacy persisted payloads missing new optional fields and malformed JSON recover cleanly without crashing.",
    },
]


def _load_spec_text(spec_path: str | Path, acceptance_criteria: list[str] | None = None) -> str:
    p = Path(spec_path)
    raw = p.read_text(encoding="utf-8")
    sections: list[str] = []
    if p.suffix.lower() == ".json":
        data = json.loads(raw)
        sections.append(f"Goal: {data.get('goal', '')}")
        for it in data.get("items", []):
            sections.append(f"- [{it.get('id', '?')}] {it.get('title', '')}: {it.get('change', '')} (Verify: {it.get('verification', '')})")
    elif p.suffix.lower() in (".yaml", ".yml"):
        data = yaml.safe_load(raw) or {}
        sections.append(f"Goal: {data.get('goal', '')}")
        for crit in data.get("acceptance_criteria", []) or []:
            sections.append(f"- {crit}")
    else:
        sections.append(raw.strip())
    if acceptance_criteria:
        sections.append("\nAdditional Acceptance Criteria:")
        sections.extend(f"- {c}" for c in acceptance_criteria)
    return "\n".join(sections).strip()


def prepare_blind_spec_packet(
    spec_path: str | Path,
    interface_files: list[str | Path],
    law_dir: str | Path | None = None,
    repo_root: str | Path = ".",
    acceptance_criteria: list[str] | None = None,
) -> dict[str, Any]:
    """Prepare a strictly isolated Party B spec-to-test packet (zero impl bodies or existing tests)."""
    root = Path(repo_root).resolve()
    spec_text = _load_spec_text(spec_path, acceptance_criteria=acceptance_criteria)

    public_interfaces: dict[str, str] = {}
    cleaned_files: list[str] = []
    for raw_f in interface_files:
        norm = normalize_rel_path(raw_f, repo_root=root)
        if _is_test_path(norm):
            raise ValueError(
                f"Party B isolation violation: test file '{norm}' cannot be passed as an interface input."
            )
        fpath = (root / norm).resolve()
        fpath.relative_to(root)
        public_interfaces[norm] = extract_public_interface(fpath)
        cleaned_files.append(norm)

    law_text = ""
    if law_dir is not None and Path(law_dir).is_dir():
        law_text = route_law(
            law_dir,
            changed_files=cleaned_files,
            query=spec_text[:500],
            active_only=True,
            include_disabled=False,
        )["law_text"]

    sys_p, usr_p, schema_name = build_prompt(
        "blind_tester",
        mode="software",
        specification=blind_payload(spec_text),
        law=blind_payload(law_text or "(No law directory provided)"),
        public_interfaces=public_interfaces,
        edge_case_matrix=EDGE_CASE_MATRIX,
    )
    return {
        "implementation_isolated": True,
        "interface_files": cleaned_files,
        "public_interfaces": public_interfaces,
        "edge_case_matrix": EDGE_CASE_MATRIX,
        "prompt": {
            "role": "blind_tester",
            "schema_name": schema_name,
            "system_prompt": sys_p,
            "user_prompt": usr_p,
        },
    }


def run_blind_test_suite(
    test_command: str,
    repo_root: str | Path = ".",
    timeout: int = 120,
) -> dict[str, Any]:
    """Execute a blind test suite command via The Bailiff and record a SHA-256 receipt."""
    root = Path(repo_root).resolve()
    receipt_dir = root / ".courtroom_data" / "exhibits"
    res = run_command_exhibit(test_command, cwd=root, timeout=timeout, receipt_dir=receipt_dir)
    return {
        "passed": res["exit_code"] == 0,
        "status": res["status"],
        "command": test_command,
        "exit_code": res["exit_code"],
        "output_sha256": res["output_sha256"],
        "receipt_path": res.get("receipt_path"),
        "output_preview": res["output_preview"],
    }


def run_blind_test(
    action: str,
    spec_path: str | Path | None = None,
    interface_files: list[str] | None = None,
    law_dir: str | Path | None = None,
    repo_root: str | Path = ".",
    acceptance_criteria: list[str] | None = None,
    test_command: str | None = None,
    write_test_path: str | Path | None = None,
    provider: str = "auto",
    model: str | None = None,
    ledger_path: str | Path = ".courtroom_data/ledger.json",
    cache_dir: str | Path = ".courtroom_data/cache",
    budget_usd: float = 2.0,
    response_factory: Callable[..., Any] | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Unified entrypoint for software-mode blind spec testing (`prepare`, `generate`, `verify`)."""
    root = Path(repo_root).resolve()
    if action == "verify":
        if not test_command:
            raise ValueError("action='verify' requires test_command.")
        return run_blind_test_suite(test_command, repo_root=root, timeout=timeout)

    if not spec_path:
        raise ValueError(f"action='{action}' requires spec_path.")
    packet = prepare_blind_spec_packet(
        spec_path=spec_path,
        interface_files=interface_files or [],
        law_dir=law_dir,
        repo_root=root,
        acceptance_criteria=acceptance_criteria,
    )

    prov, mod = resolve_provider_and_model(
        requested_provider=provider,
        requested_model=model,
        role_tier="judge",
    )
    if action == "prepare" or (prov == "host" and response_factory is None):
        req_file = root / ".courtroom_data" / "blind_test_request.json"
        req_file.parent.mkdir(parents=True, exist_ok=True)
        out_payload = {
            "status": "awaiting_host_generation",
            "request_path": str(req_file),
            **packet,
        }
        req_file.write_text(json.dumps(out_payload, indent=2) + "\n", encoding="utf-8")
        return out_payload

    client = CourtClient(
        ledger_path=ledger_path,
        cache_dir=cache_dir,
        budget_usd=budget_usd,
        model=mod,
        provider=prov,
    )
    factory = response_factory or (default_mock_factory if client.provider == "mock" else None)
    suite = client.call(
        role="blind_tester",
        system_prompt=packet["prompt"]["system_prompt"],
        user_prompt=packet["prompt"]["user_prompt"],
        schema_name="blind_test_suite",
        response_factory=factory,
    )
    validated = validate_schema(suite, "blind_test_suite")

    written_path: str | None = None
    if write_test_path is not None:
        target = Path(write_test_path)
        if not target.is_absolute():
            target = (root / target).resolve()
        else:
            target = target.resolve()
        target.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(validated["test_code"], encoding="utf-8")
        written_path = str(target)

    verification = (
        run_blind_test_suite(test_command, repo_root=root, timeout=timeout)
        if test_command
        else None
    )
    return {
        "status": "generated",
        "implementation_isolated": True,
        "interface_files": packet["interface_files"],
        "written_test_path": written_path,
        "suite": validated,
        "verification": verification,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Software-mode Blind Spec-to-Test Trial Runner.")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    for cmd_name in ("prepare", "generate"):
        p = sub.add_parser(cmd_name, help=f"{cmd_name.title()} blind black-box spec tests.")
        p.add_argument("--spec", required=True, help="Spec, contract.yaml, or PLAN-NNN file.")
        p.add_argument("--interfaces", nargs="*", default=[], help="Source files for public interface extraction.")
        p.add_argument("--law-dir", default=None)
        p.add_argument("--repo-root", default=".")
        p.add_argument("--criteria", nargs="*", default=None)
        p.add_argument("--out", default=None, help="Optional file path to write generated blind test code.")
        p.add_argument("--test-cmd", default=None, help="Optional test command to run and seal via Bailiff.")
        p.add_argument(
            "--provider",
            default="auto",
            choices=["auto", "mock", "host", "bedrock", "anthropic", "openai", "openai_compat"],
        )
        p.add_argument("--model", default=None)
        p.add_argument("--budget-usd", type=float, default=2.0)
        p.add_argument("--ledger", default=".courtroom_data/ledger.json")
        p.add_argument("--cache-dir", default=".courtroom_data/cache")

    p_ver = sub.add_parser("verify", help="Execute blind test command and seal Bailiff SHA-256 receipt.")
    p_ver.add_argument(
        "--cmd",
        dest="shell_cmd",
        required=True,
        help="Test runner command (e.g. 'pytest tests/test_blind.py').",
    )
    p_ver.add_argument("--repo-root", default=".")
    p_ver.add_argument("--timeout", type=int, default=120)

    args = parser.parse_args(argv)
    if args.subcmd == "verify":
        res = run_blind_test(
            "verify",
            repo_root=args.repo_root,
            test_command=args.shell_cmd,
            timeout=args.timeout,
        )
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 1

    res = run_blind_test(
        action=args.subcmd,
        spec_path=args.spec,
        interface_files=args.interfaces,
        law_dir=args.law_dir,
        repo_root=args.repo_root,
        acceptance_criteria=args.criteria,
        test_command=args.test_cmd,
        write_test_path=args.out,
        provider=args.provider,
        model=args.model,
        ledger_path=args.ledger,
        cache_dir=args.cache_dir,
        budget_usd=args.budget_usd,
    )
    print(json.dumps(res, indent=2))
    ver = res.get("verification")
    if ver is not None and not ver.get("passed"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
