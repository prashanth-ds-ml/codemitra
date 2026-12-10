> **Archived 2026-12-10** (done or parked; see [ROADMAP](../ROADMAP.md) and [STATUS](../STATUS.md)).

# One agent: CodeMitra as one simple coding partner (design note, I-40)

> **Current state (2026-12-06):** this is a design document; what is built today, with every flow, tool and MCP
> server, is in [FLOWS_AND_TOOLS.md](../FLOWS_AND_TOOLS.md). `mcp_find` / `mcp_call` were removed (D-101) and the
> model gets no MCP tools.

Status (2026-12-08): **design agreed (D-092); parked by the final plan at the top of [ROADMAP.md](../ROADMAP.md)
(D-104).** Step 1 never ran. It comes back when run records show chat failures caused by the phase layer. Built:
part 4, the coverage fix (E-186, `app/core/evidence.py`); part 6, the coding-partner prompt in both chat prompts
(D-092); and the scenario driver `bench/chatscenario.py`. Part 5 is half done: `mcp_find` / `mcp_call` were removed
(D-101); MCP tools as normal tools are parked. The old installed 0.8.9 chat is the "before". Written 2026-11-30 after a live chat (the installed 0.8.9) where
problems 2-5 of a practice file were reported "solved, 0 errors, all tests passed", but only problem 1 had a test.

## The goal

CodeMitra should work like Claude Code, Codex or Antigravity, but fully local and self-improving: **one loop, good
tools, a few guards a small model needs.** You talk normally, it reads, changes, checks and reports; it says "done"
only when a check passed, tracks multi-step work, and asks only when it cannot decide.

## How it is today

Two agents around LangGraph's `create_agent`, plus a routing layer in the chat:

| Piece | Where | What it does |
|---|---|---|
| Solve agent | `engine_lc.py` (638 lines) | unattended: `solve`, plans, night, benchmarks. Finish gate, loop guard, scope check, laptop fallback, secret guard, context trimming and summary |
| Chat agent | `chat_lc.py` (398) + `chat.py` (1,769) | interactive. Tools run in a hook on the main thread (diff approval, ctrl+c) |
| Request classifier | `intent.py` (231) | sorts each message: small talk / question / small / big / ... |
| Five chat paths | `main.py` ~4530-4565 | `phased` (D-071), `converse`, `reply` (one call, no tools, D-068), `explain` (read only, 6 steps), `turn` |
| Phases | `chat.py` `PHASES`, `_phased_body`, `offered_phase`, `is_go_ahead`, `text_phase` | the model gets **no file tools** until it picks a phase tool (`look_at_code`, `make_change`, `propose_plan`, `look_up`); each phase has its own tools, note and step budget |
| Talk on the laptop | D-074 | the decide call on the laptop model, the work on Kaggle |
| Chat prompt | `PHASED_PROMPT` | "thinking partner", "talk like a person", "end with one short question" |
| MCP | `app/mcp.py` (1,020) | works; reached only through `mcp_find` / `mcp_call`. 0 calls in every recorded chat since 2026-11-07 |

**What this causes (seen in the 2026-11-30 chat):**
- **It talks instead of working.** Turns 11 and 13: after "yes" it described the next problem and asked a question.
  It's partly the prompt ("end with one short question") and partly the phase step: no tools until it picks a phase.
- **Its claims aren't backed.** "Passed" came from problem 1's test. `_test_after_change` runs the folder's tests,
  and `evidence.not_checked` never asks whether a test covers the changed code file.
- **No tracking.** Plans and `codemitra status` exist, but the chat reaches the planner only for a "big" request.
  The counts came from the model.
- **The benchmark doesn't measure what you use.** The spec benchmark runs the solve agent; you use the chat agent.
- **Fixes land twice or once.** A guard in `engine_lc.py` doesn't reach the chat, and the other way round.

## The design

```
                      one agent (create_agent + CodeMitra middleware)
                                       |
             +-------------------------+-------------------------+
       interactive (chat)                               unattended (solve, plans, night, benchmarks)
       you approve diffs, see it stream,                no approval; writes only in its folder;
       can interrupt                                    hard step / time limits
```

### 1. One agent, two modes
- One `build_agent(mode)` in place of `engine_lc.solve` and `chat_lc.turn`. The mode switches only:
  - approval;
  - streaming to the screen;
  - where the tools run: main thread for both (already one at a time in solve, so solve loses nothing);
  - limits.
- The chat and solve share the middleware: finish gate, loop guard, test-after-change, evidence, claims check,
  context trimming and summary, fallback and secret guard.
- The plan runner (`plan_lc.py`) stays a LangGraph graph. Each plan task calls the same agent in unattended mode.

### 2. The model calls the real tools directly
- **Gone:** the phase layer (phase tools, `PHASES`, `_phased_body`, offered/go-ahead detection, text phases).
- **Gone:** the five paths, and `intent.py` as a router.
- **One path:** every message goes to the agent with all tools. A greeting simply gets an answer without tools, as in
  Claude Code.
- `intent.py` may stay as a label on the record (what kind of request it was) for the stats, not for routing.
- D-074 (talk on the laptop, work on Kaggle) goes with the phases: one model, one place per turn.

### 3. A todo list built from the records
- When the agent starts work with several parts, it writes a short todo list with a `todo` tool, as Claude Code does.
- CodeMitra keeps the list. Each item's status and numbers come from the records, not from the model:
  - tests run;
  - failures;
  - attempts;
  - files changed.
- It reuses the plan code (`plans.py`, `codemitra status`), not a new system. The list is shown on screen and saved in
  `.codemitra/`, so it survives a restart.

