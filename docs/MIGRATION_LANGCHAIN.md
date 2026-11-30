# Migration to LangChain / LangGraph components (D-086)

**Goal.** Use components the community already uses and tests, wherever one does the job. CodeMitra keeps only
what no component does (the finish gate and the small-model fixes), written as custom LangChain middleware on top.
That makes CodeMitra more credible and easier to reproduce. Since D-090 (2026-11-30) it is the only engine: the
classic loops are deleted, and the last state with both is git tag `classic-baseline` (commit b367ea4).

## What maps to what

| Part | Classic (`app/core/loop.py`) | LangChain / LangGraph (`app/core/engine_lc.py`) |
|---|---|---|
| The loop | a `for step in range(max_steps)` loop | `langchain.agents.create_agent`: a LangGraph graph, model node and tool node |
| Tools | `run_tool` dispatch | `StructuredTool` per CodeMitra tool spec (same names, schemas and descriptions, incl. the harness overrides), run by LangGraph's tool node |
| Step limit | `max_steps` in the loop | `ModelCallLimitMiddleware(run_limit=max_steps)` |
| One retry on a failed call | `for attempt in range(2)` | `ModelRetryMiddleware(max_retries=1)` |
| Old tool output dropped | `_compact` at 75% of num_ctx | `ContextEditingMiddleware` + `ClearToolUsesEdit(trigger=75%, keep=4)` |
| A full context | fresh round at 90% with a handoff note | `SummarizationMiddleware(trigger=90%, keep=8 messages)`, counting the history as context editing leaves it, plus CodeMitra's code-written facts (files changed, last test result) added after the summary |
| Call timeout, old thinking not sent back, traces, tool calls written as text, tokens, events | in the loop | `MitraModel` middleware (`wrap_model_call`) |
| Finish gate: done only when the check passes; earlier checks (E-167); scope (E-164); edge-case round (E-166); missing library (E-152); loop-guard ladder; empty replies; fresh rounds after repeated failures | in the loop | `MitraControl` middleware (`before_model`, `after_model`, `wrap_tool_call`) |
| Records | `Recorder` | the same `Recorder`, same rows; `start` and every trace now say `engine` |

## Phases

| Phase | What | Status |
|---|---|---|
| 1 | The solve loop: `codemitra solve`, plans (`--plan`), `night`, `/run` in the chat, `improve`, `practice`, the spec benchmark (`engine_lc.py`) | **done** 2026-11-25, the default (D-087) |
| 2 | The chat turn, every path (phased, one, explain, reply) (`chat_lc.py`): a LangGraph graph, every classic step a middleware hook, the tools in a hook on the main thread | **done** 2026-11-25, the default (D-087) |
| 1b | Measure: the spec benchmark, new engine vs the `classic-baseline` tag, same model, same items, 3 repeats each (Kaggle, about 5 GPU hours per arm). A non-inferiority check: within noise means done; clearly worse means a behaviour changed, so find it | next: needs your go |
| 1c | Delete the classic loops (`loop.solve`, `ChatSession._turn`, `loop.run_plan` bodies) and the engine switch | **done** 2026-11-30, before 1b (D-090) |
| 3 | More components, each tried and measured on its own: `langchain-mcp-adapters` for the MCP connection, `LLMToolSelectorMiddleware`, `ModelFallbackMiddleware` (Kaggle down: laptop model), `PIIMiddleware` beside `scrub.py`, LangGraph checkpoints for resume | ideas (each changes behaviour, so each gets its own measurement) |

No fallback engine since D-090. The classic arm for 1b: `git worktree add ..\codemitra-classic classic-baseline`, then
run `bench/specbench.py run --engine classic` there.

**Why the chat does not use LangGraph's tool node.** The tool node runs a reply's tools in a worker thread (verified:
the model and the hooks run on the main thread, the tools do not). The chat's tools ask you to approve a diff, and
ctrl+c only reaches the main thread, so the chat runs its tools in the `after_model` hook, one at a time, in order.
The solve loop has nobody to ask, so it uses the tool node with `max_concurrency=1`.

