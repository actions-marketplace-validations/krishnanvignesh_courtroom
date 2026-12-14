---
name: court-review
description: >
  Run a deterministic $0.00 diff anti-cheat check followed by an isolated adversarial
  review (Prosecutor for bugs/regressions/security, Public Defender for YAGNI/bloat).
  Use when the user asks to review changes, check a diff before merge, or run /court-review.
---

# /court-review — Adversarial Diff Review

1. **Run the deterministic `$0.00` System-0 check first:**
   - If `courtroom` is installed on PATH, run:
     `courtroom review-diff --repo-root .`
   - Otherwise, run the zero-dependency plugin runner from this skill's plugin root:
     `python3 "${CLAUDE_PLUGIN_ROOT:-${CODEX_PLUGIN_ROOT:-.}}/hooks/courtroom_hook.py" --cli review-diff --repo-root .`
   - If System-0 reports any `BLOCK` (blast-radius violation), `SYNTAX` error, or `SMELL` (`.skip`, `@ts-ignore`, `as any`, deleted assertions, secrets), fix those immediately before proceeding.

2. **Spawn a fresh isolated reviewer subagent (never self-approve in the coding thread):**
   - Inspect `git diff HEAD` (plus untracked files) in a fresh subagent with zero implementation history.
   - Apply dual lenses:
     - **Prosecutor (Correctness & Risk):** Hunt edge cases, null/empty inputs, race conditions, auth/permission gaps, regressions in callers, and missing tests.
     - **Public Defender (YAGNI & Simplicity):** Flag dead code, speculative abstractions, redundant wrappers, and over-engineering.

3. **Report verified findings only:**
   - Every finding must cite an exact `file:line` or symbol observed in the repository. Dismiss unverified speculation.
