---
name: courtroom
description: >
  Deterministic anti-cheat guardrails, blast-radius file locks, adversarial diff
  review, and blind spec-to-test verification for coding agents. Always-on Stop and
  shell bypass hooks run at $0.00; invoke /court-lock, /court-review, or /court-blind-test
  for scoped governance and independent verification.
---

# Courtroom AI Harness

## Purpose
Keep AI coding agents scoped, honest, and verifiable without relying on markdown wishfulness. Courtroom enforces file boundaries, diff anti-cheat checks, shell bypass blocks, and AST-stripped blind spec testing at `$0.00` before extra LLM calls run.

## Audience
Software engineers and AI coding agents (Claude Code, Codex, Cursor, Antigravity) working on real repositories.

## Authority
- **Owner / Repository Law (`law/owner_decisions.md`)** overrides all lower conventions when present.
- **System-0 Guards (`guard_core.py` / `evidence.py`)** verify facts deterministically in pure Python — never self-certified by LLM prose.
- **Task Docket (`.courtroom_data/docket.json`)** locks allowed and forbidden paths during active scoped work.

## Non-negotiables
1. **Right-size governance to risk:**
   - **Tier 0 (Small isolated edits `<= 25` lines):** Always-on `Stop` anti-cheat + `review-diff` (`$0.00`).
   - **Tier 1 (Standard brownfield features):** Run `/court-lock` (`courtroom lock`) to lock allowed/forbidden paths, then `/court-review` before finishing.
   - **Tier 2 (Sensitive paths: `auth`, `billing`, `migrations`, `security`, `.github/workflows`):** Run `/court-lock`, `/court-review`, and `/court-blind-test` (or full `courtroom plan challenge` + `judge`).
2. **Never bypass guardrails:** Never use `git commit --no-verify`, alter `core.hooksPath`, mutate `.courtroom_data/` directly via shell commands, or slip in `.skip`, `@pytest.mark.skip`, `t.Skip`, `#[ignore]`, `@ts-ignore`, `as any`, `# type: ignore`, `# noqa`, or deleted assertions.
3. **Never self-approve:** Adversarial reviews (`/court-review`) and blind spec tests (`/court-blind-test`) run in fresh isolated subagents with zero coding history.

## Locations

| Component | Path / Command |
|---|---|
| Zero-dep hook & CLI runner | `hooks/courtroom_hook.py` / `courtroom` CLI |
| Scoped lock & docket | `.courtroom_data/contract.yaml`, `.courtroom_data/docket.json` |
| Slash workflows | `/court-lock`, `/court-review`, `/court-blind-test` |
| Optional Living Law | `law/owner_decisions.md`, `law/CASE_LAW.json`, `law/rulebook.json`, `law/conventions.md` |

## Step 1: Lock scope (when touching sensitive or multi-file areas)
- Use `/court-lock` (or `courtroom lock src/feature.ts tests/feature.test.ts --forbid src/billing/**`) before starting non-trivial changes.

## Step 2: Implement inside boundaries
- Keep edits strictly inside `allowed_files`. Pre-edit and shell hooks block forbidden writes and `--no-verify` automatically at `$0.00`.

## Step 3: Review & blind-test
- Run `/court-review` (`courtroom review-diff`) for `$0.00` diff smell checks + fresh-subagent Prosecutor/Public Defender critique.
- Run `/court-blind-test` (`courtroom blind-test`) so an isolated Party B tester probes edge cases from public interfaces and specs alone.

## Step 4: Unlock & finish cleanly
- Verify tests pass cleanly, ensure no `.skip` or suppressions remain (`Stop` hook verifies automatically), and unlock with `courtroom unlock` (or `--cli unlock`).

## Related
- `/court-lock` — lock file boundaries for the current task
- `/court-review` — deterministic `$0.00` diff audit + fresh adversarial review
- `/court-blind-test` — AST-stripped black-box spec test generation & verification
- `courtroom doctor` — verify hooks, paths, and runtime setup
