# CodeMitra roadmap: a proper coding partner on small local models (2026-11-18, order revised the same day)

**This is the one plan.** It replaces the "Next up" list in [PLAN.md](archive/PLAN.md) (2026-11-07) and puts the other plans
in order: [SPEC_DRIVEN.md](archive/SPEC_DRIVEN.md) (I-37), [BUILD_V09.md](archive/BUILD_V09.md) (skills, MCP, logging, dashboard,
friends' logs), [SELF_IMPROVEMENT.md](archive/SELF_IMPROVEMENT.md) §14-15. Nothing in them is dropped; each has its stage.
Evidence behind it: a research report of 2026-11-18 (kept locally, not in the repo), [MINGBIRD_REFERENCE.md](MINGBIRD_REFERENCE.md),
EVALS.md (2026-11-18 skill runs).

**The goal (unchanged):** a coding assistant and partner for my own projects that runs on local models (8 GB laptop,
Kaggle for heavy work), like Claude Code but built for small models, and that gets better with use.

**The three priorities (2026-11-18):** proper spec-driven development as the backbone; logs and traces that answer
everything we need; use the MCP servers that already exist instead of building new tools.

**The one rule:** a stage starts only when the one before it holds. From Stage 3 on, every stage ends with a number on
the spec benchmark, on **qwen3.5:9b** (the model CodeMitra uses), 3 repeats.

**The baseline (D-091, 2026-11-30):** the LangChain / LangGraph engine with qwen3.5:latest for every role (D-089,
D-090), git tag `baseline-2026-11-30`. Every stage's number is measured against its first runs; results from before
2026-11-30 (classic loop) are history.

## v1.0 finish line (D-110, 2026-12-17)

v1.0 is done when the 12 items below are done. Nothing else blocks it. The nice-to-haves (PyPI, the rest of Polyglot,
a new held-out set, G2, Gemma 12B, D2 step 5, badges, the person-only checks, a 2-minute video, package clean-up)
come after, in 1.0.x. New ideas go to SCOPE "Ideas to test", not here. (`v1-prep` is merged and pushed, 2026-12-18.)

| # | Item | State | Owner |
|---|---|---|---|
| B1 | This finish line in the plan; stale milestone issues #1-#8 closed | partial: written here; issues still open (U5) | Claude, user |
| B2 | Results in the README (G1, with intervals, pass@3, pass^3, false done, model, hardware, commit) | done on the branch | Claude |
| B3 | Benchmark check: empty start scores 0, each task solvable, always-failing tasks read by hand | done on the branch (EVALS) | Claude |
| B4 | Honest "Limitations" section in the README | done on the branch | Claude |
| B5 | No unproven claims ("learns from its mistakes", `self-improving` topic) | partial: README fixed; topic is the user's (U5) | Claude, user |
| B6 | A 15-30 s demo at the top of the README | open: script in USER_TESTS U-004 | user records, Claude embeds |
| B7 | A fresh install by another person, from the README | partial: Claude's own fresh-clone test done; a friend's is open | user (U10) |
| B8 | One-page CASE_STUDY | partial: draft written; the author rewrites it | Claude drafts, user |
| B9 | Repo clean: no personal paths, no dead links, STATUS current | done on the branch | Claude |
| B10 | SECURITY.md, CONTRIBUTING.md, private vulnerability reporting on | partial: files written; the setting is the user's (U5) | Claude, user |
| B11 | The release: stable surface stated, CHANGELOG, tag, GitHub release (not pre-release), update check sees it | partial: drafts ready; tag and release wait for U2, U12 | Claude prepares, user approves |
| B12 | One published article and post (method, results, limits) | partial: draft in POSTS.md | Claude drafts, user posts |

**Needs the user:**
- **U1** The `CODEMITRA_LOOP_EXTRAS` default. **Decided (D-111):** one done check, Change's, measured in W9.
- **U2** The version path. **Decided (D-112):** no public 0.9.0, straight to 1.0.0.
- **U3** Leave the old git history (it has old personal paths) as it is. Rewriting history is not planned.
- **U4** Maintenance only after v1.0. **Replaced (D-111):** the workflows W1-W9 are part of v1.0.
- **U5** GitHub actions only you take: close stale issues #1-#8, remove the `self-improving` topic, turn on private
  vulnerability reporting, publish the releases.
- **U6** The security contact is GitHub private reporting only (no email address).
- **U7** The contribution policy ("please open an issue before a pull request").
- **U8** Kaggle time for a benchmark rerun, only if the benchmark check finds broken tasks.
- **U9** Record the 15-30 s demo (script: USER_TESTS U-004).
- **U10** A friend's fresh install from the README.
- **U11** The case study and article: where to post, and rewriting them in your own voice.
- **U12** The final release check approval (U-003).

## v1.0 workflows (D-111, 2026-12-18)

v1.0 = the finish line above (B1-B12) + the workflows in [WORKFLOWS.md](WORKFLOWS.md). 1.0.0 ships with W1-W9; there
is no public 0.9.0 (D-112). Built in this order; each item is planned and shown before code, built with
tests, and measured where it can change results.

| # | Item | State |
|---|---|---|
| W1 | Run log: one schema for every workflow, your answers recorded, OpenTelemetry field names, kept 30 days / 500 MB (failed and learn-marked runs always), secrets-only scrubbing (E-283, before 0.9.0) | built 2026-12-18: `core/runlog.py` (begin / answer / end, OTel names, prune, copy switch); each workflow calls begin / end as it is built |
| W2 | Handoff note: written by code, `.codemitra/handoffs.jsonl`, 5 lines in Chat, last 3 kept in mind, `/last` | built 2026-12-18: `core/handoff_note.py`, `/last`, last 3 in the chat; each workflow saves its note as it is built |
| W3 | Fix: one workflow for the debug flow, fix flow, `/fix` and chat edits with failing tests; evidence step; fix memory (project, automatic) and lessons (user-reviewed) | built 2026-12-18: `core/fix_workflow.py`, `fix_memory.py`, `workbranch.py`; flow E retries by progress + evidence; lessons review UI comes with W8 |
| W4 | Change: context by code, plan with behaviour / cosmetic tasks, test first for behaviour, retries by progress (max 5), failure report, a commit per task on a work branch, the "run a script" tool (E-284), the one done check | built 2026-12-18: `core/change.py` in `plan_lc` (kinds, tries by progress, done check, report), `run_script` (E-284); keep / squash / drop at the end comes with W5 |
| W5 | Chat + router: 3 tiers, Chat never edits, ask until clear, two jobs in priority order, small-edit trial logging | built 2026-12-18: `core/router.py` (small-edit trial, two jobs), `/do` = auto-approved Change, keep / squash / drop after a plan; the `router` / `one` architectures are left in place (not the default), removal after v1.0 measurement |
| W6 | Run: ask for the start and remember it, missing-library offer, watch 8 s / servers until ready (max 30 s), "does it look right?", stop on exit, arguments | built 2026-12-18 (`app/commands/run_new.py`, `core/libs.py`); run log + handoff note for every run |
| W7 | Commands: `/new`, `/add`, `/help` with the 12 most used, preview + risk levels | built 2026-12-18; `/last` (W2), `/doctor` checks npx / uvx, every changing command logged |
| W8 | Improvement loop: summary every 20 runs or weekly, one change per round, before/after test, kept only above the noise, README progress chart | built 2026-12-18: `core/improve_summary.py`, `improve_rounds.py`; lessons review in `codemitra improve`; `improve summary` / `improve rounds`; `results/improvement.csv` |
| W9 | Measurement: G1 on Kaggle, 0.9.0 vs 1.0.0 (E-282's task fixed first); the one done check off vs on | open: needs your OK for Kaggle time and for changing E-282's task text; unattended runs already ask nothing |

## The last steps to v1.0 (D-112, 2026-12-22)

| # | Step | State | Owner |
|---|---|---|---|
| R1 | Fix the v1.0 review's findings (E-286..E-296, E-300 onwards), each with a test that fails first | see STATUS | Claude |
| R2 | Docs match the code | see STATUS | Claude |
| R2b | The terminal experience (D-113, D-114): queue, live steps, welcome, suggestions, themes, `/rewind`, quick exit | built, pushed and in the daily install 2026-12-23; your checks open | Claude, you |
| R3 | 2-3 days of real use of all 5 workflows on the daily install; root fixes only | shipped 2026-12-23 (d19efa1); the use has started | you, Claude |
| R4 | W9 on the fixed code (the 1.0 copy is made again from it): not worse than 0.9.0 beyond the noise | open: moved after the release (D-119); needs your OK and a free Kaggle GPU, 8-10 h | Claude |
| R5 | Demo (U9), a friend's install (U10), case study and article (U11), GitHub settings (U5) | open; U10: a friend's update from v0.8.9 failed 2026-12-24 and is fixed (D-117), their result is awaited | you; drafts by Claude |
| R6 | Release check (U12), tag, GitHub release, post | v1.0.0 and v1.0.1 released 2026-12-24; the post is still a draft | you |

Left for 1.0.x: CodeMitra lessons are reviewed and shown but nothing proposes one yet; the README progress chart comes
with the first kept change of the improvement loop.
Small and known, also for 1.0.x: one failed `! <command>` keeps that day's chat log for good; the improvement summary
counts "does not look right" twice; `improve rounds` stops if its CSV is open in Excel; screenshots of failed runs go by
age; `/new`, `/add` and `/try` do not check plan / read-only mode.

## Final plan (D-104, agreed 2026-12-08)

**How it was made:** three read-only audits of every plan in the folder (PLAN, ROADMAP, STATUS, SCOPE ideas, DECISIONS
D-085 to D-103, the 17 other plan documents), ERROR_LOG, USER_TESTS, the FLOWS_AND_TOOLS gaps, the four reference
notes, the code's markers and switches; each open item checked against the code, the key claims re-checked by hand.
**The rule applied to every open item:** keep it only if it serves D-095's goal (CodeMitra completes real tasks in
your projects, decided by real tests, with no false "done") or keeps the code safe to change. Everything else is
parked below with its reason and the signal that brings it back, so nothing is lost and nothing is re-argued.

### Phase A · The docs tell the truth (docs only, ~1 session) · done 2026-12-08 (e6c32e2)
- **A1 Fix the 10 contradictions found:** ROADMAP:103 (chat stream guard is built), ROADMAP:101 and STATUS:17/27/30/67
  (the run is deferred, D-103), ROADMAP:134 (P1 off by decision), SCOPE I-41 / I-7 / I-37 (built), PLAN:131-138
  (built: P14, `scrub_obj`, fault and stall tests, context warning), D-095 "10 Trip tasks" (3, E-204), ROADMAP:31
  vs :97 (`agents/response.py` already gone), PLAN M3:240-243 vs item 16, and the paused list that nothing releases
  (D-093 vs D-095): replaced by this plan.
- **A2 Archive the finished or overtaken plans** to `docs/archive/` with a one-line pointer: M2_PLAN, PLAN_FIRST,
  DASHBOARD_PLAN, FIRST_TWO_WEEKS, SESSION_GAINS_PLAN, PIPELINES, PHASES_AND_ROLES, OVERNIGHT_MODE. PLAN.md stays as
  history (it says so).
- **A3 Stale status lines and rows:** SELF_IMPROVEMENT ("nothing built": much is), SMALL_MODEL_AGENT_BRAINSTORM
  (layers 1-4 built), HANDOFF_VAULT_PLAN and BUILD_V09 (parked, below), QWEN_CODE_REFERENCE's "we have: no" rows
  (Q1-Q5, Q8, Q11-Q13 built), AGENT_COMPARISON:62 (lazy MCP removed, D-101) and :68 (fix flow is the default now),
  USER_TESTS:130 (`05-mitra` -> `05-codemitra`).
- **A4 Prune USER_TESTS:** 86 unticked boxes from 2026-11-06 to 12-06; keep the ones that test today's features, mark
  the rest superseded with the decision that did it.

### Phase B · The last false-"done" and safety holes (code, each with tests and the full suite, ~2-3 sessions) · built 2026-12-08 (B1-B4; B2's lines in solve and the fix and build flows, 2026-12-09; Q7's model-side audit replaced by the record-based lines, Q6 one sentence of four: audit 2026-12-09)
- **B1 Named files are real** (Mingbird check 4 + the open half of E-144): before "done", a file the plan or task
  names must exist, and a file the answer says it edited must show a change in the journal. One finish-gate check.
- **B2 An honest report** (Qwen Q6 + Q7): the final summary lists, from the records, what a test run after the last
  change verified and what it did not; the honest-outcome lines go into the prompts inside the ~3K budget. The chat
  prompt's stale "no tests written before code" line (`app/core/chat.py:61`) is corrected.
- **B3 Wrong-type tool arguments** (Q14): "5" -> 5, "true" -> True, a JSON string -> list, by the tool's schema,
  before the call; each fix recorded. A small model's common failed call, fixed in code.
- **B4 A backup before a shell command changes files:** `/undo` covers the write tools only (`tools.py:164`);
  `run_command` can still overwrite files with no way back. Smallest version first (design in the step: git
  snapshot in a git project, else a capped copy of the files the command may touch).
- **Why this order:** B1-B2 are the headline (false "done"), B3 cuts failed calls, B4 is safety.

### Phase C · Knowledge out of the chat prompt (P17, ~1 session + your live check) · built 2026-12-08 as per-message notes (`app/core/knowledge.py`, not ladder skills: built-in skills are measured one at a time); ~410 tokens off every phased call; your live check is in USER_TESTS
- **C1** "About you" (`chat.py:51-63`) and the mail-drafting blocks (`:102-106`, `:161-166`) move into skills; the
  prompt keeps one line pointing at them. **Your check:** ask the chat "what can you do?" and draft a mail; both
  still right (a USER_TESTS entry).

### Phase D · Clean-up so the code stays changeable (was ROADMAP phase 4, ~2 sessions)
- **D1 · done 2026-12-08:** the three local-codex modules are still used (`filesystem`: `/undo`, `/diff`, git
  status; `policy`: the shell's rules; `workflows`: `main.py`), so they stay. Removed what nothing calls (vulture at
  60% + grep over app, bench, tests, scripts): `score.headings` (+ `_HEADING`), `mcp.ToolInfo.arg_summary`,
  `WorkflowRun.pause`. Kept: the framework hooks vulture cannot see (middleware methods, key bindings, HTML parser
  callbacks), the test tools (`ReplayModel`, `FaultModel`), and four functions only tests call
  (`conversation_signals`, `queue_rules`, `signal_review.bugs`, `mcp.manager`): removing those is a decision, not a
  clean-up.
- **D2** Split `app/main.py` (5,373 lines) into `app/commands/` by command group: no behaviour change, the full suite
  as the guard, one group per commit. Stops at the first regression. **Steps (next session):** (1) the Typer
  commands `cmd_*` (init, test, solve, kaggle, score, setup, ...; 55 registrations) into `app/commands/<group>.py`,
  registered from `main.py`; (2) the git helpers (`_build_git_summary`, `_cmd_commit`, `_build_diff_reply`,
  `_parse_review_target`, ~1900-2330) into `commands/git_cmds.py`; (3) status, model and memory-fit replies;
  (4) the `/create` guided builder (~4971-5235); (5) last, `_chat` (3080 to ~4970, ~1,900 lines): its slash commands
  into a dispatch table in `commands/slash.py`. **Risk:** 189 places in 43 test files patch or call `main`'s
  internals (`monkeypatch.setattr(main, ...)`); a moved function is patched where it now lives, and `main` re-exports
  it only for callers, never as a second copy.
- **D2 done 2026-12-09, steps 1-4** (main.py 5,373 -> 3,013 lines; `app/commands/`: project, runs, learn, admin,
  git_cmds, status_model, approvals). How: a moved name main still owns is used as `M.name`, so a patch on `app.main`
  still reaches it; main re-exports what moved; a test that patched a moved function's helper on main now patches it
  where it lives (24 patches). Step 4 was not the `/create` builder (there is none): it moved the shell and approval
  helpers; `_cmd_run` / `_cmd_fix` stay, they rebind main's `_LAST_SHELL_COMMAND`.
  **Step 5 parked:** `_chat` is 1,888 lines; its 37 slash blocks (517 lines) read 84 of its locals, rebind ~15 pieces of
  session state (the three models, num_ctx, the mode, messages, ...) and call 36 closures inside `_chat`. A dispatch
  table means one state object and every handler rewritten: a rewrite of the daily chat loop, not a move. Comes back
  when a change to `_chat` is blocked or broken by its size.

### Qwen Code's partly built items (D-105, 2026-12-09): Q6 built, Q7 closed, Q9 kept, Q10 and Q18 parked
Checked against the code. Most of what is left is already covered by something we have that runs on every call,
so only one small piece is worth building.
- **Q6, build the one missing sentence (~20 tokens):** "verified vs assumed" goes into `HONEST` (chat and solve
  prompts), next to the Verified / Not verified lines it matches. The other two are covered in code, which beats
  prompt text for a 9B: "check your last paragraph" by the chat's promise notes (`PROMISE_NOTE`,
  `CHANGE_PROMISE_NOTE`) and solve's no-work finish check; "diagnose before switching" by the ladder's same-error
  note (P6). One test; the prompt budget test.