## The LangChain / LangGraph list (D-088)

| # | Item | Status | Where | Tests |
|---|---|---|---|---|
| 3 | The chat's model call through create_agent's model handler | built | `chat_lc.py` `_ScreenModel` | the chat suite on both engines |
| 4 + 6 | The plan runner as a LangGraph graph, a SQLite checkpoint after every task, `--resume` | built | `plan_lc.py`, `solve --plan X --resume` | `tests/test_plan_langgraph.py` |
| 5 | Approval as a LangGraph interrupt | not adopted: a resumed node runs again from its start (the reply's earlier tool calls would run twice); the approval already runs on the main thread inside the graph | D-088 | - |
| 7 | MCP through langchain-mcp-adapters | blocked: the adapters need mcp < 2, CodeMitra uses the SDK 2.3 (E-180) | D-088 | - |
| 8 | Remote down: the laptop model goes on | built (ModelFallbackMiddleware; refused when the history does not fit or RAM < 11 GB) | `engine_lc.py` `_LaptopFallback`, `cli.py` | 3 tests in `test_engine_langgraph.py` |
| 9 | No secret leaves the machine on a remote model | built (PIIMiddleware, CodeMitra's patterns as the detector) | `engine_lc.py` `secret_guard`, `scrub.secret_spans`, `chat_lc.py` | solve + chat tests |
| 10 | The tricky-inputs checklist before done | built, off until measured (`CODEMITRA_CHECKLIST=1`, `specbench --checklist`) | `finish_gate.py`, `engine_lc.py` | `tests/test_checklist_d086.py` |

## Every feature: component or ours (review 2026-11-25)

| Feature (where) | LangChain / LangGraph component | Decision | Phase |
|---|---|---|---|
| Solve loop (`loop.py`) | `create_agent` + ModelCallLimit, ModelRetry, ContextEditing, Summarization | **migrated** (opt-in) | 1 |
| Tools (`tools.py`) | `StructuredTool`, run by LangGraph's tool node | **migrated**; the tool code stays ours (folder-confined, read before edit) | 1 |
| Chat loop (`chat.py` `_turn`) | `create_agent`, streaming with `stream_mode="messages"`, `HumanInTheLoopMiddleware` for diff approval | migrate | 2 |
| Resume, threads (`resume.py`, `threads.py`) | LangGraph checkpointer (SQLite; needs `langgraph-checkpoint-sqlite`) | migrate with the chat | 2 |
| Finish gate, grounding, evidence report | none | ours, as middleware (the chat's version moves in phase 2) | 1 / 2 |
| Tool calls written as text (`parse.py`) | none (create_agent expects native tool calls) | ours, in `MitraModel` | 1 |
| MCP client (`mcp.py`) | `langchain-mcp-adapters` (`MultiServerMCPClient`, `load_mcp_tools`) | use it for the connection and tool conversion; keep our trust layer (`allow` / `ask`, project trust, `env_commands`), which it does not have | 3 |
| Many tools in view | `LLMToolSelectorMiddleware` | try once MCP adds many tools; measure | 3 |
| Kaggle down mid-run | `ModelFallbackMiddleware` (Kaggle model first, laptop model second) | try; needs free RAM for the laptop model | 3 |
| Secrets in logs (`scrub.py`) | `PIIMiddleware` (emails, cards, IPs; custom detectors) | add for PII, keep our secret patterns as its custom detectors | 3 |
| Web search (`agents/web.py`) | `langchain_community` `SearxSearchWrapper`, `DuckDuckGoSearchRun` | optional: ours is small and works offline-first; switch only if it gets bigger | 3 |
| Plans with checks (`plans.py`, `planner.py`) | `TodoListMiddleware` (in-run todos, no checks) | ours: a plan task needs a check that fails first | - |
| Request sorting, roles (`intent.py`, `roles.py`) | `ModelRouterMiddleware` (beta, a model decides) | ours: rules in code suit a 9B better | - |
| Memory notes (`memory.py`) | LangGraph Store | ours: Markdown files for Obsidian (D-043) | - |
| Records, traces, replay (`store.py`, `replay.py`) | LangSmith (cloud) | ours: local first; the new engine writes the same rows | - |
| Self-improvement (`harness.py`, `improve.py`) | none | ours; the harness rules and tool texts reach both engines | - |
| Kaggle proxy, dashboard, benchmarks | none | ours | - |

## Review findings (2026-11-25), fixed before the first live run

1. **LangGraph's tool node runs a reply's tool calls in parallel threads.** A `write_file` and a `run_tests` in one
   reply could race, and the gate's state is not thread-safe. Fixed with `max_concurrency=1`, so the calls run one at
   a time, in order. `test_tool_runs_never_overlap` fails without the fix.
2. **SummarizationMiddleware counted the history before ContextEditing cleared it**, so it would have spent a model
   call where clearing was enough. It now counts with `cleared_tokens`.
3. **A finished task could pay for a summary call**, because the summarization hook ran before our end check.
   `MitraEnd` now runs first.
4. **The summary call had no timeout and no trace**, against the non-negotiables. `_Timed` gives it the call
   timeout and a trace row (purpose `compact`), and its tokens count.
5. **The model call ran in a thread without LangChain's context.** It now runs with a copy of the contextvars.
   `model_error` rows also count attempts again (0, 1), as the classic loop did.

These are E-173 to E-177 in the ERROR_LOG. E-178 is the chat's tool thread, and E-179 is the fallback for a missing
langchain.

## Checks done before the first live run (2026-11-25)

| Check | Result |
|---|---|
| The tool JSON the model gets, classic vs new | byte-identical (3,136 characters) when both existed, so the prompt budget and its CI check still hold; a test keeps the new engine's JSON equal to the measured specs |
| langchain / langgraph not installed (an update without the reinstall) | an error naming the reinstall command (E-179; until D-090 the classic loop ran instead) |
| A fresh install from pyproject | resolves cleanly (`uv pip check`) to newer versions (langchain 1.5.2, langgraph 1.2.24, langchain-core 1.8.4); the 71 engine and chat tests pass on them |
| The full suite | passed on both engines (1,535) at `classic-baseline`; passes on the only engine after D-090 |
| ERROR_LOG / FIX_LOG / LESSONS / CHANGELOG / README | E-173..E-179, F-168..F-174, L-065, an Unreleased entry, a README paragraph |

Still open: the live runs (local and Kaggle, solve, plans, chat paths, night), `trace check` and `trace replay` on
new-engine records, the side-by-side benchmark (1b), the chat's model calls on
LangChain components, phase 3.

## How to test it yourself

From this checkout (the installed `codemitra` is still 0.8.9), with the shared venv:

```
cd C:\Users\prash\projects\langchain\portfolio\05-codemitra
..\..\.venv\Scripts\python.exe -m app.main                       # the chat, on the new engine
..\..\.venv\Scripts\python.exe -m app.main solve "make the tests pass" -w <project>
..\..\.venv\Scripts\python.exe -m app.main solve --plan <plan.md> -w <project>
```

Check the records (`<project>/.codemitra/runs/...jsonl`): a solve's `start` row and a chat's `turn_start` row say
`"engine": "langgraph"`.

## Known differences

- A full context is summarized by the model (SummarizationMiddleware) instead of a fresh round with only a
  code-written note. To keep the facts honest, CodeMitra adds its own code-written facts right after the summary.
- `ModelCallLimitMiddleware` counts model calls, so a call written as text still counts as one step.
- A scripted test model that is not a LangChain chat model gets no summarization (it cannot summarize).
