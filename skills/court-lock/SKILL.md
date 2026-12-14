---
name: court-lock
description: >
  Lock allowed and forbidden file boundaries in .courtroom_data/docket.json so PreToolUse
  and shell hooks block off-scope edits and bypasses deterministically at $0.00.
  Use when starting a brownfield task, protecting billing/auth/migrations, or running /court-lock.
---

# /court-lock — Scope & Blast-Radius Lock

1. **Identify the minimal file set:**
   - Ask or infer the exact `allowed_files` needed for the task and any sensitive `forbidden_files` (e.g., `src/billing/**`, `migrations/**`, `src/auth/**`).

2. **Activate the lock:**
   - If `courtroom` is installed on PATH:
     `courtroom lock <allowed-files...> --forbid <forbidden-globs...> --goal "<short task goal>"`
   - Otherwise, via the zero-dependency plugin runner:
     `python3 "${CLAUDE_PLUGIN_ROOT:-${CODEX_PLUGIN_ROOT:-.}}/hooks/courtroom_hook.py" --cli lock <allowed-files...> --forbid <forbidden-globs...> --goal "<short task goal>"`

3. **Work inside the lock:**
   - Pre-edit and shell hooks now enforce `allowed_files` and block `.courtroom_data/` tampering or `--no-verify` automatically at `$0.00`.

4. **Unlock when finished:**
   - Once verified and ready to move to another task, run `courtroom unlock` (or `--cli unlock`).
