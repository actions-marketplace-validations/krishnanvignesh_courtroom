---
name: court-blind-test
description: >
  Extract public Python/TS/JS interfaces only (stripping all implementation bodies and
  existing tests) and spawn an isolated Party B subagent to write black-box spec tests.
  Use when verifying critical logic independently or running /court-blind-test.
---

# /court-blind-test — Isolated Black-Box Spec Testing

1. **Extract ONLY public interfaces (never implementation bodies or test files):**
   - If `courtroom` is installed on PATH and a spec/contract exists:
     `courtroom blind-test prepare --spec .courtroom_data/contract.yaml --interfaces <source-files...>`
   - Or using the zero-dependency interface stripper directly on any Python/TS/JS files:
     `python3 "${CLAUDE_PLUGIN_ROOT:-${CODEX_PLUGIN_ROOT:-.}}/hooks/courtroom_hook.py" --cli extract-interfaces <source-files...>`

2. **Spawn a fresh isolated Party B subagent:**
   - Give Party B **ONLY**:
     1. The task goal / acceptance criteria / spec.
     2. The extracted public signatures and types from Step 1.
   - **NEVER** pass implementation bodies, diffs, or existing unit tests to Party B.
   - Instruct Party B to write black-box tests probing blank/empty optional inputs, boundary clamping, invalid/corrupted state recovery, and immutability invariants.

3. **Execute & seal the blind test run:**
   - Run the generated tests via `courtroom blind-test verify --cmd "<test-command>"` (records a SHA-256 Bailiff receipt) or your project's test runner, and fix any real bugs uncovered.