- **Q7, close as replaced:** a model-side audit asks the model to name its proof (one more call per finish, and a 9B's
  word is what E-201 showed cannot be trusted). D-104 B2's lines come from the records instead. Record it as a decision.
- **Q9, keep as is:** a "tests pass / it runs / done" claim already counts only from a run after the last change
  (P2, E-110); refusals carry the next step into the next turn. The rest (tags on every record, the "blocked" rules)
  has no failure behind it. Back if a run record shows a false "blocked" or a claim that P2 misses.
- **Q10, park with a trigger:** the fix, debug and build flows already write tests apart from the code (the build
  flow's checks quote the task and are written before any code). Left: the tool loop, where the model writes both;
  that is E-201 (12/14 own test sets wrong). A fail-first check (a new test must fail on the original code) would not
  have caught E-201: those tests asserted a guessed interface (list vs string, error text) and failed on the stub as
  well. What does catch it is a test that must quote the task, which the build flow already does. Back when E2's run
  records show the tool loop writing tests that pass on the unchanged code.
- **Q18, park until the GPU is free:** the scoring is built; what is left is the 3-trial run itself (GPU hours).

### Phase E · Yours (any time, in any order)
- **E1** Ship to codemitra-stable after each phase (CodeMitra closed); push on your word.
- **E2** Daily use, with `solve` on real failing tests; I read `~/.codemitra/data/runs` and fix root causes only.
  E-201 (the model's own tests and false "done") closes or reopens from these records.
- **E3** The D-098 review of the 40 signals. **E4** Go or no-go: Kaggle model cache, Playwright in the tool (`ui`
  extra). **E5** U-003 to U-006.

### D-109 (2026-12-16): finish every pending and partly built reference item
User: "lets complete what are pending and what are partially built". 9 of 54 reference items were not built (parked
by D-104 on triggers); this unparks them. Code items first (no GPU), then the two runs (GPU hours, asked before
starting). Each code item gets tests that fail without it; full suite before each commit; logs as usual.

| # | Item | Ref | What "built" means | Where | State |
|---|---|---|---|---|---|
| C1 | Path-scoped rules | Qwen Q15 | `.codemitra/rules/*.md` with a `paths:` line of globs; when a tool reads or edits a matching file, the rule's text is given to the model once per turn (chat and solve); `/rules` lists them | new `app/core/rules.py`, chat, engine_lc | built (2026-12-16) |
| C2 | Debug journal | Qwen Q16 | after the first failed repair, each attempt's hypothesis / change / result goes to `.codemitra/debug.md`; every next round reads it; after 3 failed attempts the next round must step back (name what was assumed, look elsewhere) | fix_flow, chat test-after-change | built (2026-12-16) |
| C3 | Review angles | Qwen Q17 | `/review` walks three angles (line by line, removed behaviour, Python pitfalls), one call each; every finding has a failure scenario; the answer says which angles it walked | git_cmds `_cmd_review`, reviewer | built (2026-12-16) |
| C4 | Tests must fail first in the tool loop | Qwen Q10 | a test the chat or solve adds next to a source change is run on the original code in a copy; a test that passes there does not test the change, and the model is told once | finish_gate / chat | built (2026-12-16) |
| C5 | Evidence provenance, honest "blocked" | Qwen Q9 | every record row says who it came from (user, tool, model); "I am blocked / cannot" is accepted only for a user decision, an outside cause, or the same cause 3 turns running, otherwise the reason goes back and the turn goes on | store / loop recorders, chat | built (2026-12-16) |
| C6 | Milestone score, complete | Mingbird LRAB | specbench milestones = the mean of tasks passed, criteria passed (partial credit) and the process share (started, ran, checked), as LRAB scores the process | bench/specbench.py | built (2026-12-16) |
| G1 | 3 trials per item | Qwen Q18, Mingbird 7 | specbench, 3 repeats, qwen3.5:latest, pass@k / pass^k, in EVALS; two arms: solve's request re-read (Mingbird check 7) off and on; its default is then set from the numbers | bench/specbench.py | done 2026-12-17 (EVALS): A 0.493, B 0.507, within noise; the default is the user's call |
| G2 | Harness² tuning loop | Harness² | a lite Harness²-style loop (user's choice 2026-12-16, over the full Harness² run_domain in WSL: 7-14 builds and an LLM judge per task): the local model reads CodeMitra's own records of the failed learn builds and proposes one change (rule / tool text / limit, `improve.parse_change`); kept only if it fixes a failed learn item and held-out loses nothing; 2 rounds | `bench/h2lite.py`, laptop GPU or a Kaggle remote | started 2026-12-17 on the laptop (Kaggle queue too long); stopped at 2/23 base builds by Claude Code's low-memory guard; pause/resume built (a24f8b5); **parked 2026-12-17** (user's call: not needed for daily use; resume on Kaggle when self-learning is the goal; EVALS) |

### Parked, with what brings each back
| Item | Why parked | Comes back when |
|---|---|---|
| The 16-task loop-vs-flow run | D-103: defaults set from published evidence | the fix flow gets stuck in live use, or a new / 4B model |
| ONE_AGENT (one agent, two modes, no phases, todo tool) | a large refactor; its own step 1 (a GPU measurement) never ran; no live failure traced to the phase layer | run records show chat failures caused by the phases or paths |
| Phase 3 three-agent comparison, G4, H1-H4 | hours of GPU, not needed for the goal | before any public "beats Aider" claim |
| MCP tools by trigger (4.1 second half), 4.2, Playwright MCP (4.3), serena | 0 model MCP calls in 432 sessions (D-101) | a live task needs a server's tool |
| Self-improvement (Stage 5), experience recall (I-13), vault + handoff, I-31, I-33 | D-098: learning only user-started, from reviewed signals | E3 shows signals worth learning from |
| ~~Q15 path rules, Q16 debug journal, Q17 review angles, WSL tuning, Harness² lite run~~ | unparked by D-109 (above) | |
| Diff review, request re-read, checklist | D-103 | D-103's triggers |
| The build flow as a default | fits one-file tasks only | one-file tasks turn out common in your use |
| E-048 empty block, the status line in the prompt frame, UI polish passes, `/theme`, full-screen app | cosmetic | asked 2026-12-23: built in D-113, except the full-screen app |
| More skills (pdf, docx, game, streamlit) and auto-picking skills (F-2) | no demand yet | a live task needs one |
| Dashboard F-13, Vercel / MongoDB, friends' logs, SPEC_DRIVEN S3-S6, BUILD_ORDER B2-B7, levels 02 / 03b, planner experiment, llama.cpp, best-of-N, training | parked earlier (D-085, "Parked" below) | unchanged |
| E-072 flaky Kaggle test | watching | it fails again |
| The finish gate for `/do` and non-chat roles (path `loop`) | D-106: 0 turns on that path in 432 session files | a record shows `/do` or another role in use |

**Done means:** A-D built, the suite green, shipped to stable. After that the work is use and root fixes only, and a
parked item comes back only on its signal.

## Current order (D-093, 2026-12-01): prove it, then build on it

History since D-104: the final plan above replaces this order. Phase 3 is parked there (with what brings it back), phase 4 became its Phase D, and the paused items are each parked there with their own trigger.

| Phase | What | State |
|---|---|---|
| 1 Safe to use | auto mode asks before risky commands (E-190), no tokens in the model's processes (E-191), process trees killed + every subprocess timed (E-192), timed-out model calls cancelled (E-193), secrets redacted for every remote call (E-194) | built 2026-12-01 |
| 2 Honest done + memory | solve's false-done holes (E-195); memory from records, your edits kept, one memory (E-196); live "lets continue" check; then release to `stable` on your go | built 2026-12-01; live check passed (EVALS, 3/3); release = final plan E1 |
| 3 The deciding comparison | CodeMitra vs stock Aider vs OpenCode, same qwen3.5 9B, Polyglot Python 34 + spec set; pass rate, **false-done rate (headline)**, time, tokens, GPU Wh; one round, then 3 repeats for the top two; GPU-hour quote first; then D-003 | parked (D-104): back before any public "beats Aider" claim |
| 4 Clean up and tell the truth | delete dead code (old filesystem tools, share.py's scrubber; agents/response.py already gone, D-096), plain loop for the chat, `_chat` out of main.py, behaviour tests for prompt-sentence tests, README + CASE_STUDY from results/ | the docs part is final plan A; the code part is final plan D (D-104) |

### Harness fixes before the 34-vs-34 comparison (D-094, 2026-12-03, inside phase 3)

The first Polyglot run showed why CodeMitra is slow and claims false done: thinking loops (E-200), wrong own tests
(E-201), no stop when stuck (E-202). Evidence and other harnesses: [HARNESS_RESEARCH.md](archive/HARNESS_RESEARCH.md). Built in
this order; each step is measured on the quick set (G1) before the next. **Success:** about 10 min per exercise or
less, false done 2/9 or less, pass rate not lower, no exercise at the 1 h cap without a stuck report.

| Step | ID | Feature | State |
|---|---|---|---|
| 0 Settings | A1 | Coding sampling profile: temperature 0.6, top_p 0.95, top_k 20, min_p 0, presence_penalty 0 | built 2026-12-03 |
| | A2 | Profile per call type (code calls A1, chat replies keep theirs) | built 2026-12-03 |
| | A3 | Sampling A/B on the quick set (A1 vs Ollama's stored temp 1 + presence 1.5) | built 2026-12-03 |
| 1 Thinking | B1 | Streaming repetition detector on thinking and content (Gemini CLI: 50-char window, 10 hits, gap <= 250) | built 2026-12-03 |
| | B2 | Thinking budget (~3-4K tokens) instead of the 8192 cap | built 2026-12-03 |
| | B3 | "Answer now" recovery: re-ask with the thinking so far + Qwen's stop sentence + `</think>` | built 2026-12-03 |
| | B4 | Thinking per step: on for the spec and after a failure, off for writing and fixing | built 2026-12-03 |
| 2 Stuck | C1 | Repeated tool-call detector (same call or a cycle of 1-5): remind at 3, stop at 5 | built 2026-12-03 |
| | C2 | No-progress counter: N calls with no new passing test -> warning | built 2026-12-03 |
| | C3 | Two strikes: first a "step back" message, then stop | built 2026-12-03 |
| | C4 | "Stuck at X" report: what it tried, what fails, why it stopped | built 2026-12-03 |
| | C5 | Call budget per solve (~20 model calls) | built 2026-12-03 |
| 3 Solve flow | D1 | `solve` as a LangGraph StateGraph: interface -> code -> check -> test -> repair (<= 3) -> done | built 2026-12-03 |
| | D2 | Interface reader: names, arguments, classes from the starter file with `ast` | built 2026-12-03 |
| | D3 | Whole-file writing | built 2026-12-03 |
| | D4 | Interface check after writing, by code | built 2026-12-03 |
| | D5 | Tests run by the harness after every write | built 2026-12-03 |
| | D6 | Short context per step (spec, code, last error), not the whole history | built 2026-12-03 |
| Tests | E1 | Anchors: examples quoted in the instructions are the trusted tests | built 2026-12-03 |
| | E2 | Own tests from the spec only, before code, with the interface's names | built 2026-12-03 |
| | E3 | Frozen tests once a failure was seen | built 2026-12-03 |
| | E4 | Own tests are advice; only anchors and real tests count for done | built 2026-12-03 |
| | E5 | Ambiguity written down as an assumption, not tested as fact | built 2026-12-03 |
| Done | F1 | Done only after the harness ran the checks fresh | built 2026-12-03 |
| | F2 | Report: verified / assumed / not tested | built 2026-12-03 |
| | F3 | Reopen and check the written file before done | built 2026-12-03 |
| Measure | G1 | Quick set: forth, go-counting, connect, grade-school x 2 runs | exists |
| | G2 | New numbers per run: loops caught, calls, thinking tokens, stuck reports, false done | built 2026-12-03 |
| | G3 | Own tests checked against the reference solution, automatically | built 2026-12-03 |
| | G4 | Full 34 on Kaggle vs Aider (step 4) | after the quick checks |
| Later | H1-H4 | Hand-off when stuck, Harness²-lite overnight, honest lessons, context reset at 80% | only if G4 shows gaps |

The chat keeps its free loop and gets steps 0-2; step 3 changes `solve` only, behind `codemitra solve --flow` and `bench.polyglot run --engine flow` until the quick check shows it is better (then it becomes the default).

**Notes from building (2026-12-03):** Gemini CLI's loop rule caught none of the 13 real runaways (the 9B repeats 500-2000-char paragraphs, not short phrases); `guards.RepetitionDetector` adds a long-passage rule: all 13 caught, median at char 12,272 (~3K tokens), 1 flag in 480 normal calls (itself a near-runaway). B3 re-asks with thinking off rather than Qwen's prefill recipe (Ollama's chat API has no thinking prefill). A step limit or stuck stop now ends as status `stuck` with a report; a flow run with nothing that could check it ends as `unverified`, never `passed`.

### One useful goal, proven fixes only (D-095, 2026-12-04)

**Goal:** CodeMitra completes real tasks in your own projects, each decided by a real test, with no false "done".
First set: the `bench.personal` tasks: 3 from Trip (`results/personal/tasks-trip-seed1-e184/`, E-204: not 10), more from the neon and brick snapshots. A new idea waits on the
"not now" list unless this score shows a gap it would close.

| Item | Source | State |
|---|---|---|
| A no-op edit is an error | Qwen Code | built 2026-12-04 |
| An edit that breaks a Python file is refused, file kept | SWE-agent (+3.0 in its ablation) | built 2026-12-04 |
| A missed edit shows the closest real lines | nanocoder | built 2026-12-04 |
| Thinking cap 2048 (was 4000), the thinking carried into the re-ask | little-coder | built 2026-12-04 |
| The model sees its model calls left | Qoder harness (Qwen Code 1.0) | built 2026-12-04 |
| Output cap fitted to the room left in the context | Qwen Code | built 2026-12-04 |
| `bench.polyglot run --tests visible` (real tests, read-only) | little-coder's protocol | built 2026-12-04 |
| E-203 double indentation | found while testing | fixed 2026-12-04 |
| The fix flow: failing test -> traceback -> fixed function(s) -> tests, up to 4 fixes (D-096) | Agentless, Mingbird | built 2026-12-04 |
| The failure capsule: test id, line, E lines, frames (D-096) | nanocoder | built 2026-12-04 |
| `bench.personal run --tests visible --engine flow` (D-096) | | built 2026-12-04 |
| Dead code out: `agents/response.py`, 15 functions, `build/`, a stale worktree (D-096) | vulture + grep | done 2026-12-04 |
| The chat: stream guard + output cap fitted to the context (D-097) | D-094, Qwen Code | built 2026-12-04 |
| Edits that break JSON / TOML / YAML refused; write_file over a file too (D-097) | SWE-agent | built 2026-12-04 |
| Loop extras behind `CODEMITRA_LOOP_EXTRAS=1`: last 5 outputs, repeat-read note, diff review, capsule (D-097) | SWE-agent, nanocoder | built 2026-12-04 |
| Run the personal tasks: loop, loop + extras, fix flow; failing test visible | | deferred by D-103 (defaults from published evidence); parked in D-104 with its trigger |

**Gap found (closed):** the chat did not use the stream guard (D-094 steps 0-2 reached `solve` only); built in D-097 (`app/core/chat_lc.py`).
**Not now:** self-improvement (Harness²-style), 4B, llama.cpp backend, the 34-vs-34 comparison, phase 4 clean-up.

### Finish the partly built reference items (D-102, 2026-12-08)

**Recount 2026-12-09** (after D-102, D-103, D-104 A-C; the same 54 items as the 2026-12-08 audit, which miscounted
Mingbird as 17 rows instead of 18). deepseek-harness 10 built (was 6). Harness² 7 built, the WSL tuning loop parked (was
6 + 1 partly + 1 missing). Mingbird 16 built, check 7's request re-read on in the chat but off in solve (D-103), the
benchmark's milestone scoring partly built (was 7 + 9 partly + 2 missing). Qwen Code 10 built (Q1-Q5, Q8, Q11-Q14; Q6 since D-105), 5
partly (Q6 one sentence of four, built by D-105; Q7 replaced, closed by D-105 by the record-based Verified lines; Q9; Q10 fix and debug flows only; Q18
no 3-trial run), Q15-Q17 parked (was 2 + 9 + 1 off + 6 missing). The chat runs the finish gate only after its change
phase (correct: only that phase writes) and the last-5 outputs, repeat-read note and capsule are in `solve` only (no
failure in the user's records): both stay as they are, D-106.

An audit of the code against the four references (deepseek-harness, Harness², Mingbird, Qwen Code) found 22 items built
in part (user: "lets complete all the partly built ones"). Each gets a unit test that fails without it.

| # | Item | Ref | Where | State |
|---|---|---|---|---|
| P1 | `solve` finish gate gets the chat's three checks: files the answer names exist, the .json it wrote parses, the task re-read once (long tasks) | Mingbird 3, 5, 7 | engine_lc `before_done`, finish_gate | built 2026-12-08 |
| P2 | A chat claim "tests pass / it runs" counts only from a run after the last file change | Qwen Q9 | grounding | built 2026-12-08 |
| P3 | `solve`: a cut-off tool call (parse error, output cap) gets a note with its cause instead of a blind retry | Qwen Q4 | engine_lc `MitraModel` | built 2026-12-08 |
| P4 | Chat: calls left shown when 5 or fewer remain (not every call: D-097's reason holds) | Qwen Q5 | chat_lc | built 2026-12-08 |
| P5 | edit_file failing 3 times in a row is turned off for the round: write the whole file instead | Mingbird ladder | limits | built 2026-12-08 |
| P6 | The same (tool, error) 3 times in a round, arguments changing: "stop retrying this approach" | Qwen Q3 | limits | built 2026-12-08 |
| P7 | The same web query (same words, any order) 3 times with no file written: web search turned off | Mingbird ladder | limits | built 2026-12-08 |
| P8 | An unclosed `<think>` counts as empty; the second empty reply starts a fresh round, the third stops | Mingbird ladder | engine_lc | built 2026-12-08 |
| P9 | A turned-off tool's message carries a progress snapshot (files changed, last test result) | Mingbird | limits | built 2026-12-08 |
| P10 | Text tool calls written as `name(k="v")` run, with three gates (whole text, simple values, known tool) | Mingbird | parse | built 2026-12-08 |
| P11 | XML tool calls inside code fences are examples, not calls; HTML entities in a value decoded | Qwen Q13 | parse | built 2026-12-08 |
| P12 | A missed edit whose text differs only in spaces inside lines says so, with the lines | Qwen Q2 | tools | built 2026-12-08 |
| P13 | run_command: full output to a file, the model sees head 1/5 + tail 4/5 (tests: was 1/3 + 2/3) | dsh spill, Qwen Q12 | score, shell, tools | built 2026-12-08 |
| P14 | A test that the prompt prefix (system message, tools) stays the same on every call | dsh KV cache | tests | built 2026-12-08 |
| P15 | A fault-injection model (error, timeout, empty, cut-off call) and a test of solve against each | dsh | replay, tests | built 2026-12-08 |
| P16 | specbench: milestone score (tasks passed), weighted 4/7 milestones + 3/7 final, pass@k and pass^k | Mingbird LRAB, Qwen Q18 | specbench | built 2026-12-08 |
| P17 | PLAN.md M1 boxes: AGENTS.md budget and MODEL_VIEW verified and ticked; the system prompts checked for facts that belong in skills (INV/DOM) | dsh, Harness² | docs, prompts | AGENTS.md and MODEL_VIEW ticked; the chat prompt's two knowledge blocks wait for a live check |

**Found while building:** P1's re-read fired on every plan task (each has 3+ lines: one extra model call per task),
so in `solve` it is for direct requests only; a plan task's "Done when" is its own check. The full suite then showed
it fires on every long benchmark exercise too (+1 call each): by the rule below it sits behind
`CODEMITRA_LOOP_EXTRAS`; since D-103 it is off by decision (published evidence), not waiting for a run. The other D-102 changes to `solve` fire only when a
run is already failing (a cut-off call, empty replies, a missing file), so they stay on. 1,814 tests passed before
the batch; 28 new tests in `tests/test_d102.py`, 3 older tests updated for the new behaviour (P5, P13).

**Stays as is, with reasons:** Q10 a separate test writer: built in the debug and fix flows (the model writes only the
reproduction test, never the fix); in plan steps it would be a new design. Q11 last-5 outputs, the diff review and the
checklist: built; since D-103 the last 5 outputs are always on and the diff review and checklist off, set from published evidence (section below).
The missing items (plan-named files, shell backups, Q6, Q7, Q14-Q17, WSL tuning) are not in this batch.

**Was paused until 3 is decided** (ONE_AGENT, new MCP servers and the git/github MCP tests, the memory-MCP A/B,
Kaggle and dashboard work, self-improvement): phase 3 itself went to "not now" (D-095), so nothing released them.
Since D-104 each is parked in the final plan with the signal that brings it back. **Rule:** a change to the solve
engine re-runs the benchmark before it becomes the default, unless published evidence settles it (D-103).

### Defaults from published evidence instead of the loop-vs-flow run (D-103, 2026-12-08)

The user asked what evidence others already have for what the loop-vs-flow run (16 tasks, ~3 h GPU) would measure,
and chose to set the defaults from it ("record all the reasons so we can come back"). Most of the run's questions
were already answered elsewhere; one is not (below). Sources marked *notes* were gathered on 2026-12-04 in
[SMALL_MODEL_AGENT_BRAINSTORM.md](archive/SMALL_MODEL_AGENT_BRAINSTORM.md); *searched* ones were looked up on 2026-12-08.

| Question the run would answer | What others found | Decision |
|---|---|---|
| Fix flow or free tool loop when a test fails | Same Qwen3-32B on SWE-bench: Agentless (fixed pipeline) 48%, OpenHands 34%, SWE-agent 28% (SWE-Effi, arXiv 2509.09853; *notes*). Mingbird: small models cannot debug themselves. little-coder: a fresh try with the real test output +8 points, the only part it measured against a baseline (*notes*) | **Fix flow by default** for a fix task with a failing test; `--loop` skips it, `--flow` as before. The loop stays for everything else |
| Keep only the last 5 tool outputs | SWE-agent ablation (GPT-4 Turbo, SWE-bench Lite): last 5 +3.0 over the full history (*notes*). JetBrains, "The Complexity Trap" (arXiv 2508.21433, NeurIPS 2025 DL4C, *searched*): hiding old tool outputs halves cost and matches or slightly beats LLM summarization, 5 model setups on SWE-bench Verified (Qwen3-Coder 480B 53.8% raw -> 54.8% masked); tool outputs are ~84% of a turn. Qwen Code, Gemini CLI and little-coder all clear old output | **Always on** |
| A note instead of a repeat read of an unchanged file | No ablation found; it is a milder form of the masking above (nanocoder ships it) | **Always on**, low risk |
| A failing test run starts with the failure capsule | little-coder's +8 for a retry with the real test output, short and fresh (*notes*); the fix flow already uses the capsule | **Always on** |
| The model reviews its diff before "done" (SWE-agent review on submit) | No ablation found (*searched*; the SWE-agent paper reports none for it). Self-checking is weak at this size: self-repair is limited by the model's own feedback (arXiv 2306.09896), model-written test oracles are mostly wrong (2510.26423), our own Polyglot run had 7 of 9 false "done" (*notes*) | **Off** (`CODEMITRA_LOOP_EXTRAS=1`). The finish gate's real test run is the check |
| The long request shown again before "done" (D-102 P1) | No ablation found; same reasoning as the diff review, and +1 model call on every long task | **Off**, same switch |
| The tricky-inputs checklist | Mixed: planning helps weaker models mainly by keeping a run going long enough to make an edit (arXiv 2609.20804, abstract only, *searched*); agents often do not follow the plan in their prompt (2604.12147, 16,991 SWE-agent trajectories, *searched*) | **Off** (`CODEMITRA_CHECKLIST=1`) |

**What the evidence cannot settle:** whether *our* fix flow beats *our* loop with qwen3.5 9B on the user's projects.
Agentless's lead was at 32B, not 9B, and the harness can swing a small model hugely (the same Qwen3-8B: 7.6% vs 0.7%
on SWE-bench Verified in two harnesses, *notes*). That is the only reason left for the 16-task run.

**Come back to this when:** (1) daily use shows the fix flow stuck or wrong on real failing-test tasks (the run
records have `flow="fix"`; a stuck report names the step); (2) false "done" shows up in the loop on tasks the
finish gate cannot test (then the diff review is the first thing to measure); (3) a new small model or the 4B
returns (re-check the masking and the flow at that size). Then run the 16 tasks (`bench.personal run --engine
loop|flow --tests visible`, tasks in EVALS I-39) and replace this table's rows with our numbers.

**Built:** `solve_flow.fix_fits` + `cli.cmd_solve` (`--loop`); the last 5 outputs, repeat-read note and capsule no
longer read the switch (`engine_lc`); 9 tests in `tests/test_d103.py`; two older tests updated (D-097's default
test, a context-editing test whose 12K context no longer fits 5 kept outputs: now 16K).

## Stage 1 · Logs and traces that answer every question
"Complete" means: for **any** task, the logs answer each question below, and each answer is covered by a test.

| # | Question the logs must answer |
|---|---|
| 1 | What was asked; which spec, feature and task it belongs to; what kind of task it was |
| 2 | Every model call: prompt, reply, tokens in / out, time to first token, total time, model, backend (laptop / Kaggle) |
| 3 | Every tool call (our tools **and** MCP tools): arguments, output, ok / failed, time |
| 4 | Files changed: snapshot before, diff after; and what the user changed afterwards |
| 5 | Checks run and their results; was the final claim ("done", "tests pass") true |
| 6 | Skills, MCP tools and lessons used in the turn |
| 7 | Time split: model / tools / waiting for the user; machine |
| 8 | What went wrong (mistake tag), and can the task be replayed exactly |

| Step | What |
|---|---|
| 1.1 | Audit: `codemitra trace check` (every recorded turn, % per question) and `codemitra trace last`. Baseline 2026-11-18: 0 of 226 turns answer all 8 (EVALS) |
| 1.2 | IDs on every turn: session, turn, step; spec / feature / task (empty until Stage 2); schema version |
| 1.3 | Tool rows: seconds; the full output in the trace when the row is cut; MCP calls in the same record |
| 1.4 | File changes: a `change` row per write (diff, before / after hashes); file hashes at turn start |
| 1.5 | Claims: what the reply claims, the evidence rows, a true / false / unchecked verdict |
| 1.6 | Used: skills, MCP tools and lessons on `turn_end` |
| 1.7 | Time and machine: model / tools / wait seconds on `turn_end`; OS, GPU, RAM, Ollama version on the session |
| 1.8 | Mistake tags: a fixed list (~10), set by rules; model labels marked as such |
| 1.10 | Replay: one turn rebuilt from its records and rerun on the same start files |

**Status 2026-11-18: done.** Live check 10 of 10 turns answer all 8 (EVALS). Known limits: replay re-sends the first
call and checks the start files by hash (no file contents); rule tags miss intent (misread request, wrong file);
the step runner's records (`/plan`, nights) get these facts in Stage 2.

**Delivers:** task records tied to spec / feature / task IDs; `codemitra trace` to look them up.
**Done when:** a test per question passes, and `trace check` scores 100% on ~10 new live turns (qwen3.5:9b, a demo
project: a question, an edit, a new file, a failing test, a false "done", Kaggle if up).

## Stage 2 · Spec-driven core, made reliable
**Status 2026-11-19:** 2.1 done (a request the rules sort "big" goes to the planner; Go runs the step runner). Live check (EVALS): the 9B never chose to plan itself (E-150, rules decide), Done-when checks can test nothing (E-151: the fail-first check moves into 2.2 with the spec format), a missing package loops (E-152: 2.4 and a plan check for uninstalled imports before Go). Decisions: specs live in the project's `specs/`; you approve every spec before code. **2.2 + fail-first done 2026-11-20** (F-143, F-144): specs with criteria and their own new tests, `/spec`, missing libraries offered for install; live: the docs feature built with the README link really there. 2.3 checked against this table on 2026-11-20 and its four gaps fixed (E-153 / F-145): fail-first also unattended, any command as a check, "you check" asked and recorded, every criterion re-checked after the build. **2.4 done 2026-11-20** (F-146..F-148): one finish gate in the chat's change phase and the step runner (Mingbird's, Apache-2.0); a missing library stops a task at once and is offered for install; runs never install, the chat always asks; a spec missing its libraries is not built. Live: the 9B worked around the missing library instead of stopping (E-155) and a benchmark run installed into the system Python (E-154): both fixed. Next: 2.5 loop guard.
**2.5 done 2026-11-20** (F-149b..F-152): Mingbird's anti-loop ladder in the chat and the step runner; live: the PDF feature 2/2 with both criteria true (T2 19 steps, was 32), after fixing what the check found (package_info and module names E-158, missing test file hint E-159, hints lost at fresh rounds E-160). Next: 2.6 evidence report, 2.7 `codemitra status`.
**Stage 2 DONE 2026-11-21.** 2.7 (F-155, F-157): `codemitra status [--check]` and the plan put back word for word after compaction. Done line met on run 4 of the live check (EVALS): a 3-task feature spec built unattended (`solve --plan`) on the 9B, AC-1..3 true, nothing outside the tasks changed. Runs 1-3 each found a CodeMitra gap, fixed with its test: unattended specs could not write tests (E-162), own-package imports (E-163), a change outside the task with green checks (E-164: new finish-gate check `outside_task`), a hidden CLI usage error (E-165). Next: Stage 3.
**2.6 done 2026-11-20** (F-153, F-154): an evidence report from CodeMitra's records after every change (changed path:lines, what ran, what is not checked); live: 4 of 4 reports right against the files, more exact than the model's own line numbers. Next: 2.7.

| Step | What | From |
|---|---|---|
| 2.1 | I-37 S0: a bigger request in the normal chat goes through the planner (runnable plan, Go / Change / Save) and the step runner (fresh context per task, checks, one re-plan), not one long free-form turn | SPEC_DRIVEN |
| 2.2 | Specs: `specs/` with features, acceptance criteria and their checks, stable IDs, written before code; fail-first (a check that passes before its task tests nothing) | SPEC_DRIVEN S1-S2 |
| 2.3 | Every criterion re-checked after the build; "you check" criteria asked and recorded, never counted as verified | SPEC_DRIVEN S2 |
| 2.4 | **One finish gate**: no work done / tests fail (run by CodeMitra) / named files missing / plan files missing / broken JSON / once: re-show the task; a missing library is the environment, not a failure. Each refusal gives the next action; questions are exempt | Mingbird finish gate |
| 2.5 | **Anti-loop ladder**: 3 failures of a tool -> change strategy; 5 calls in a row -> nudge; 8 with 4 identical -> disable; repeated reads blocked; 4 edits of one file without progress -> "find the root cause" | Mingbird; our RepeatGuard |
| 2.6 | **Evidence report** at the end of every change: what changed (path:line), what ran and its result, what is not checked; built from the Stage 1 records | CTXGAP, false-success studies |
| 2.7 | `codemitra status [--check]` (features, criteria, tasks, drift, unplanned, cost); the plan re-shown word for word after compaction | SPEC_DRIVEN S4; Mingbird |

**Done when:** a multi-step feature on a demo project is built from a spec and passes its checks, unattended.

## Stage 3 · Specs as the benchmark
Specs on the demo projects (neon_chomp, Trip_splitter, brick-breaker) plus the 13 skill tasks, each with acceptance
checks. Scored from the Stage 1 logs on the process (milestones: started, ran, checked) and the result (hidden checks),
held-out split, 3 repeats, qwen3.5:9b. One number per run; the first run on the D-091 baseline sets the number. Then: fix the top failure in code,
with its test, and rerun (the E-142..E-147 method).

**Done when:** the score is stable over 3 repeats, at or above an agreed bar (proposed 0.7), and false "done" is near 0.

## Stage 4 · Skills and existing MCP servers, by trigger
| Step | What |
|---|---|
| 4.1 | Remove `mcp_find` / `mcp_call` (121 tokens every call, never used): **done 2026-12-06 (D-101)**. A server's 2-4 relevant tools appear as normal tools only when a trigger or the spec calls for them; every MCP call is logged like our own tools (Stage 1): not built (waits for the D-095 run) |
| 4.2 | Measure the servers already set up, one at a time: GitHub, Context7, Semgrep (check it runs on Windows), git (keep only if better than `run_command git`) |
| 4.3 | Playwright (Microsoft's official server) for web apps: 3-4 tools, trimmed snapshots |
| 4.4 | Skills, one at a time, only where the benchmark shows a knowledge gap (writing-tests: 4/6 -> 6/6; next the xlsx ladder) |

**Done when:** each kept skill or server raises the score; the rest are off.

## Stage 5 · Learns by itself and proves it
See "How self-improvement fits" below. Steps: mistake tags and the replay set from real failures (I-32, I-35);
CodeMitra's learning round (D-082) proposing changes that the benchmark judges; best-of-N on Kaggle with tests as the
judge; the dashboard; later a rejection-sampling LoRA on the 4B.

**Done when:** the held-out score rises from CodeMitra's own learning, beyond the noise, and drops when the learning is
removed.

## Tools and MCP servers: what is built in, what comes from servers
**The rule:** a tool is built in only if (1) the finish gate or the logs must see it exactly, or (2) the small model
needs a shorter, simpler version than any server gives, or (3) no maintained official server does it. Everything else
comes from an existing MCP server, shown by trigger, logged, and kept only if it raises the score.

**Built in (keep):**
| Group | Tools |
|---|---|
| Read the project | `list_files`, `read_file` (outline for big files), `search`, `package_info` |
| Change the project | `write_file`, `edit_file`, `append_file`, `make_dir` |
| Check the work | `check_code`, `run_tests`, `run_command`; `finish` (solve) |
| Look things up | `web_search`, `fetch_url` (official web-search servers need an API key) |
| Plans and skills | `run_plan`, `use_skill`, the 4 phase tools |
| Removed | `mcp_find`, `mcp_call` (4.1, D-101) |

**MCP servers already set up (`app/mcp.py`)**; since D-101 the model gets none of their tools: you call them with
`/mcp call`, CodeMitra's commands use them in code. Current state of everything: [FLOWS_AND_TOOLS.md](FLOWS_AND_TOOLS.md).
| Server | Now | Plan |
|---|---|---|
| GitHub (official) | on; reads free, writes ask | used by `/github` and `/push` (D-099); measure (4.2): issues, PRs, CI runs |
| Context7 (official) | on | measure (4.2): current library docs |
| Semgrep (official) | on | check on Windows, then measure (4.2) |
| git (official reference) | on, read-only | measure against `run_command git`; drop if no gain |
| filesystem, fetch (official reference) | off | stay off: they duplicate our tools (D-049) |
| Serena (community) | off | later, for bigger codebases |
| aws-docs | off | stays off |

**New:** Playwright only (4.3).

## What to expect when the plan is done
**You can expect:**
- It acts on a request, runs what it wrote, checks the result, and says plainly what it did not check. False "done"
  is blocked by the finish gate, not by hope.
- Small and medium projects (games, Streamlit apps, scripts, APIs, data files) on your 8 GB laptop, heavy work on
  Kaggle; a multi-step feature from a spec, task by task, while you do other things.
- Logs that answer what happened on any task, and why.
- Skills and MCP tools that each earned their place by a number.
- A score you can trust (process + result, held out, 3 repeats), and a learning curve that shows whether it improves.

**Do not expect:**
- Frontier-level work on big codebases, or system design it cannot test. A 9B is the limit; the harness makes it
  reliable, not genius.
- Speed like a cloud model on the laptop (8-30 tokens/s); Kaggle helps, within 30 h a week.
- Large self-improvement jumps. The evidence (2026-11-15 reports, Mingbird, our runs) says single-digit to low
  double-digit points from learning, more from the harness.

**What would change the plan:** if after Stage 3 the 9B stays under about 0.5, the model is the limit: test Gemma 4
12B and best-of-N before more scaffolding.

## How self-improvement fits, and how it differs from Mingbird
**Mingbird is improved by its author.** Each of its 18 mechanisms was designed by a person from failure transcripts,
then probed and measured. It is a fixed harness: it does not change itself between releases.

**CodeMitra is meant to run that loop itself.** The same cycle Mingbird's author ran by hand (a failure -> a cause -> a
mechanism or lesson -> a measured check) becomes CodeMitra's job, fed by your sessions and your friends':

```
real session -> task record (verified label, mistake tag) -> replay case
        -> CodeMitra proposes one change -> the benchmark + replay set judge it -> keep or retire
        -> stuck? a coach writes guidance only (D-082) -> CodeMitra proposes again
```

**What it can change by itself, ordered by what the evidence says works for small models:**
| Level | What changes | Evidence |
|---|---|---|
| 1. Selection | best-of-N: several tries, tests pick the winner | strongest for small models (2026-11-15 report: 7B beating 32B) |
| 2. Examples | its own verified successful runs, retrieved for similar tasks | short, verified, pruned memory helps an 8B (ReMe) |
| 3. Knowledge | lessons and skill text where it lacked know-how | worked for writing-tests; failed for habits (verify skill) |
| 4. Guards | thresholds and triggers of the finish gate and ladder, tuned on the replay set | Mingbird's mechanisms are where the score moves |
| 5. Weights | rejection-sampling LoRA on the 4B from verified passes | fits a Kaggle T4; single-digit gains reported |

**What it should not do by itself:** rewrite its own core code (proposals only, your OK); learn "habits" from prompts
(they do not stick on a 4-9B); grade itself with a model judge (near chance).

**Why it comes last:** learning needs verified outcomes. Today 413 of about 490 real turns end as "answered" with
nothing verified, and the score cannot yet see a few points of gain. Stages 1-4 make the outcomes verifiable and the
score trustworthy; only then can a learning gain be told apart from noise. Until then the honest line is the one in
§15: measured gain from learning, none yet.

**The difference, in one line:** Mingbird shows a hand-built harness can make a small model reliable; CodeMitra aims to
be that reliable and then to keep getting better on your own projects without you hand-building each fix.

## Parked (not dropped)
**MongoDB, for now (2026-11-18):** the MongoDB MCP server, the MongoDB upload API on Vercel for friends' logs, and the
dashboard update that reads from it. Friends' logs keep using the current way until this is picked up again.
Also parked: the rest of BUILD_V09 v0.9.1 logging beyond Stage 1 · SPEC_DRIVEN S3-S6 (after Stage 2) · MCP servers
beyond Playwright · I-31 exam and I-33 usage report (Stage 5) · model change (only if Stage 3 says so).
