# Courtroom Public Roadmap

Courtroom is an **open-source AI harness for coding agents** (MIT License). This roadmap tracks shipped releases and where collaborators can jump in right now.

---

## Shipped (`v0.1.0` – `v0.3.3`)

- **System-0 Bailiff (`evidence.py`)**: Pure-Python `$0.00` verification of verbatim quotes, Python AST symbols, TypeScript/JavaScript symbols & multiline arrow spans, line ranges, and SHA-256 command receipts (`.courtroom_data/exhibits/`).
- **Anti-Drift Guardrails (`docket.py`, `replay_gate.py`, `jury.py`)**: `allowed_files` / `forbidden_files` blast-radius enforcement, retry circuit breakers, diff smell & anti-cheating scans (`.skip`, `@ts-ignore`, `as any`, deleted assertions, secret literals), and Python syntax validation.
- **Adversarial Court & Blind Testing (`plan_court.py`, `blind_test.py`, `court.py`)**: Prosecutor vs. Public Defender plan hearings, isolated Party B black-box spec testing, and A/B-randomized Blinded Judges.
- **Zero-Key Agent Integration (`hooks.py`, `mcp_server.py`, `review_diff.py`)**: 13 stdio MCP tools (`MCP 2025-06-18` with annotations & `outputSchema`), `PreToolUse` / `Stop` hooks for Claude Code, Cursor, and Antigravity, Host-Subagent delegation / MCP Sampling, local Ollama (`openai_compat`), Tier-1 lightweight brownfield contracts (`contract.py`), and `O(1)` MoE-style sparse Living Law routing (`law.py`).

---

## `v0.4.0` — Zero-Friction Plugins, Hardened Anti-Cheat & PR Action (Shipped / Current)

- **Native Multi-Agent Plugins**: Install directly without cloning or `uv` via Claude Code (`.claude-plugin/`), Codex (`.codex-plugin/` + `.agents/plugins/`), Cursor (`.cursor-plugin/`), and Antigravity (`.antigravity-plugin/` + root `hooks.json`), bundling clean slash-ready skills (`courtroom`, `court-review`, `court-lock`, `court-blind-test`).
- **Zero-Dependency Stdlib Hooks & Core (`guard_core.py`, `interface_extract.py`)**: Pure Python standard-library runtime (`hooks/courtroom_hook.py` + `hooks/run.sh`) supporting diff-smell scanning, Python/TS interface extraction, lock/unlock, and lifecycle hooks with zero third-party packages.
- **Always-On Stop Anti-Cheat & Bash Bypass Guard**: `Stop` hooks scan uncommitted and untracked diffs for skips (`.skip`, `@pytest.mark.skip`, `t.Skip`, `#[ignore]`), type/lint suppressions (`@ts-ignore`, `as any`, `# type: ignore`, `# noqa`), deleted assertions, secrets, and Python syntax errors even with no active docket; `PreToolUse` / `beforeShellExecution` guards block `git commit/push --no-verify`, `core.hooksPath` overrides, `.courtroom_data/` tampering, and out-of-scope shell file writes.
- **1-Command Setup & Scoped Task Locks (`setup_cmd.py`, `cli.py`)**: `courtroom setup`, `courtroom lock`, and `courtroom unlock`, plus automatic `courtroom` / `uvx` command resolution in `install-hooks` so missing binaries never brick Cursor `failClosed` hooks.
- **Optional Slim MCP Profile (`mcp_server.py`)**: `--profile minimal` exposes just the 3 core tools (`court_review_diff`, `court_contract`, `court_blind_test`) for lean context budgets.
- **Reusable GitHub Action PR Check (`action.yml`)**: Drop-in composite action running at `$0.00` to post blast-radius, diff-smell, and Python syntax summaries on pull requests.
- **Reproducible Empirical Benchmark Suite (`benchmarks/`) & Live Terminal Demo (`assets/demo.svg`)**: Track 1 (`20/20` adversarial recall, `0/10` false positives at `0.44–1.08 ms` pre-guard / `96.93 ms` Stop git scan) + Track 2 (`12/12` blind spec catch rate, `0/12` body leakage, `70.47%` context reduction across Python & TypeScript) + CSS-animated SVG live capture.

---

## `v0.5.0` — Multi-Language, Live-Model Evals & Ecosystem (Help Wanted)

| Area | Scope | Difficulty | Starter Entry Point |
|---|---|---|---|
| **Multi-Language Bailiff Parsers** | Extend `verify_ast_citation()` and `extract_public_interface()` beyond Python & TS/JS to **Go, Rust, Java, and C#** (zero-dependency stdlib preferred). | Medium | [`src/courtroom/evidence.py`](src/courtroom/evidence.py), [`src/courtroom/interface_extract.py`](src/courtroom/interface_extract.py) |
| **IDE & Agent Hook Adapters** | Add native `install-hooks` / `hook-check` payload formats for **Windsurf, Cline, Aider, and Codex CLI**. | Good First Issue | [`src/courtroom/hooks.py`](src/courtroom/hooks.py), [`src/courtroom/guard_core.py`](src/courtroom/guard_core.py) |
| **Community Domain Presets** | Jurisdiction presets + tailored `SKILL.md` templates for `security-audit`, `sql-migrations`, and `fastapi-backend`. | Good First Issue | [`skills/courtroom/presets/`](skills/courtroom/presets/) |
| **Expanded Benchmark Fixtures & Multi-Model Evals** | Contribute new real-world bug fixtures, Go/Rust blind-test tracks, and published `--live` runs across frontier & local models. | Core / Research | [`benchmarks/`](benchmarks/) |
| **Portable Law Packs & Trial Viewer** | Shareable `CASE_LAW.json` / `rulebook.json` packs and lightweight static report viewer for `.courtroom_data/round-N/`. | Exploring | [`src/courtroom/law.py`](src/courtroom/law.py) |

---

## How to claim a roadmap item

1. Pick an item above or browse [**open issues**](https://github.com/krishnanvignesh/courtroom/issues) (`good first issue` / `help wanted`).
2. Leave a quick comment on the issue (or open a **Collaborate / Propose** issue) describing what you'd like to tackle so we avoid duplicate work.
3. Follow the workflow in [**CONTRIBUTING.md**](CONTRIBUTING.md) and open a focused PR — all tests run offline at `$0.00` using `--provider mock`!