### 4. "Passed" means a test covered the change
- After a change to a code file, the tests run as now. The result counts as **checked** only when a test file imports
  or names the changed module.
- Otherwise the model is told: "no test covers `problem_05.py`. Write one, or tell the user it is untested."
- The evidence block says the same. The fix goes in `chat._test_after_change` (moved into the shared middleware) and
  `evidence.not_checked`.
- It's a bug in the baseline too: ERROR_LOG + FIX_LOG, with a regression test.

### 5. MCP tools as normal tools
- Drop `mcp_find` / `mcp_call` (roadmap 4.1).
- An enabled server's few relevant tools (allow-listed in `mcp.json`, 2-4 per server) appear in the tool list like
  CodeMitra's own. Calls go through the existing trust layer, approval and records.
- Their schemas count against the prompt budget (SCOPE: ~3K tokens). A server's tools are added only while it is
  enabled for the project.

### 6. A prompt for a coding partner
- **Replace** "thinking partner, talk like a person, end with a question" **with**:
  - do the work until done or blocked;
  - check before claiming;
  - ask only for a real decision or a risky action;
  - short and plain, no small talk or emojis;
  - say up front when something is slow, untested or uncertain.
- The prompt stays within the CI-checked budget.

## What each piece becomes

| Today | After |
|---|---|
| `engine_lc.py` middleware (MitraModel, MitraControl, MitraEnd, fallback, secret guard) | **kept**, shared by both modes |
| `chat_lc.py` `ChatStep` (tools in a hook on the main thread) | **becomes the shared tool runner** |
| `chat.py` `ChatSession` | **shrinks** to the session: records, focus folder, approval hooks, corrections, notes, the screen |
| `_test_after_change`, `_finish_gate`, grounding (`turn` claims check) | **moved into the shared middleware** |
| `_phased_body`, `PHASES`, `offered_phase`, `is_go_ahead`, `text_phase`, `reply`, `converse`, `explain`, `phased` | **removed** |
| Chat-only small-model fixes (E-101 reminder, E-124 nothing to read, E-146 text phase, `guard_runaway`, `repair_history`, remote-gone handling) | **each looked at:** kept as middleware if it fixes something the new path can still hit, removed with a note in FIX_LOG if not |
| `intent.py` | a label on the record, or removed |
| `main.py` five-path routing | one call |
| Planner for a "big" request (Stage 2.1) | the agent's own todo list. `/plan` and `solve --plan` stay for spec-driven builds |
| `mcp_find` / `mcp_call` | the server's tools directly |

Expected result: about half of `chat.py` and most of the routing in `main.py` go away; one place to fix things.

## How we know it is better

**A fixed chat scenario from your own work.**
- Use your `coding_test/Python Practice Problems.md`: 12 problems with test cases. Script the same messages every run:
  - "solve them one at a time";
  - "track errors and turns";
  - "yes to all".
- Run it on Kaggle, qwen3.5:latest, 3 repeats.

| Measure | Old 0.8.9 (2026-11-30) | Target |
|---|---|---|
| "Passed" claims not backed by a test of that problem | 4 of 5 | 0 |
| Problems with a real test that passes | 1 of 5 | 12 of 12 |
| Turns that only talked after an agreed plan | 2 | 0 |
| Reported counts that match the records | no | yes |
| Your messages needed for 12 problems | 1 per problem | 1-2 total |

**Also, the existing gates:**
- the spec benchmark: must not drop, since it now measures the same agent you use;
- the full test suite;
- the prompt budget check.

## Order of work

Each step is measured on the scenario before the next one, and each ends with the test suite green.

1. **Measure the baseline as it is** (no code): the scenario on today's chat, 3 repeats, with `architecture = "phased"`
   (default) and `"one"` (already built), plus `codemitra score` on both. Sets the "before" and tests the D-071 result
   again on the new engine.
2. **The coverage fix** (part 4): small, a real bug, useful on its own.
3. **One agent, two modes** (part 1): the solve path moves onto the shared runner first, with the spec benchmark
   unchanged, then the chat.
4. **Drop phases and paths, new prompt** (parts 2 and 6): the big behaviour change; the scenario shows whether it helps.
5. **Todo list from the records** (part 3).
6. **MCP tools directly** (part 5): GitHub and git first.

## Risks

- **Phases won an A/B once.** D-071 (2026-11-11, qwen3.5 at 64K, `codemitra score`, 19 behaviour tasks, one run each):
  - phased: 13/19 in 8.3 min;
  - router: 12/19 in 13.1 min;
  - one loop: 11/19 in 8.6 min.

  It was a small set, one run, the classic loop, and before the finish gate and evidence existed. But it's the only
  number we have. The one-loop path still exists (`architecture = "one"`, `chat.converse`). So step 1 runs the
  scenario on **both** `phased` and `one` and repeats the 19-task score. That tells us before any refactor whether
  dropping the phases costs anything. Step 4 is measured on its own and can be reverted.
- **Many small fixes live in `chat.py`,** each from a logged error. Every one is reviewed in step 3, none dropped silently.
- **More tools in view** (all tools in every turn, plus MCP) costs prompt tokens and may confuse a 9B. The budget check
  and the scenario catch it.
- **Size:** steps 3-4 are a real refactor, a few days, not a tweak.

## Answered (user, 2026-11-30)

1. **Approval:** "accept all". It already exists: shift+tab cycles ask → auto-edit → plan, and auto-edit is accept
   all (installs still ask). The unified agent keeps the session modes as they are; diffs are still shown and recorded.
2. **Todo list:** only for multi-step work.
3. **Kaggle:** every turn runs where the model is, small talk included; D-074 goes.

Still needed: the user's go for step 1 (the measurement, on Kaggle), then for each later step.
