> **Archived 2026-12-10** (done or parked; see [ROADMAP](../ROADMAP.md) and [STATUS](../STATUS.md)).

# CodeMitra next to 12 other coding agents (2026-12-04)

Why: the user asked to compare features, tools, MCP, plugins, skills and the rest, "so that we can finalize", together
with the ideas adopted so far. The rule from D-095 still holds: **one goal** (CodeMitra completes real tasks in your
own projects, each decided by a real test, with no false "done"). A feature goes in only if it serves that goal on a
9B model, an 8 GB GPU and Windows. Everything else is "not now" or "never", with the reason.

Sources: the official docs and repos read today (Claude Code, Codex CLI, Gemini CLI, OpenCode V2, Hermes Agent) and
the clones in `references/` (Qwen Code 1.0 preview, nanocoder 1.32, Aider 0.86.2, little-coder 0.0.2, SWE-agent,
mini-swe-agent, Mingbird 3.1.11). Facts not confirmed in a primary source are marked (?). The ideas already adopted,
source by source, are in [the adoption table](#4-ideas-already-adopted).

## 1. The basics

| Agent | License | Fully local models | Edit format | MCP | Instruction file |
|---|---|---|---|---|---|
| Claude Code | proprietary | no official way (Anthropic-format proxy only) | exact search/replace + whole file | client: HTTP, stdio, WS | CLAUDE.md (reads AGENTS.md), auto MEMORY.md |
| Codex CLI | Apache-2.0, Rust | yes: `--oss` (Ollama, LM Studio), `[model_providers]` | `apply_patch` diff envelope | client: stdio, HTTP (+OAuth) | AGENTS.md chain, 32 KiB cap |
| Gemini CLI | Apache-2.0, TS | no (Gemini API format only); since 2026-06 superseded by Antigravity CLI for free users | search/replace (+ `instruction` field) | client: stdio, SSE, HTTP | GEMINI.md (name configurable) |
| Qwen Code | Apache-2.0, TS (Gemini CLI fork) | yes: OpenAI-compatible `baseUrl` | str_replace + whole file | client: stdio, SSE, HTTP, WS | AGENTS.md / QWEN.md |
| OpenCode V2 | MIT, TS | yes: Ollama / LM Studio / vLLM auto-found | search/replace; `patch` only for GPT | client: stdio, HTTP (+OAuth) | AGENTS.md tree, CLAUDE.md fallback |
| Hermes Agent | MIT, Python | yes: custom endpoint, LM Studio; needs ≥ 64K context | old→new `patch` + whole file | client (+ server plugin) | .hermes.md > AGENTS.md > CLAUDE.md, SOUL.md |
| nanocoder | MIT, TS | yes: Ollama, llama.cpp, LM Studio, vLLM, MLX… | string_replace, SEARCH/REPLACE, whole file | client + **server** | AGENTS.md |
| Aider | Apache-2.0, Python | yes: Ollama via LiteLLM | 9 formats (whole, diff, udiff…) per model | no | none (`--read`) |
| little-coder | Apache-2.0, Python | yes: Ollama, LM Studio | str_replace; Write on an existing file refused | client: stdio, HTTP | CLAUDE.md, AGENTS.md |
| SWE-agent | MIT, Python | yes via litellm | str_replace_editor, lint-gated windowed edit | no | none |
| mini-swe-agent | MIT, Python | yes via litellm | bash only (sed/cat) | no | none |
| Mingbird | Apache-2.0, Python | **local only**: Ollama, OpenAI-compatible | find/replace; overwrite needs `replace=true` | client: stdio, routed by category | AGENTS.md, 3000-char cap |
| **CodeMitra** | Python (LangChain) | **local first**: Ollama, Kaggle GPU as a remote Ollama | search/replace (exact, then loose) + whole file; whole functions in the fix flow | client: stdio, Streamable HTTP; `/mcp import cursor|vscode` | AGENTS.md, CLAUDE.md + project memory |

## 2. Extending and controlling it

| Agent | Plugins | Skills | Hooks | Subagents | Permissions | OS sandbox | Undo | Headless |
|---|---|---|---|---|---|---|---|---|
| Claude Code | yes + marketplaces | yes | 34 events, 5 handler types | yes | 6 modes + allow/ask/deny rules | macOS, Linux (not native Windows) | checkpoint per prompt, `/rewind` | `-p`, Agent SDK, GH Actions |
| Codex CLI | yes (bundle skills, MCP, hooks) | yes | 14 events | yes | sandbox × approval policy, Starlark rules | macOS, Linux, **Windows** | none (resume, fork) | `exec`, SDKs, GH Action |
| Gemini CLI | extensions | yes | 11 events | yes (exp.) | 3 modes + policy engine | Docker, Seatbelt, Windows | rewind (off by default) | `-p`, GH Action |
| Qwen Code | yes + marketplaces | yes | ~29 events | yes | 5 modes | bwrap, Landlock, Docker | file history, `/rewind` | `-p`, GH Action |
| OpenCode V2 | JS/TS plugins | yes | via plugins | yes (build/plan, explore) | ordered allow/ask/deny | **none** | shadow-git snapshot per step, `/undo` `/redo` | `run`, server, SDK, ACP |
| Hermes Agent | yes | yes + Skills Hub, **writes its own** | shell hooks | yes | smart (an LLM rates commands) / manual / off | Docker, Modal… | `--checkpoints`, `/rollback` | oneshot, ACP, 20+ chat apps |
| nanocoder | `.mjs` plugins | yes | 6 events | yes | 5 modes, mutation firewall | macOS, Linux | `/checkpoint` | `run --json` |
| Aider | no | no | no | no (architect/editor) | confirm prompts | no | git commit per edit + `/undo` | `--message` |
| little-coder | yes | yes | no | yes | 3 modes, safe-prefix list | no | `/checkpoint`, `/rewind` | `-p` |
| SWE-agent | tool bundles | no | agent hooks (code) | no | blocklists | Docker / Modal (SWE-ReX) | `undo_edit` | batch runs |
| mini-swe-agent | no | no | no | no | human / confirm / yolo | Docker, bwrap… | no | `-y`, batch |
| Mingbird | no | 17 .md skills on demand | no | headless, one level | 5-ring safety net | subagent sandbox | `.bak` + trash, crash resume | CLI task file |
| **CodeMitra** | no | yes (Claude format; triggers inject them for a 9B) | no user hooks | no (roles: builder / chat models) | approve / auto / plan / read-only; tests read-only; secret files never read | **no** | `/undo [all]`, plan checkpoints, rollback journal | `solve --json`, `night`, Kaggle |

## 3. What matters for a 9B model

| Feature | Who has it | CodeMitra |
|---|---|---|
| Text tool-call fallback (XML/JSON in the reply) | nanocoder, little-coder, SWE-agent (6 parsers), Hermes (?) | ✅ `parse.py` (Qwen3-Coder XML) |
| Loop guard by call signature, escalating | Mingbird, nanocoder (3 repeats), little-coder | ✅ the Mingbird ladder + stream guard |
| Thinking budget: abort the stream, retry without thinking | little-coder | ✅ 2048, thinking carried over (D-095) |
| Format-error re-ask, then stop | SWE-agent (3), mini-swe-agent (3), nanocoder (2) | ✅ empty/failed reply = error |
| Tool tiers by model size (fewer tools, shorter prompt) | nanocoder `/tune` (≤4B: 8 tools, ~200-token prompt) | 🟡 the prompt budget is fixed at ~3K; no tiers |
| Per-model settings table | Aider, little-coder, nanocoder | 🟡 roles + sampling profiles + context per model |
| Old tool outputs cleared, recent kept | SWE-agent (last 5: +3.0), Qwen Code, Gemini CLI, little-coder | ✅ D-097: last 5, always on since D-103 (`KEEP_OBS`, `app/core/engine_lc.py`) |
| Repeat read of an unchanged file returns a stub | nanocoder | ✅ D-097, always on since D-103 (only while the earlier read is still in view) |
| Long output: head + tail + how to see the rest | mini-swe-agent, nanocoder | ✅ `failing_part` + spill file |
| Lazy MCP: one find/call pair instead of every schema | Qwen Code, Claude Code, Codex (`tool_search`) | ❌ `mcp_find` / `mcp_call` removed (D-101: 0 model MCP calls); parked by the final plan at the top of [ROADMAP.md](../ROADMAP.md) (D-104) |
| Skills listed briefly, opened on demand | Hermes (3 levels), Claude Code, Mingbird | ✅ index + `use_skill` + triggers |
| Edit that breaks the file refused | SWE-agent (lint gate) | ✅ Python, JSON, TOML, YAML; edit_file, and write_file over a file (D-095, D-097) |
| A missed edit shows the real lines | nanocoder, Aider | ✅ (D-095) |
| The agent sees its diff before it submits | SWE-agent | ✅ D-097, still behind `CODEMITRA_LOOP_EXTRAS=1` (off by D-103; once, before done) |
| Finish gate: re-check before "done" | Mingbird | ✅ + done only after the harness re-runs the tests |
| Fixed flow instead of a free loop | Agentless (not an agent CLI) | ✅ fix flow + build flow (D-096); the fix flow is the default for a fix task with a failing test since D-103 (`fix_fits` in `app/core/solve_flow.py`, `app/core/cli.py`) |
| A benchmark in the repo | Aider, little-coder, nanocoder, SWE-agent, Mingbird | ✅ Polyglot, personal, spec bench |
| Learns from its own runs | Hermes (writes skills; background review), Harness² | 🟡 `improve` / `coach` (rules through a fair gate); parked |

**Where CodeMitra is ahead:** honest done (the finish gate, done only after a harness re-run, tests read-only), the
fix flow, a 9B-specific harness with measured fixes, and its own benchmarks. Only Mingbird and little-coder are
built for small models in the same way.

**Where the field is ahead and it does not touch the goal:** plugins, user hooks, subagents, an OS sandbox, IDE and
desktop apps, chat-app gateways, an SDK, GitHub Actions. These are for large models, teams and many users.

## 4. Ideas already adopted

| Source | Idea | Built | Live-tested |
|---|---|---|---|
| Qwen model card | coding sampling | full | yes |
| Ollama #14493 | XML tool-call parsing | full | yes |
| reasoning-loops paper | stream guard | full | yes |
| Mingbird | anti-loop ladder, finish gate, harness runs tests | full | yes |
| Harness² | stop rules as code (stuck guard, budget, done after re-run) | full | yes |
| AlphaCodium, Mistral cookbook, Aider | build flow (quoted tests, generate-check-repair, whole file) | full | no |
| Agentless | fix flow (traceback instead of LLM localization; 1 patch per round, no voting) | simplified | no |
| little-coder | visible-tests protocol; thinking cap + carry-over | full | no |
| SWE-agent | edit that breaks the file refused | Python, JSON, TOML, YAML (D-097) | no |
| nanocoder | closest lines on a miss; failure capsule; repeat-read stub | full; the loop gets the capsule and the stub, always on since D-103 | no |
| Qwen Code / Qoder | no-op edit error; output cap fitted to context; calls left | full; the output cap in the chat too (D-097); calls left in solve, and in the chat at 5 or fewer (D-102 P4) | no |
| SWE-smith | bugs planted in your projects | full (3 Trip tasks) | no |

## 5. To finalize (proposal, for your decision)

**Keep, it is the product:** the tool loop + guards, the fix flow, the build flow, the finish gate, read-only tests,
Ollama-first with the Kaggle remote, skills, the MCP client, `/undo`, `solve` / `night`, the benchmarks.

**Now (2026-12-08):** D-103 set the defaults without the run. Items 1 and 3 and the failure capsule are always on;
item 2 (the diff review) stays behind `CODEMITRA_LOOP_EXTRAS=1`; the fix flow is the default for a fix task with a
failing test. See the final plan at the top of [ROADMAP.md](../ROADMAP.md) (D-104).

**Built 2026-12-04 (D-097), behind one switch `CODEMITRA_LOOP_EXTRAS=1`; the run decides the default:**
1. Clear old tool outputs, keep the last 5 (SWE-agent +3.0; Qwen Code, Gemini CLI, little-coder do it). For long
   tool-loop runs.
2. Show the agent its diff before "done" (SWE-agent review-on-submit). Aimed at false done and E-164-style scope slips.
3. A stub for a repeat read of an unchanged file (nanocoder). Saves context on a 9B.
4. The stream guard in the chat (the known gap): built, always on, with the output cap fitted to the context.

**Not now (useful, not for the goal):** tool tiers by model size and a per-model table (when 4B comes back), a learning
loop that writes skills (Hermes; parked with self-improvement), user hooks, plugins, subagents, an MCP server mode,
per-step snapshots in a shadow git store (OpenCode; `/undo` covers today's need), Windows sandbox.

**Never (wrong for a local 9B tool):** apply_patch diffs (small models write them badly), an LLM rating every command
(costs a model call per command), chat-app gateways, IDE/desktop apps, marketplaces, a 64K-context floor.
