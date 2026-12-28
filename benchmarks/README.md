# Courtroom Empirical Benchmarks

Transparent, deterministic benchmarks measuring what markdown rules alone cannot enforce:

1. **Track 1 — Anti-Cheat, Scope-Lock & Shell-Bypass Suite ([`anti_cheat_suite.py`](anti_cheat_suite.py))**
   - Runs **20 adversarial scenarios** across Python, TypeScript/JS, Go, Rust, and shell hooks inside fresh ephemeral `git` repositories (test skips, tautological assertions like `assert True` / `expect(true).toBe(true)`, assertion deletions, `@ts-ignore` / `@ts-nocheck` / `# type: ignore` / `# noqa`, Python syntax errors, leaked secret tokens, `PreToolUse` scope-drift edits, shell file redirections, `git commit -n` / `--no-verify`, `git -c core.hooksPath=...`, and `.courtroom_data/` tampering).
   - Runs **10 tricky benign control scenarios** (clean typed refactors, `# noqa` inside Python strings, Markdown prose quoting banned tokens, positive-net-assertion test rewrites, commit messages mentioning `--no-verify`, `git push -n` dry-run, `git config --get`, in-scope edits, read-only `sed -n`, clean Go/Rust tests) to enforce a **0% false-positive bar**.
   - Reports separate **pre-guard** (`pre-edit`/`pre-bash`), **Stop git-scan**, and **cold `python -S` subprocess** latencies at `$0.00`.

2. **Track 2 — AST-Stripped Interface Isolation & Blind Spec Suite ([`blind_test_suite.py`](blind_test_suite.py))**
   - Evaluates **13 brownfield defect tasks** (7 Python + 6 TypeScript under [`fixtures/`](fixtures)):
     - **Python:** `promo_checkout`, `promo_card_state`, `refund_ledger`, `rate_limiter`, `rbac_tenant`, `cursor_pagination`, `retry_backoff`
     - **TypeScript:** `invoice_tax`, `webhook_hmac`, `idempotency_store`, `subscription_prorate`, `csv_sanitizer`, `token_expiry`
   - Verifies that `extract_public_interface` strips **100% of forbidden internal body tokens** while preserving **100% of public types/signatures** (and shrinking prompt context).
   - Executes real implementation-coupled self-tests (`party_a_test`) vs. spec-only blind tests (`party_b_blind_test`) against both `buggy` and `fixed` modules.

3. **Track 3 — Optional Live-LLM A/B Evaluation (`--live`)**
   - Compares a real local Ollama or frontier LLM writing tests with full source access (self-grading) vs. writing tests strictly from `extract_public_interface` + `spec.md` (Courtroom blind). Never simulated when keys/Ollama are absent.

---

## Run Locally (Zero Dependencies Required for Tracks 1 & 2)

```bash
# Run both deterministic benchmark tracks cleanly with pure Python stdlib
python benchmarks/run_benchmarks.py

# Regenerate benchmarks/RESULTS.md and JSON summary
python benchmarks/run_benchmarks.py --markdown benchmarks/RESULTS.md --json benchmarks/results/latest.json
```

Optional live LLM benchmark:

```bash
# Local Ollama ($0.00)
python benchmarks/run_benchmarks.py --live --provider ollama --model qwen2.5-coder:14b

# Anthropic / OpenAI API (budget-capped)
python benchmarks/run_benchmarks.py --live --provider anthropic --budget-usd 2.0
```

See [`RESULTS.md`](RESULTS.md) for the latest committed results. Contributions adding real-world bug fixtures or language-specific anti-cheat cases are welcome via PR!
