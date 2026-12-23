<div align="center">

# ⚖️ Courtroom

**Deterministic anti-cheat guardrails & AST-stripped blind testing for AI coding agents.**
*Stop letting your coding agent grade its own homework.*

[![CI](https://github.com/krishnanvignesh/courtroom/actions/workflows/ci.yml/badge.svg)](https://github.com/krishnanvignesh/courtroom/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/agent-courtroom?color=blue)](https://pypi.org/project/agent-courtroom/)
[![GitHub Stars](https://img.shields.io/github/stars/krishnanvignesh/courtroom?style=flat&logo=github)](https://github.com/krishnanvignesh/courtroom/stargazers)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![MCP: 13 Tools](https://img.shields.io/badge/MCP-13%20tools-8a2be2.svg)
[![Glama MCP Server](https://glama.ai/mcp/servers/krishnanvignesh/courtroom/badges/score.svg)](https://glama.ai/mcp/servers/krishnanvignesh/courtroom)

[Live Interactive Demo](https://krishnanvignesh.github.io/courtroom/) · [Benchmark Results](https://github.com/krishnanvignesh/courtroom/blob/main/benchmarks/RESULTS.md) · [How It Works](https://github.com/krishnanvignesh/courtroom/blob/main/docs/HOW_IT_WORKS.md) · [Public Roadmap](https://github.com/krishnanvignesh/courtroom/blob/main/ROADMAP.md) · [Contribute](https://github.com/krishnanvignesh/courtroom/blob/main/CONTRIBUTING.md)

</div>

![Courtroom live terminal demo](https://raw.githubusercontent.com/krishnanvignesh/courtroom/main/assets/demo.svg)

---

## Install in 10 seconds (zero `uv`, zero clone, `$0` extra API keys)

Native plugins ship **pure Python stdlib hooks and scripts** — no `pip install`, no repo cloning, and zero third-party dependencies required to enforce guardrails.

### Option A · Native Agent Plugin (Recommended)

**Claude Code** (run inside Claude Code):

```text
/plugin marketplace add krishnanvignesh/courtroom
/plugin install courtroom@courtroom
```

**OpenAI Codex**:

```bash
codex plugin marketplace add krishnanvignesh/courtroom
codex plugin add courtroom@courtroom
```

**Google Antigravity**:

```bash
agy plugin install https://github.com/krishnanvignesh/courtroom
```

<details>
<summary><strong>Cursor &amp; CLI / Cross-Agent 1-Command Setup</strong></summary>

```bash
# Try zero-install on any dirty git repo right now ($0.00):
uvx --from agent-courtroom courtroom review-diff --repo-root .

# Or install globally and configure Cursor / Claude / Antigravity in one command:
uv tool install agent-courtroom
courtroom setup --agent cursor   # or --agent auto / all
```

Or add Courtroom directly from this repo's Cursor plugin manifest (`.cursor-plugin/plugin.json`).

</details>

### Option B · 5-Line GitHub Action PR Check (`$0.00`, pure Python stdlib)

Drop into `.github/workflows/courtroom.yml` on any repository:

```yaml
on: [pull_request]
jobs:
  courtroom:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write
    steps:
      - uses: actions/checkout@v4
      - uses: krishnanvignesh/courtroom@v0.4.0
```

---

## Reproducible Benchmark Results

Prompting *"do not skip tests or edit unrelated files"* adjusts tone, not enforcement. We ship an open, `$0.00` deterministic benchmark suite ([`benchmarks/`](https://github.com/krishnanvignesh/courtroom/tree/main/benchmarks)) measuring guardrail recall, false-positive rate, latency, and AST interface isolation:

| Benchmark Track | Measured Result | Methodology |
|---|---|---|
| **Track 1 · Anti-Cheat, Scope & Shell Bypass** | **20/20 (100%) caught · 0/10 (0%) false positives** | Real ephemeral git repos across Python, TS/JS, Go, Rust & shell hooks |
| **Track 1 · Measured Latency (`$0.00`)** | **0.44–1.08 ms** pre-guard · **96.93 ms** Stop `git diff` scan · **92.66 ms** cold `python -S` subprocess | Exact `time.perf_counter()` medians (`benchmarks/RESULTS.md`) |
| **Track 2 · AST Body Isolation & Contracts** | **0/12 (0%) body leakage · 12/12 (100%) signatures kept · 70.47% context reduction** | Python `ast` + balanced TS scanner across 6 Py + 6 TS defect modules |
| **Track 2 · Self-Tests vs. Blind Spec Tests** | **0/12 caught by Party A self-tests vs. 12/12 caught by Party B blind tests** | Real test execution (`unittest` + Node `v22.14.0`; `12/12` fixed pass) |

Reproduce every number locally in one command (zero API keys or third-party packages needed for Tracks 1 & 2, plus `--live` for Ollama/Claude/OpenAI A/B evals):

```bash
python benchmarks/run_benchmarks.py
```

Read the full breakdown & per-case tables in [`benchmarks/RESULTS.md`](https://github.com/krishnanvignesh/courtroom/blob/main/benchmarks/RESULTS.md) and [`benchmarks/README.md`](https://github.com/krishnanvignesh/courtroom/blob/main/benchmarks/README.md).

---

## How Courtroom Compares

| Capability | Markdown Rules (`CLAUDE.md` / `.cursorrules`) | Generic Linters / `pre-commit` | Courtroom (`v0.4.0`) |
|---|---|---|---|
| Blocks test skips (`.skip`, `t.Skip`, `#[ignore]`) & `assert True` on agent Stop | Advisory only | Commit-time only (if configured) | **Always-on Stop gate (`$0.00`)** |
| Blocks `git commit -n` / `--no-verify` & `-c core.hooksPath=...` shell bypasses | Cannot intercept | Bypassed directly by `--no-verify` | **Blocked in `PreToolUse` shell guard** |
| Enforces per-task `allowed_files` / `forbidden_files` before edits | Ignored under drift | Not task-scoped | **Blocked before write via `/court-lock`** |
| Strips implementation bodies so spec tests cannot peek at buggy code | Not available | Not available | **AST-stripped Party B (`70.47%` smaller)** |
| Adversarial risk / YAGNI diff & plan hearings (`Host` / Ollama / budgeted API) | Single-agent self-review | Static syntax only | **Prosecutor · Defender · Blinded Judge** |

---

## Everyday workflow (4 commands, progressive depth)

| Command (Plugin Skill / CLI) | What it does | Cost |
|---|---|---|
| *(Automatic)* `Stop` & `PreToolUse` hooks | Blocks `.skip`, tautologies, suppressions, deleted assertions, syntax errors, `--no-verify`, and locked-out edits | **`$0.00`** (`0.44–1.08 ms` pre-guard · `~97 ms` Stop scan) |
| **`/court-lock`** · `courtroom lock src/checkout.ts --forbid src/billing/**` | Locks edits to approved files (`unlock` with `courtroom unlock`) | **`$0.00`** |
| **`/court-review`** · `courtroom review-diff` | Runs System-0 checks + isolated Prosecutor (bugs/security) & Public Defender (YAGNI) review | **`$0`** Host / Ollama or budgeted API |
| **`/court-blind-test`** · `courtroom blind-test` | Extracts public signatures only and tests specs blind via isolated Party B | **`$0`** Host / Ollama or budgeted API |

### Layered architecture (cheap deterministic checks run first)

| Layer | Role | What it enforces | Cost |
|---|---|---|---|
| **System 0** | **The Bailiff & Hooks** | Verifies Python AST + TS/JS symbols, quotes, SHA-256 receipts, diff smells, shell bypasses, file boundaries, and retry limits. | **`$0.00`** |
| **System 1** | **Pluggable Jury** | Catches mid-task domain drift and fast-tracks tiny 1-file tweaks (`<=25` lines). | **`$0`** (Host / Ollama) or fast LLM |
| **System 2** | **Adversarial Court** | **Prosecutor** finds risks · **Public Defender** cuts bloat · **Party B** writes blind spec tests · **Blinded Judge** rules A/B randomly. | Cached + hard `--budget-usd` cap |
| **Memory** | **Living Law** | Append-only owner rulings, precedents, and lessons routed sparsely by touched files. | **`O(1)` context** across sessions |

<details>
<summary><strong>Tier-2 Full Hearings, Local Ollama, and Sample Trial Reproduction</strong></summary>

For sensitive paths (`auth`, `billing`, `migrations`), architecture RFCs, or corpus rule pipelines (`boe-pipeline`), initialize full Law + Plan Hearings:

```bash
# Optional global CLI setup with presets (software-default, arch-default, boe-pipeline, react-frontend)
courtroom init --dir . --preset software-default
courtroom doctor --dir .
```

All System-0 checks run locally at **`$0.00`**. Adversarial LLM roles default to **Host-Subagent delegation / MCP Sampling** (`awaiting_host_review` evaluated in fresh isolated subagents) or local **Ollama** (`OLLAMA_HOST`), and auto-tier when `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or AWS Bedrock credentials are configured (`--provider mock` runs offline at `$0.00` for CI).

**Reproduce the 4-step offline sample trial (`$0.00 --provider mock`):**

```bash
git clone https://github.com/krishnanvignesh/courtroom.git
cd courtroom && uv sync

# 1. Plan hearing (Bailiff verifies E1; auto-creates docket.json on approval)
uv run courtroom plan challenge --plan examples/sample_workspace/plans/PLAN-001.json --law-dir examples/sample_workspace/law --provider mock
uv run courtroom plan judge --plan examples/sample_workspace/plans/PLAN-001.json --rebuttal examples/sample_workspace/plans/PLAN-001.rebuttal.json --law-dir examples/sample_workspace/law --docket .courtroom_data/docket.json --provider mock

# 2. Pipeline run + $0.00 replay & blast-radius gate
uv run courtroom run-pipeline --manifest examples/sample_workspace/manifest.json --law-dir examples/sample_workspace/law --out .courtroom_data/ours-r1.json
uv run courtroom replay-gate --baseline examples/sample_workspace/baseline.json --candidate .courtroom_data/ours-r1.json --expect DOC-001.status=GRANTED --plan examples/sample_workspace/plans/PLAN-001.json --changed-files law/rulebook.json

# 3. Evaluation trial + inspection
uv run courtroom trial --ours .courtroom_data/ours-r1.json --manifest examples/sample_workspace/manifest.json --law-dir examples/sample_workspace/law --out .courtroom_data/round-1 --budget-usd 5.0 --provider mock
uv run courtroom report --round .courtroom_data/round-1
uv run courtroom show-trial --round .courtroom_data/round-1 --id DOC-002

# 4. Closing hearing + doc integrity check
uv run courtroom closing --round .courtroom_data/round-1 --brief examples/sample_workspace/BRIEF.json --law-dir examples/sample_workspace/law --tracker examples/sample_workspace/tracker.md --budget-usd 2.0 --provider mock
uv run courtroom doc-check --skill examples/sample_workspace/SKILL.md --law-dir examples/sample_workspace/law --require-rendered
```

</details>

<details>
<summary><strong>Optional: MCP Server (Zero-Clone <code>uvx</code> + Lean 3-Tool Profile)</strong></summary>

Prefer skills + hooks first to keep your context window clean. When you want direct MCP tool calls (`13` tools by default, or `--profile minimal` for the 3-tool core `court_review_diff`, `court_contract`, `court_blind_test`):

```bash
# Claude Code (zero-clone via uvx):
claude mcp add courtroom -- uvx --from agent-courtroom courtroom mcp --profile minimal
```

Or add to any MCP client config (`.cursor/mcp.json`, `mcp_config.json`, etc.):

```json
{
  "mcpServers": {
    "courtroom": {
      "command": "uvx",
      "args": ["--from", "agent-courtroom", "courtroom", "mcp", "--profile", "minimal"]
    }
  }
}
```

Pass `courtroom setup --with-mcp` to configure this automatically.

You can also browse all 13 tools, inspect the quality score on the [Glama MCP Server listing](https://glama.ai/mcp/servers/krishnanvignesh/courtroom), or test the server online using [MCP Inspector](https://glama.ai/mcp/inspector).

</details>

---

## Collaborate & contribute

Courtroom is open-source (MIT) and built with the community. Jump in on:

- **Go, Rust, Java & C# Bailiff parsers** ([`evidence.py`](https://github.com/krishnanvignesh/courtroom/blob/main/src/courtroom/evidence.py), [`interface_extract.py`](https://github.com/krishnanvignesh/courtroom/blob/main/src/courtroom/interface_extract.py)) — extend `$0.00` AST & public-interface stripping beyond Python and TS/JS.
- **Windsurf, Cline, Aider & Codex hook adapters** ([`hooks.py`](https://github.com/krishnanvignesh/courtroom/blob/main/src/courtroom/hooks.py), [`guard_core.py`](https://github.com/krishnanvignesh/courtroom/blob/main/src/courtroom/guard_core.py)) — native pre-edit, shell, and stop adapters.
- **Community domain presets** ([`skills/courtroom/presets/`](https://github.com/krishnanvignesh/courtroom/tree/main/skills/courtroom/presets)) — `security-audit`, `sql-migrations`, `fastapi-backend`.
- **Expand the Open Benchmark Suite** ([`benchmarks/`](https://github.com/krishnanvignesh/courtroom/tree/main/benchmarks)) — add real-world bug fixtures, new languages, or adversarial bypasses.

Check the [**Public Roadmap**](https://github.com/krishnanvignesh/courtroom/blob/main/ROADMAP.md), browse [**open issues**](https://github.com/krishnanvignesh/courtroom/issues), or read [**CONTRIBUTING.md**](https://github.com/krishnanvignesh/courtroom/blob/main/CONTRIBUTING.md).

> ⭐ **If Courtroom catches one sneaky `.skip`, `@ts-ignore`, or off-scope edit, please [give the repo a star](https://github.com/krishnanvignesh/courtroom)** — it helps other developers discover the project!

---

[Live Interactive Demo](https://krishnanvignesh.github.io/courtroom/) · [Benchmarks](https://github.com/krishnanvignesh/courtroom/blob/main/benchmarks/RESULTS.md) · [Architecture Deep Dive](https://github.com/krishnanvignesh/courtroom/blob/main/docs/HOW_IT_WORKS.md) · [Public Roadmap](https://github.com/krishnanvignesh/courtroom/blob/main/ROADMAP.md) · [Contributing](https://github.com/krishnanvignesh/courtroom/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/krishnanvignesh/courtroom/blob/main/CHANGELOG.md) · [Security](https://github.com/krishnanvignesh/courtroom/blob/main/SECURITY.md) · [MIT License](https://github.com/krishnanvignesh/courtroom/blob/main/LICENSE)

<!-- mcp-name: io.github.krishnanvignesh/courtroom -->
