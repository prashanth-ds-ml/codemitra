**2026-11-18: the plan is [ROADMAP.md](ROADMAP.md)**, order revised the same day: 1 logs and traces, 2 spec-driven
core (finish gate, ladder from [MINGBIRD_REFERENCE.md](MINGBIRD_REFERENCE.md)), 3 specs as the benchmark, 4 skills and
existing MCP servers by trigger, 5 self-improvement. MongoDB (server, upload API, dashboard) parked.

# Status

**2026-12-10: E-225 fixed (Kaggle).** A run pushed 5 Dec was still "queued" on Kaggle and never ran; every Kaggle start followed it for 2 hours. Now a run queued over 2 hours is replaced by a new one; `stop`/`status` say a queued run cannot be cancelled from here and name its page (F-220, 6 tests). Not checked live: a push while the old run sits in the queue (it costs GPU hours; the old run is best removed on its page first). Also checked: the calculator chat answer ("all 53 tests passing") was from the 5 Dec session summary; the 53 do pass now. Its record marks it `false_done` (a remembered claim is not told apart from a false one): E-226, open, fix not started.

**2026-12-09 (night): D-104 is built, except D2's step 5 (parked).** D2 steps 1-4: `app/commands/` (project, runs, learn, admin, git_cmds, status_model, approvals), `main.py` 5,373 -> 3,013 lines, no behaviour change. The build flow got its Verified lines (B2); E-223 fixed (F-219). Reference recount (audit, ROADMAP D-102 section): 43 of 54 built. D-105: Qwen Q6's last useful sentence built, Q7 closed as replaced, Q9 kept, Q10 and Q18 parked. No GPU used (your training run had it).
**Shipped and pushed 2026-12-09:** codemitra-stable and origin/main at fd0b402 (37 commits; secret scan clean). Restart `codemitra` to use it.
**Next:** (1) your live check of C (USER_TESTS, "D-104 C"); (2) daily use with `solve` (E2). The two chat gaps from the audit stay as they are (D-106: correct by design / no failure in your 432 session files).

**2026-12-08 (evening): D-104 phases A, B, C and D1 done; D2 next.** B1 named files must be real; B2 an honest end line (`verified` / `not_verified`) in `solve` and the fix flow; B3 wrong-type tool arguments fixed from the schema (`app/core/argfix.py`); B4 `/undo` takes back a shell command (`app/core/shell_backup.py`). C: "About you" and the mail rules leave the phased chat's prompt (~410 tokens a call) and come with a message that asks for them (`app/core/knowledge.py`). D1: the local-codex modules are still used, so only 3 functions nothing calls were removed. Two helper branches started from an old commit (E-224, L-079); their one broken test is fixed. Full suite on main after everything: 1,914 passed, lint clean. Not pushed, not shipped.
**Next session:** (1) D2, the `main.py` split, in the steps listed in ROADMAP (one group per commit, full suite each); (2) ship to codemitra-stable with CodeMitra closed, push on your word; (3) your live check of C (USER_TESTS, "D-104 C"). Open: E-223 (a number-like string in an XML tool call), the build flow's Verified lines.

**2026-12-08: one final plan (D-104), Phase A in progress.** Every plan, open error and gap was audited against the code; the result is the final plan at the top of [ROADMAP.md](ROADMAP.md): A docs, B false-done and safety holes, C prompt knowledge into skills, D clean-up, E yours; everything else parked with its trigger. Phase A: 8 overtaken plans moved to `docs/archive/` (links fixed), the 10 contradictions fixed, stale status lines fixed in 8 reference and plan docs, USER_TESTS pruned (82 open checks, 4 superseded). Phase A done.
**Next:** Phase B (B1-B4), then C and D.

**2026-12-08: solve defaults set from published evidence (D-103).** Instead of the 3 h loop-vs-flow run: the fix flow is the default for a fix task with a failing test (`--loop` skips it); the last 5 tool outputs, the repeat-read note and the failure capsule are always on; the diff review, the request re-read and the checklist stay off. Every reason, source and when to come back: ROADMAP D-103. The 16 tasks stay ready for when daily use shows the flow failing. 9 tests in `tests/test_d103.py`; full suite 1,851 passed, lint clean. Committed locally, not pushed, not shipped.
**Next:** (1) ship to codemitra-stable with CodeMitra closed (D-099..D-103); (2) push the local commits on your word; (3) use `solve` on real failing tests and watch the `flow="fix"` records.

**2026-12-08: the partly built reference items finished (D-102, ROADMAP P1-P17).** An audit of the code against
deepseek-harness, Harness², Mingbird and Qwen Code found 22 items built in part; P1-P16 are built with 29 tests
(`tests/test_d102.py`), P17 ticked two PLAN boxes and found the chat prompt's two knowledge blocks ("About you", mail
drafting) to move into skills with a live check. Full suite: 1,848 passed, then the 6 it caught fixed (P8 changed
what a scripted run ends with; P1's long-request re-read added a call to every benchmark exercise, so in `solve` it is
behind `CODEMITRA_LOOP_EXTRAS` until measured). Lint clean. Committed locally, not pushed, not shipped.
**Next (2026-12-09):** (1) ship to codemitra-stable with CodeMitra closed (now D-099..D-102); (2) push the local
commits on your word; (3) the loop-vs-flow run: deferred by D-103, parked by D-104. Still missing
from the references (not in this batch): plan-named files check, shell backups, Q6/Q7 prompt and audit text,
Q14-Q17, WSL tuning.

**2026-12-06 (later): the 9 gaps in FLOWS_AND_TOOLS §8, fixed at the root one by one** (user: "investigate all the
gaps at root level and fix all of them 1 by 1"). E-216 dead role MCP config removed · E-217 `/fix <cmd>` takes the
fix flow for failing pytest tests · E-218 `/try` finds how the real mitra-try apps start (it missed 4 of 6) ·
E-219 a running app's later errors come back on the next message · E-220 web pages checked in a headless browser
(found a real one: calculator.html loads backend.py as a script) · E-221 context estimates follow the measured
points and the start takes the largest context that fits free memory · E-222 Kaggle starts keep stage timings.
**Next session starts here (2026-12-07):** (1) free RAM, run the full suite (last try stopped at 28% by low memory, no failures until then); (2) ship to codemitra-stable with CodeMitra closed; (3) push the local commits (git log origin/main..main) on your word. **Waiting for your go:** the loop-vs-flow run (16 tasks ready, ~3 h GPU, gap 3; deferred by D-103) and the Kaggle cache (live runs, gap
8). Playwright for the page check: `uv tool install` with `--with playwright` (the `ui` extra).

**2026-12-06: ROADMAP 4.1 first half done (D-101).** The model's `mcp_find` / `mcp_call` are gone: sent on every call, never called (0 in 432 session files); ~144 fewer tokens per chat call. `/mcp` and the GitHub commands are unchanged. Next (decided, D-095): the personal-task run, loop vs flows, on your go.
- **Docs:** [FLOWS_AND_TOOLS.md](FLOWS_AND_TOOLS.md) is the one page for what is built: every path a message takes,
  the fixed flows (quick commands, /try, plan first + step runner, debug, fix, build, learning, night), the loops and
  their guards, the model's tools, the MCP servers, skills, and 9 gaps found while writing it. README, USING, ROADMAP
  and the design docs point to it; today's ideas are I-41..I-44 in SCOPE.

**2026-12-05: live-use fixes from the calculator session, and learning only from reviewed evidence (D-098).**
- **E-208 (shipped to stable, 87059fa):** a spec wrote its tests at mitra-try's root, so every test run collected all
  projects and failed on brick-breaker / neon_chomp. Now a folder of projects is decided by its subfolders, a spec
  keeps its files in one project folder, the chat focuses it, and a project's tests also find root-style imports.
- **D-098 (E-209, E-210):** CodeMitra never starts learning by itself (the exit round had proposed a rule from the
  E-208 bug's symptoms). `codemitra improve --chat` first reviews each new signal (learn / bug / skip, with the
  failures around it); a round learns only from learn, uses each once, and a revert reopens them. `harness revert 0`
  works. Your 40 existing signals start as new: the first `improve --chat --review` goes through them once (Enter
  takes the suggestion, q stops).
- **Your config:** `auto_improve = false` in `~/.config/codemitra/codemitra.toml` (set before D-098 reached
  stable; harmless after it).
- **E-211 (shipped, 92557c7):** CodeMitra starts without internet (the Kaggle check says so in one line).
- **D-099 push and pull (E-212, E-213):** `/push`, `/pull`, `/github [use <account>]`; "push it to github" works
  too. One account for GitHub's official MCP server and for git (gh's active account kprashanth-ai could not
  push). Push asks first and never forces; pull only fast-forwards. No remote: offers a new private repo (MCP).
- **E-214, E-215 fixed:** a plan paused on low RAM now asks (go on anyway / make room / stop) instead of showing
  as failed and re-planning; the planner hand-off no longer makes fake "rephrase" signals.
- **D-100 flows:** a reported bug is reproduced as one test, fixed by the fix flow and checked by a fresh run;
  `/try` ("run it") starts the app and watches it, an error goes to the debug flow; "undo that", "run the
  tests" are commands.
- **Next:** use it live on a real bug (the calculator); the 4 fake rephrase signals from today stay in the review
  queue: mark them skip.
- **Next, on your go:** review the 40 signals, then one `improve --chat` round on what you marked learn.

**2026-12-04 (night): reviewed before daily use.** A code review of D-096 and D-097 found 18 real bugs (E-206, E-207), all fixed with a regression test each (F-201, F-202). The biggest: a failed fix-flow attempt stayed on disk (now taken back unless fewer tests fail), any failing test sent any task to the fix flow (now only a task that asks for a fix), and the chat's guard cut long reasoning. From here: the user uses CodeMitra daily, Claude watches `~/.codemitra/data/runs/` and fixes root causes only.

**2026-12-04 (late): the comparison's partial and pending items built (D-097).**
- **Always on:** the chat has the stream guard and a fitted output cap; edits that break JSON / TOML / YAML are
  refused; write_file over a file that parses is checked too.
- **Behind `CODEMITRA_LOOP_EXTRAS=1`:** last 5 tool outputs, repeat-read note, diff review before done, capsule in
  the loop. Off by default until the run measures them.
- **Next, on your go:** make the neon and brick tasks, then run loop / loop + extras / fix flow with the failing
  test visible.

**2026-12-04 (evening): the fix flow built, dead code out (D-096).**
- **Built (unit tests only):** `solve --flow` now fixes a failing test in a real project: traceback -> the functions
  -> the model writes them whole -> tests, up to 4 fixes. The failure capsule. `bench.personal --tests visible
  --engine flow`. On the 3 real Trip bugs, the flow finds the right function every time (no model run yet).
- **Removed:** `agents/response.py`, 15 unused functions and properties, `build/`, a stale worktree.
- **Correction (E-204):** there are 3 Trip tasks, not 10. More come from the neon and brick snapshots.
- **Next, on your go:** run the personal tasks twice on the laptop, the tool loop and the fix flow, failing test
  visible; the winner becomes the default. (Deferred by D-103: defaults set from published evidence.)

**2026-12-04 (later): one goal, proven fixes built (D-095).**
- **Direction (user):** stop the research and redesign loop; build something useful and working. Goal: CodeMitra
  completes real tasks in your own projects, each decided by a real test, with no false "done". First set: the 10
  `bench.personal` Trip tasks, never run on CodeMitra yet.
- **Built (unit tests only):** no-op edit error, edits that break Python refused, closest lines on a missed edit,
  thinking cap 2048 with the thinking carried over, "N model calls left", output cap fitted to the context,
  `bench.polyglot --tests visible`, E-203 fixed.
- **Quick set run 1** (before these fixes): pass 1/4, false done 5/7, loops and the 1 h cap gone (EVALS).
- **Next, on your go:** run the Trip tasks (3, not 10: E-204) on the laptop for the starting number; fix only what that shows.
- **Gap:** the chat does not use the stream guard yet.

**2026-12-04: harness fixes A-G (D-094) built and committed, not yet run live.**
- **Why:** the first Polyglot run's traces (493 calls) showed thinking loops (E-200, 25% of model time), wrong own
  tests (E-201, 12 of 14 sets fail on the reference) and no stop when stuck (E-202). Research and plan:
  [HARNESS_RESEARCH.md](archive/HARNESS_RESEARCH.md), ROADMAP "Harness fixes (D-094)".
- **Built:** A coding sampling profile; B stream loop guard (13/13 real runaways caught), 4K thinking budget, re-ask
  with thinking off, thinking only first call and after a failure; C stuck guard (cycles, no progress, two strikes,
  `stuck` report, 20 calls); D `solve --flow` LangGraph flow (opt-in); E anchored, frozen tests; F done only after a
  fresh check, `unverified` when nothing checks; G2/G3 new run numbers and own tests vs the reference.
- **Tested:** unit tests only. **Next:** the quick set (G1) for the A3 sampling A/B and `--engine flow`, then the full
  34 vs Aider (G4). The 25 crashed rows of the 2026-12-02 run are in `-dropped.jsonl`; the comparison reruns all 34.

**2026-12-03: v0.9.0 pushed (CI green, no tag or GitHub release yet); the first Polyglot CodeMitra run is partial.**
- **The run** (2026-12-02 evening): 9 of 34 exercises ran. 3 passed, Aider passed 1 of the same 9. False "done" was
  7 of 9 claims. The other 25 never started: the laptop was failing, and its NVIDIA driver crashed it at 00:42 (E-199,
  EVALS.md).
- **Fixed (F-194):** a child that ends without a result now stops the run instead of recording a 0. `--resume` runs
  those exercises again, and the wall cap ends the child's own processes too.
- **Next, on your go:** `--resume results/polyglot/20261202-211342-codemitra.jsonl` for the 25 (several GPU hours),
  then the 34-vs-34 comparison. Optional: tag and release v0.9.0.

**2026-12-02: phase 2 done, released to the local stable copy (not pushed).** The live "lets continue" check passed
3/3 on the laptop, 0 false done (EVALS.md). `codemitra-stable` fast-forwarded d8f0015 → 75cc491 (62 commits), the tool
reinstalled (0.8.9, langchain/langgraph added); a real `codemitra solve` passed in 48 s. Its uncommitted
`mitra-docs` MCP idea (old I-31, the number is now taken) is in `git stash` there. **Next:** the push on the user's go,
then phase 3 (Aider's Polyglot run from 2026-11-24 may be reused).

**2026-12-01: review, then phases 1 and 2 of the new order (D-093, [ROADMAP.md](ROADMAP.md) "Current order").**
- **Review** (two agents, devil's advocate): the core claim was never tested against stock agents, the engine on main
  has no benchmark numbers, false done 14/53; safety gaps in auto mode, secrets to Kaggle, orphaned processes; the new
  memory could turn false.
- **Phase 1 built (E-190..E-194):** auto mode asks before `git push`/history rewrites, `npx`, build scripts after
  their file changed and a file written this turn; the model's commands and tests run without your tokens; timeouts end
  the whole process tree; a timed-out model call stops at its next token; every message to a remote model is redacted.
- **Phase 2 built (E-195, E-196):** solve's done needs the full check after a selection and a real change; memory:
  your sections kept, a verdict per file, "Done" never from the model ("Last turn" from the records), stricter
  "remember", files cut first, a lock, a timeout, context.md's Notes adopted and context.md out of the prompt.
- **Open:** the live "lets continue" check (needs ~11 GB free RAM or Kaggle), then release to `stable` on your go;
  phase 3 waits for its go and the GPU-hour quote.

**2026-11-30 (later): CodeMitra as one simple coding partner (I-40, [ONE_AGENT.md](archive/ONE_AGENT.md), D-092).**
- **Found in your live chat:** the installed 0.8.9 reported practice problems 2-5 "solved, all tests passed" when only
  problem 1 had a test (E-186, in the baseline too). It also asked questions after "yes" and talked like a "thinking
  partner".
- **Built:**
  - E-186 fixed (a pass counts only when a test names the changed file);
  - both chat prompts made a coding partner (D-092, 2,627 of 3,000 tokens);
  - `bench/chatscenario.py`, the practice file as a fixed scenario through the real chat loop.
- **Designed, not built:** one agent with two modes (interactive / unattended), no phases, a todo list from the
  records, MCP tools shown directly.
- **Next:** step 1 on Kaggle: `python -m bench.chatscenario run --arch phased one --repeats 3 --home <s3home>` (about
  3 GPU h), then the refactor steps, each measured.

**2026-11-30: one engine, one model, one baseline (D-089, D-090, D-091).**
- **One model:** every role defaults to qwen3.5:latest; deepseek-r1:8b is out, and the model-screen items X4 and 14f are dropped.
- **Committed (local, not pushed):** b367ea4 = everything up to here with both engines (1,535 tests on each).
- **Then the classic loops were removed:** solve, chat turn and plan runner bodies, the engine switch and the classic fallback, about 730 lines. Without langchain, CodeMitra now stops with the reinstall command.
- **Committed:** the removal as 17f3b80 (local). After it, E-183: a hidden check hashed with Windows line endings would have looked tampered on a fresh Linux clone; hashes now ignore line endings, checked on a fresh clone. 1,535 tests pass.
- **The baseline (D-091):** this version is the only baseline; no old-vs-new benchmark, the `classic-baseline` tag is deleted, earlier results are history. Committed with E-183, tagged `baseline-2026-11-30`.
- **Next, in order:**
  1. Your live test.
  2. The baseline runs on Kaggle (spec benchmark, Polyglot CodeMitra arm, personal trip tasks), on your go.
  3. Make the Trip round of the personal benchmark again (E-184 made the first one untrustworthy).
- **Pushed 2026-11-30:** main at 26c0861 + tag baseline-2026-11-30 (09b804b). CI green on Linux and Windows, secrets scan green. The first CI run found E-184 and 3 gitleaks false positives (fake test tokens, now in .gitleaksignore).

**2026-11-26: the LangChain / LangGraph list is DONE (D-088), not committed, not run live.**
- **Built:**
  - #3: the chat's model calls go through create_agent's handler.
  - #4 + #6: plans run as a LangGraph graph with SQLite checkpoints (`solve --plan X --resume`).
  - #8: ModelFallback puts the laptop model behind Kaggle.
  - #9: PIIMiddleware redacts secrets before a remote call.
  - #10: the tricky-inputs checklist, off until measured (`CODEMITRA_CHECKLIST=1`, `specbench --checklist`).
- **Not adopted:** #5, an interrupt would re-run the reply's earlier tools.
- **Blocked:** #7, the adapters need mcp < 2 (E-180).
- **Next, in order:**
  1. Your live test.
  2. The side-by-side benchmark (classic vs langgraph), then the checklist on its own.
  3. Delete the classic loops.
  4. Commit on your go.

**2026-11-25 (later): MIGRATION phases 1 + 2 DONE (D-087).** The LangChain / LangGraph engine is the default for the solve loop and the chat, and `CODEMITRA_ENGINE=classic` is the fallback. The full suite passes on both engines (1,509). Not run live yet, not committed. **Next:** your test, then the side-by-side benchmark (1b), then delete the classic loops (1c).

**2026-11-25: D-086 phase 1 BUILT, not measured, not committed.**
- **Migration.** The solve loop runs on LangChain's `create_agent` (LangGraph) with ModelCallLimit, ModelRetry,
  ContextEditing and Summarization middleware. CodeMitra's finish gate and small-model fixes are custom middleware
  (`app/core/engine_lc.py`). It's opt-in: `--engine langgraph` / `CODEMITRA_ENGINE=langgraph`. Plan:
  [MIGRATION_LANGCHAIN.md](archive/MIGRATION_LANGCHAIN.md).
- **Tests.** The 195 solve-loop tests pass on both engines, and 15 engine tests run with a real LangChain chat
  model; the full suite is 1,505 passed.
- **Review.** It found 5 bugs, all fixed before any live run. The biggest: LangGraph ran a reply's tool calls in
  parallel. The rest of the features are mapped to a component or kept as ours: see MIGRATION_LANGCHAIN.md.
- **Bench fixes.** E-171 (the marks check now takes SUM/COUNT) and E-172 (the resume folder) are fixed.
- **Overnight results (EVALS):**
  - Stock Aider on Polyglot Python: 6/34 (17.6%).
  - The Stage 3 rerun: 0.604, with false done 14/53 (26%).
- **Kaggle:** 15.5 h left until Sat 28 Nov.
- **Next:**
  1. The user tests the new engine.
  2. The spec benchmark on both engines (phase 1b).
  3. Make langgraph the default only if it scores at least as well.

**2026-11-21: STAGE 2 DONE, PUSHED to main (CI green on 1217572; no tag, version still 0.8.9).** 2.7: `codemitra status [--check]` (features, criteria, tasks, drift, outside-task changes, unplanned, cost; F-155) and the plan put back word for word after compaction (F-157). Done line: a 3-task spec built unattended on the 9B (Kaggle), 3/3 with AC-1..3 true and nothing outside the tasks changed, on run 4 (EVALS). Runs 1-3 found and fixed E-162 (unattended spec builds could not write tests), E-163 (own src/ package imports), E-164 (run 2 "passed" but broke optimize_settlements: new finish-gate check `outside_task`), E-165 (a hidden typer usage error). Kaggle stopped (29.1 h left until Sat 28 Nov). Name check: ~55 small CodeMitra repos on GitHub, no trademark found; keep the name. **Next:** Stage 3 (specs as the benchmark); a v0.9.0 tag only on the user's go, release check first (specs as the benchmark).

**2026-11-20 evening: Stage 2.6 evidence report DONE (committed locally; 2.5 + 2.6 not pushed yet).** After every change: Changed (path:lines) / Ran / Not checked, from the records; live 4/4 reports right (E-161 fixed first). Kaggle stopped (16.8 h left). **Next:** 2.7 `codemitra status`, then Stage 2's done line.

**2026-11-20 evening: Stage 2.5 loop guard DONE.** Live: the PDF feature built 2/2 with AC-1 and AC-2 really true (T2 19 steps, was 32) after E-158 (package_info named the wrong module), E-159 (no hint for a missing test file), E-160 (hints lost at fresh rounds). Kaggle stopped (17.1 h left). **Next:** 2.6 evidence report, 2.7 `codemitra status`; then Stage 2's done line (a multi-step feature from a spec, unattended, no false done).

**2026-11-20 afternoon: Stage 2.4 finish gate DONE; everything PUSHED to main, CI green on e63ed5c after E-157 (openpyxl, no project Python, colour codes) (no release tag yet; `codemitra update` pulls it; version still says 0.8.9, CHANGELOG "Unreleased" lists it).** One gate (no work, script not run, environment, tests failed + done claim, missing output, broken JSON, re-read of long requests) in the chat and the step runner; missing library -> needs_env, install offered, steps rerun. Live (EVALS): E-154 a benchmark-runner check installed fpdf into the system Python (uninstalled at once; runs never install now, the chat always asks), E-155 the 9B made a criterion pass on the missing library (specs missing libraries are not built now). Kaggle stopped (17.4 h left). **Next:** 2.5 loop guard, 2.6 evidence report, 2.7 `codemitra status`.

**2026-11-20: Stage 2.2 + fail-first DONE (committed locally, not pushed).** Specs in `specs/`, approved by you, built with fail-first; live (EVALS): the docs feature built 2/2 with both checks failing first and the README link really there (E-151 closed, F-143); the PDF spec named fpdf2, found missing, offered for install (F-144, part of E-152). 1,390 tests. Kaggle stopped (17.7 h left). 2.3 checked and its 4 gaps fixed (E-153/F-145), 1,395 tests. **Next:** 2.4 finish gate (environment missing vs tests failed in the step runner and the chat; no work / named files / plan files / JSON; refusals give the next action).

**SESSION CLOSED 2026-11-19.** Nothing running (Ollama idle, Kaggle stopped, 17.9 h left until Sat 21 Nov).
Committed locally, NOT pushed: 8f99c63, c3d83f2 (Stage 1), 918391c, 5e975a1 (Stage 2.1) + this docs commit, on top of
the earlier unpushed v0.9.0 work (skills, E-142..E-147). Push / release only on the user's go (CHANGELOG
"Unreleased" lists it). Not committed on purpose: `results/practice.jsonl` (local practice runs),
`results/model_screen-2026-11-08-a.json`.
**Next session, in order:**
1. 2.2 spec format (`specs/project.md`, `specs/F-nnn-<name>.md`: goal, out of scope, AC-n with checks, T-n) with
   the planner drafting and the user approving, plus 2.3's fail-first check pulled in (a Done-when that already
   passes before its task is not a check: E-151).
2. 2.4 finish gate incl. environment-missing vs tests-failed and a plan check for uninstalled imports (E-152).
3. 2.5 loop guard, 2.6 evidence report, 2.7 `codemitra status`; Stage 2 done when a multi-step feature is built
   from a spec unattended on the 9B with no false done.
Parked for discussion: I-38 embedded C (probe needs a C toolchain on the laptop), MongoDB (server, upload API,
dashboard), saran743 invite to the logs repo. Live-check scripts were in the session temp folder (not kept).

**2026-11-19: Stage 2.1 done** (918391c + F-142): a request the rules sort "big" goes to the real planner (Go /
Change / Save), Go runs the step runner; a propose_plan decide does too; step records carry session / plan / task_id.
Live (EVALS): the 9B never picked "plan" itself (E-150, fixed by the rules' "big"); planned tasks' Done-when checks
can test nothing (E-151, docs task "passed" without the README link: Stage 2.3); a missing package loops until the
step runner gives up honestly (E-152: Stage 2.4). 1,378 tests pass. Kaggle stopped (17.9 h left). Not pushed.
**Next:** 2.2 spec format, then 2.3 checks first (fixes E-151), 2.4 finish gate (E-152).

**2026-11-18 evening: Stage 1 DONE.** Live check on Kaggle (qwen3.5 9B, 10 turns on a Trip_splitter copy): 10 of
10 turns answer all 8 questions after E-148/F-140 (runs never set request_kind, had no traces); E-149/F-141 (claims
about earlier turns no longer marked false). 1,371 tests pass. Kaggle stopped (18.5 h left). Committed locally, not
pushed. I-38 embedded C parked for discussion. **Next:** Stage 2 plan (spec-driven core) for discussion before code.

**Earlier the same day: Stage 1 (logs and traces) built.** `codemitra trace check | last |
replay` (`app/core/trace_check.py`); baseline audit 0 of 226 stored turns answer all 8 questions (EVALS). Records now
carry: session_id + schema v2 on every row and call, spec / feature / task on turn_start, files at turn start;
tool rows with seconds, output_chars, the full output in the trace (`tool_output`), MCP server / tool; `change` rows
(diff, hashes; command-made files too), `claim` rows (claims, evidence, verdict); turn_end model_s / tools_s / wait_s,
used {skills, mcp, lessons}, mistake tags (`app/core/turnfacts.py`, 10 fixed tags); machine (OS, GPU, RAM, Ollama
version) on the session row; replay of a turn's first call (`app/core/replay.py`). 1,367 tests pass.
**Next:** the live check (~10 turns, qwen3.5:9b, a demo project) must score 100% in `trace check`; it was not run
because only 6.5 GB RAM was free (rule: 11-12 GB). Then commit, and the Stage 1 done line in ROADMAP.

**2026-11-18 09:55, user left for the office. Committed locally, NOT pushed:** e579a4e (skills foundation + skills
1-3), 6e57206 (xlsx skill + 3 tasks), c5520c4 (E-142: change requests no longer end as an explanation in the look
phase; found by the first skill run: all 6 test-writing runs changed nothing). 1,327 tests pass. Skill results so far
in EVALS.md: writing-tests after E-142 2/3 -> 3/3. **Next:** rerun verify-before-done and debugging after E-142 with 2
repeats, then xlsx; keep or drop each; then pdf / docx / python-game / streamlit-app / long-document; push + release
v0.9.0 on the user's OK. The model is unloaded.

**Earlier (2026-11-17, paused for a trip), v0.9.0 skills in progress:** built-in skills ship in
`app/builtin_skills/` (found in every project; project > yours > built-in); a matching skill's text is loaded into the
turn's phase note by rules (`triggers`, `when: change`), never into the cached system prompt; the 23 local-codex
skills removed (`git rm -r skills`); `codemitra practice --skill <name>` runs a skill's tasks without and with it
(`app/core/skill_tasks.py`, hidden checks outside the folder, "checked after its last change" measure, mutation-graded
test-writing tasks). Skills 1-3 written (verify-before-done, writing-tests, debugging; adapted from obra/superpowers,
MIT, THIRD_PARTY_NOTICES.md). 30 skill tests pass; full suite not run yet. A two-leak bug was caught by a test (a
skill's example was a practice task word for word): fixed, and the first A/B was restarted. **Running:** A/B of the
three skills on qwen3.5:4b was STOPPED before the trip (heat in a bag); rerun it first (`codemitra practice --skill <name> --model qwen3.5:4b --ctx 32768 --repeats 2`, CODEMITRA_HOME=scratch), ~1.5-2 h on the laptop or faster on Kaggle. **Next:** read
the A/B, keep or drop each skill, full suite, then xlsx / pdf / docx (from anthropics/skills, Apache-2.0),
python-game, streamlit-app, long-document; the user may move later A/B runs to Kaggle (asked, not answered).

**2026-11-17, evening: v0.8.9** (E-141/F-133): long files written as one silent tool call no longer stop the turn (Kaggle proxy keep-alives, laptop stall limit from measured speed, retry in parts). The notebook changed: a running Kaggle session keeps the old proxy until its next `kaggle start`. Open: SCOPE I-36 document skills + the two skill bugs it found (repo skills not shipped to users' projects; skill index cut at 800 chars) await the user's go; §15 plan awaits go; MongoDB vs other + Vercel vs Worker undecided.

**2026-11-17, later: v0.8.8 PUBLISHED** (714b869, CI green after E-140/F-132: 2 guide tests needed a real key; tag v0.8.8 + pre-release). User messages saran directly (no #13 comment posted).
Kaggle setup checklist (account, key, phone = notebook internet, GPU hours, first run; done steps shown ✓), `codemitra
kaggle check` / `/kaggle check` with a CPU-only internet probe (live on our account: 22-25 s, no GPU hours; internet-off
probe gave #13's exact error in 46 s), `kaggle start` checks internet before any GPU push, the guide opens the page and
waits for "done". 1,274 tests. Next: saran runs `codemitra update` then `codemitra kaggle check` after verifying his
phone. Note: a GPU run of codemitra-gpu-server was RUNNING on our account from 06:07 UTC (the installed CodeMitra's
when-needed start), left alone.

**2026-11-17: v0.8.7 PUBLISHED** (pushed 6d40421, CI green on Windows + Linux, tag v0.8.7 + pre-release, reply
posted on #13). Items 1-2 below are done; saran now verifies his phone and runs `codemitra update`.

**SESSION CLOSED 2026-11-16.** Handoff for the next session:
1. **(done 2026-11-17)** **v0.8.7 is committed locally, NOT pushed** (099071b E-137 Kaggle internet check + account named; efe8bfb E-138
   prompt budget fix for CI, L-054/L-055; plus this docs commit). Release check shown; 1,260 tests pass. On the
   user's OK: push main → wait for CI green (L-054; v0.8.6's CI was red on the prompt budget, fixed by E-138) → tag
   v0.8.7 + GitHub pre-release → post the drafted reply on #13 (root cause: saran's Kaggle notebook has no internet,
   phone not verified; steps: verify phone, `codemitra update`, `kaggle status`, `kaggle start`). The reply text is in
   the session scratchpad; rewrite it from this line if lost.
2. saran743 (issue #13) is blocked until v0.8.7 is out. His account is `saisarann`.
3. New ideas waiting for the user's go (SCOPE): I-31 learning-curve proof of self-improvement, I-32 task records with
   verified outcomes, I-33 usage report (tasks, tokens, time, cost). Suggested order: I-32 → I-33 → I-31.
4. Still pending from before: live checks (practice --repeats 3 before/after E-133, qwen3.5 vs coderparse), the new
   Kaggle notebook not yet run live on our account, issue #12 reply (fixed in v0.8.5/0.8.6, released).
5. Laptop: an old `improve --chat --rounds 1` process (from the installed CodeMitra) kept a 5.8 GB model loaded and
   free RAM at 0.8 GB; it was not stopped (needs the user's OK).

**Now (2026-11-16, later):** v0.8.6 pushed and released; saran's retry showed the real cause: his Kaggle notebook has no internet (phone not verified). E-137/F-129 (v0.8.7): internet checked first in the notebook, Kaggle's saved settings read back, the account and its key named on every start/status/setup, a key for another account refused. Release check shown; push on the user's OK. CI on v0.8.6 was red (prompt budget 3,005-3,015 > 3,000): E-138/F-130 fixed it (worst case 2,974).

**Earlier (2026-11-16):** issue #13 (saran743, new tester: `/kaggle start` stuck at "installing Ollama") fixed as E-136/F-128: install time limits + retry, a `still installing · N min` line, and a 45-minute not-ready watchdog in the notebook so a stuck run cannot burn GPU hours. v0.8.6 (everything below + E-136) is ready, release check shown, waiting for the user's OK to push; then saran runs `codemitra update` and tries again. The live Kaggle check of the new notebook is still to do. Self-improvement proof plan (learning curve on 52+ held-out tasks, verified lessons memory) proposed, waiting for the user's go.

**Before (2026-11-15):** v0.8.4 published; v0.8.5 (E-132, issue #12) + threads/coach/practice/live fixes + the six research quick wins (E-133/F-125, `reports/CodeMitra next features research.md`) + skills and MCP servers from the CLI (E-134/F-126: `skills add|remove|import claude`, `mcp add|remove|import cursor|vscode`, short skill index + `use_skill`; 1,245 tests) are committed locally, **not pushed** (plan agreed: live checks, then release v0.8.6 on the user's OK). Live checks pending (Kaggle started 2026-11-15 evening, stayed queued for over 1.5 h): practice `--repeats 3` before/after E-133, and qwen3.5 vs qwen3.5-coderparse (laptop had 5.4 GB free RAM; Kaggle not started; the SearXNG uv fix on Kaggle is also unproven). Next from the research (medium): best-of-N on Kaggle with tests as the judge, 4B→9B on failing tests, verified lessons memory (ReMe rules), the D-082 replay + "same mistake twice". · **Last updated:** 2026-11-16 · **Repo:** https://github.com/prashanth-ds-ml/codemitra

**Before (2026-11-14):** v0.8.4 ready (every must-have of D-077 built: 7-13; two code reviews fixed: E-130, E-131; E-106 closed); v0.8.3 published for friends (`codemitra update` + a daily new-release notice, D-084; issue #11 fixed: installs land in the project's Python, E-128; v0.8.2 fixed issue #10)
**Plan:** [PLAN.md](archive/PLAN.md) · **Scope:** [SCOPE.md](SCOPE.md) · **Decisions:** [DECISIONS.md](DECISIONS.md) ·
**Lessons:** [LESSONS.md](LESSONS.md) · **Open errors:** [ERROR_LOG.md](ERROR_LOG.md)

## Next session starts here (handoff 2026-11-14)
**Where it stands:** v0.8.3 is public (pre-release; D-084 `codemitra update`; E-127 / issue #10: setup on a fresh Windows machine now finds the Ollama winget just installed) at github.com/prashanth-ds-ml/codemitra, CI green on Windows +
Linux, 1,125 tests. Friends clone and run one command (`setup.ps1` / `setup.sh` → `codemitra setup`). The user's
installed `codemitra` runs from ~/projects/codemitra-stable (0.8.1). Owner and push account: prashanth-ds-ml (run
`gh` for this project with `GH_TOKEN=$(gh auth token -u prashanth-ds-ml)`; the global active account may differ).

**Open, in order:**
1. **The user's Neon Chomp live check** (USER_TESTS 2026-11-14): the E-125 / E-126 fixes are proven by tests only.
   Then pull the session log and check it (as on 2026-11-13).
2. **Friends:** the user sends the message; each friend's GitHub username → invite to the private
   prashanth-ds-ml/codemitra-logs (`gh api -X PUT repos/prashanth-ds-ml/codemitra-logs/collaborators/<user>`).
   `codemitra share --pull` brings their sessions into the store.
3. **D-082 plan (waiting for go):** CodeMitra learns by itself first, a coach only guides when it is measurably
   stuck (SELF_IMPROVEMENT.md §14): fair test → replay cases from 👎 turns → "same mistake twice" + stuck trigger →
   coach as guide only → CodeMitra acts on guidance.
4. Old Kaggle notebook `mitra-gpu-server` can be deleted on kaggle.com (the next start makes codemitra-gpu-server);
   `~/.codemitra-before-rename` (July notes) can be deleted when the user wants.

**History (newest first):**
00000000000000000000000000000000. **2026-11-14, v0.8.1 PUBLISHED (pre-release, CI green on Windows + Linux):** one-command setup (D-083: setup.ps1 / setup.sh → `codemitra setup`; end-to-end on a fresh Windows clone: Ready), clean README + docs/guide/, `codemitra share` + private logs repo prashanth-ds-ml/codemitra-logs (D-081). 1,092 tests. D-082 (learn by itself first, coach only guides) is a plan waiting for go. **Waiting for:** friends' GitHub usernames for the logs repo.
0000000000000000000000000000000. **2026-11-14, v0.8.0 PUBLISHED (pre-release):** github.com/prashanth-ds-ml/codemitra (renamed from mitra; the old link redirects) and codemitra-playground; tag v0.8.0 + release page; description + topics; M1 title. Local folders now 05-codemitra, 05-codemitra-ui, codemitra-stable (the installed `codemitra`), codemitra-playground; worktrees repaired; mitra-try kept (user's choice). A clone from GitHub installs and runs 0.8.0. **Next:** your Neon Chomp live check, then send friends the link; the self-improvement + shared-logs plan waits for your go. Old Kaggle notebook `mitra-gpu-server` can be deleted on kaggle.com (the next start makes codemitra-gpu-server).
000000000000000000000000000000. **2026-11-14, D-080 renamed to CodeMitra:** the command is `codemitra`; your ~/.mitra and each project's .mitra/ move to the new names on the first `codemitra` run (nothing lost). Records keep their format. **Not done yet (with v0.8.0):** GitHub repo rename, local folder rename (05-mitra, mitra-stable), push and tag. Older entries below say Mitra.
00000000000000000000000000000. **2026-11-14, D-079 feedback on every turn (1,058 tests):** your next message is the verdict on the last answer (unhappy / happy, recorded by itself), `+` / `-` on the empty prompt rates with one key, a rare "worked?" hint after changes, and a 1-5 key at exit. Over your 169 recorded turns it would have labelled 11 unhappy + 13 happy with no action from you. **Next:** the self-improvement plan (fair test at temperature 0 with 3-run regression check, replay cases from real failures, held-out half, "same mistake twice" number) and the shared-logs repo, both as plans in SELF_IMPROVEMENT.md for your approval.
0000000000000000000000000000. **2026-11-14, E-126 fixed (1,032 tests + 44 new):** your 22-turn Neon Chomp session on d7f9bc1 showed six faults: change requests stuck in a read-only look ("apply it manually" on 5 turns), brick-breaker's tests standing in for neon_chomp's, false "fixed" / "running successfully", the E-125 go-ahead never firing (bold questions), drift to brick-breaker, a 524 ended as "Kaggle ended". All six fixed with tests from the real turns; replayed through the new claim check, 12 of the 22 live answers would have been caught. **Not done:** a live score after these fixes (Kaggle had ended, laptop RAM 5.5 GB free). **Next:** you restart CodeMitra (stable copy) and give it the Neon Chomp controls bug as the live check (USER_TESTS).
000000000000000000000000000. **2026-11-13, E-125 fixed (not committed yet, 989 tests):** your Neon Chomp PRD in mitra-try got the same "Should I create all the initial files now?" six times while you said yes: each turn ended after the decide call, which only talked. Now a short yes to work CodeMitra offered starts that work at once (no decide call), a repeated answer gets one more decide call that is told your answer, a pasted spec/PRD is planned, and a PRD is no longer sorted as writing. Behaviour set now 15 cases (B15_yes_after_offer). Also on 11-12 (13 commits, not pushed, this file had not caught up): D-078 Phase 1 (tests after every change, honest partner, E-109..E-115), 1d about-you / outside-tech (E-116..E-119), step 6 /bad → held-out case (E-120), step 5 `codemitra practice` (MBPP+, HumanEval+, Spider; first run 13/20 → 18/20 after E-124). **Your stable copy** (`mitra-stable`) is still at 1208270, without this fix. **Next:** commit E-125, move the stable copy forward, you restart CodeMitra and paste the PRD again (or `/plan build Neon Chomp from the PRD`).
00000000000000000000000000. **2026-11-11 evening, pushed (6 commits after v0.7.0, 917 tests):** E-101 four behaviour misses fixed by prompt; D-073 `codemitra improve --chat`; E-102..E-105 from your live session (look_up phase for the web, ABOUT_CODEMITRA self-knowledge, "I said ..." is a correction signal, no false summary line); D-074 talk on the laptop, work on Kaggle (only when the conversation fits the laptop's context); E-107 a quiet start after Kaggle ended, Kaggle starts on work only; D-075 two self-improvement layers (layer 1: a round by itself at exit after 3+ new signals; layer 2: `codemitra coach` via claude -p, its rules queued for layer 1). Behaviour set 14 cases. AlphaCodium ideas I-27..I-30 in SCOPE. **Not done:** the live quick score of these fixes (GPU was busy), a live improve round, the version bump, E-106 (budget check misses the phased prompt). **Next:** you use CodeMitra (`/bad <why>` on wrong answers); `codemitra coach` when the header reminds you; the quick score when the GPU is free; then step 4/5 (the coach's code fixes match them: background app start, tests after every edit, no "fixed" without a passing run, plan validation, a turn time budget).
0000000000000000000000000. **2026-11-11, session closed** (v0.7.0 pushed, 1e811cc, 882 tests). Your ~/.codemitra now uses qwen3.5:latest (chat, planner, builder; 64K on the laptop). Self-improvement is not automatic yet (SELF_IMPROVEMENT.md section 12). **Next session starts with the user's choice:** (a) fix the 4 rule-type behaviour misses directly, or (b) wire `codemitra improve` to `codemitra score` + conversation signals first; then grow the behaviour set to the 15 scenarios, the full coding score (qwen vs mimo), step 4. User first: restart CodeMitra, try USER_TESTS v0.7.0.
000000000000000000000000. **2026-11-11, v0.7.0: One CodeMitra (D-071) + qwen3.5 (D-072)**: the phased loop is the default (decide first with no file tools, then look / change / plan); qwen3.5:latest is the model everywhere (laptop 64K, Kaggle 256K); threads memory; runaway guard, output cap, empty-answer nudge. A/B (qwen, 64K): phased 13/19 in 8.3 min > router 12/19 > one 11/19 (EVALS). **Next:** (1) the 4 remaining behaviour misses (small talk mentions the project; memory case adds the snake; brainstorm about the code should look; summary date); (2) grow the behaviour set toward the 15 scenarios; (3) the full `codemitra score` with the 10 coding tasks, qwen vs mimo; (4) step 4. User: restart CodeMitra, chat, `exit` once so threads get written.
00000000000000000000000. **2026-11-11, v0.6.4**: long answers no longer vanish while written (E-097); a working footer shows time, speed and this machine during a turn; the Claude Code-style screen parked as I-26. **Next (from the user's live session, pending their go):** (1) project review path: read everything, run the tests, write REVIEW.md, change nothing; (2) the explainer may run tests (it states unverified numbers from stale files: "36/37", "~20 tests"); (3) it re-reads the same file several times in one turn; (4) "what should we work on next" questions; then the full `codemitra score` baseline and step 4.
0000000000000000000000. **2026-11-11, v0.6.2-v0.6.3**: `codemitra <command>` typed in the chat gets a "run it in another terminal" hint (E-096); the status line shows this machine (speed, CPU, RAM free, GPU) and no token count (D-070). Pending your answer: the project review path (read everything, run tests, write REVIEW.md?) and thinking for reviews.
000000000000000000000. **2026-11-11, v0.6.1: deep dive on steps 0-3** (code review + debugging on your real records): 13 issues fixed (E-083..E-095): follow-ups keep their tools, "run/commit/failing" use the loop, codemitra.toml thinking wins, notes sent once, report has no false empty answers, dev/test workspaces never reach ~/.codemitra (10 folders moved to ~/.codemitra/data/dev-runs). Sorting set 54/54. **Next: unchanged: (1) full `codemitra score` baseline, (2) step 4.** Open: E-081 the chat's model stream has no read timeout.
00000000000000000000. **2026-11-11, v0.6.0: D-068 step 3 built: `codemitra score`** (D-069). Starting score (mimo, laptop): quick sorting 46/46 · writing 0/3 · explain 4/4 · ideas 1/2 (15 min, 2026-11-11 01:03); full not run yet. Live fixes from the user's session (E-078..E-080): talking an idea through → answered, "build it" → planned with the discussion; planner streams (Kaggle 524); report names no old night. **Next: (1) the full baseline with the coding tasks: `codemitra score` (1-3 h, laptop, e.g. overnight); (2) step 4, tolerant shell + clear test results** (score before/after). User: re-try the brainstorm on Kaggle; `codemitra score --remote` once on Kaggle.
0000000000000000000. **2026-11-10, v0.5.1: step 2b**: brainstorm / review / opinions about the project → explainer; "go with option 2" → builds; "update the plan …" → edits plan.md. 819 tests. Next: step 3 (measuring set) — scope to agree: add explain / brainstorm / review / sorting checks to it.
000000000000000000. **2026-11-10, v0.5.0: D-068 step 2 the explainer built**: a question about the code gets read-only tools, 6 steps, the last without tools (always an answer); recorded: steps, budget hit, files read, files cited, line refs, asked. Live: snake 8-22 s; CodeMitra's own code: one right (3 steps), one wrong file (6 steps). 817 tests. **Next: step 3, the measuring set + `codemitra score`.** User: ask CodeMitra about one of your projects (USER_TESTS).
00000000000000000. **2026-11-10, v0.4.0: D-068 step 1 everyday chat built**: chat / writing / general take one call, no tools, thinking off (live: mail 3.1 s, first word < 0.5 s); `~/.codemitra/me.md` + `.codemitra/notes.md` every turn; `/copy`; thinking on only for planner and debugger. 808 tests. **Next: step 2, the explainer** (questions about code: read only, 6 steps, must answer). User: restart CodeMitra, check me.md, try a mail (USER_TESTS).
0000000000000000. **2026-11-10, build order agreed (D-068, [BUILD_ORDER.md](archive/BUILD_ORDER.md)); step 0 built**: every turn records request kind, path (loop / plan_first / resume_brief), backend, thinking, notes version, time to first word; signals rephrase / interrupt / undo (copy comes with step 1); plan-first requests are numbered turns with choice, rounds, steps passed; insights split by path / request / backend. 800 tests pass. **Next: step 1, everyday chat** (mail, writing, general; one call, no tools, thinking off; me.md + notes; /copy). Restart CodeMitra to pick up the code.
000000000000000. **2026-11-10, v0.3.0: plan first, then small steps (D-065, PLAN_FIRST.md)**: P0-P5 built; next: the user tries a big request live (plan → Go) and "where did we stop".
00000000000000. **2026-11-10, v0.2.2: CodeMitra asks before using Kaggle (D-064)**, five start-up cases + `/kaggle use`; 11 driven chat tests. The user's own first start will ask (case 2).
0000000000000. **2026-11-10, v0.2.0 published (D-062 B0-B6)**; the user's friend now clones and tests setup + Kaggle (bring their feedback/issues here). Later phase: Modal (D-063, I-24); Kaggle benchmark of CodeMitra's tasks with the AI credits (I-25).
000000000000. **2026-11-10, next: Kaggle/laptop switching** ([BACKENDS.md](archive/BACKENDS.md), D-062): build order B0-B7 written, going through it with the user step by step; v0.1.2 (E-067 start-up fallback) pushed.
00000000000. **2026-11-10, PUBLISHED v0.1.0 + v0.1.1** (pushed as prashanth-ds-ml; tags v0.1.0, v0.1.1; v0.1.0 GitHub release is up; the v0.1.1 release page was blocked by the permission check: the user creates it with gh). v0.1.1: `codemitra kaggle setup <token>` for Kaggle's newer token, no library sign-in noise. Fresh clone from GitHub installs `mitra 0.1.1`. CI v0.1.0 green. Next: colleagues' feedback (issues labelled feedback), then fixes from it.
0000000000. **2026-11-10, v0.1.0 colleague preview ready locally**: README for first-time users, issue forms (feedback, bug), pinned deps, fresh-clone install checked, secret scan clean. Waiting for the user's go to push + tag v0.1.0 + GitHub release; then colleagues clone and send feedback (issues labelled `feedback`).
000000000. **2026-11-10: first live `codemitra kaggle start` worked** (user's laptop, no browser): queued → install → download → mimo 14.5 GB at 262144, fully on GPU → tunnel → ready; `codemitra kaggle status` ✓ answering, 1.3 h used of 30. Next: chat + `/kaggle stop` live check, then the laptop-vs-Kaggle brick-breaker experiment.
00000000. **2026-11-10, `codemitra kaggle start|stop|status` + `/kaggle` (D-061)**: no browser needed. Live-checked read-only on the user's account (username, quota 1.1 h of 30, reset Sat 05:30). The manual notebook run worked (mimo 14.5 GB 100% on GPU at 256K, 37.6 tok/s). Next: the tool reinstall (kaggle package) with CodeMitra closed, then a live `codemitra kaggle start`.
0000000. **2026-11-10, Kaggle remote built (D-060)**: `remote/kaggle/README.md` has the steps; live-tested here with the local Ollama behind the proxy (404 without token, models + facts + 256K + ☁ line through it). Next: the user runs the notebook (USER_TESTS D-060), then the laptop-vs-Kaggle brick-breaker experiment.
000000. **2026-11-10, `/free` built (D-059)** while the user's CodeMitra was open (no /run until it restarts, L-041): exit and start CodeMitra again, then `/free`. USER_TESTS has the 4 checks.
00000. **2026-11-10, restart point:** models set (D-057, D-058: mimo-v2.6:9b at 128K for chat, planner, builder; reviewer deepseek-r1:8b). The `codemitra` tool is editable (uv tool, points at this repo): just exit CodeMitra and start it again, no reinstall (E-029). After the restart: header shows mimo-v2.6:9b 128K and commit 350c372+; free RAM >= ~6 GB first (close Edge tabs); ask CodeMitra to rewrite mitra-try/brick-breaker/plan.md (the check now names T1-T5 folder paths once). Ideas waiting for the user: I-21 `/free` (name + when), I-22 Magnitude dropped by the user. Then UI polish pass A.
0000. **2026-11-09 deep dive (code review of the 22 unpushed commits + own debugging, 1 main + 1 sub agent):** 13 issues fixed, each with a regression test that fails without it (E-053..E-064, E-045; F-rows in FIX_LOG; L-042, L-043); 691 tests pass. Open: E-048 (in UI polish), and a decision for the user: `/run` builds with the chat's model, not the builder role (D-051 mimo-v2.6:9b, unscreened). Next unchanged: restart CodeMitra, rewrite brick-breaker/plan.md, UI polish pass A.
000. **2026-11-09: E-050, E-051, E-052 fixed** (CodeMitra was not running; F-050..F-052, 6 new tests). Chat `run_plan` now uses the /run plan check, runs in the plan's folder, always `python -m pytest -q`, and runs an unchanged plan once per turn; `/run plan.md 4.` drops the final period; `/good` `/bad` after a `/run` judge that night and name what they marked. **Next: restart CodeMitra**, ask it to rewrite mitra-try/brick-breaker/plan.md, then PLAN block "M2 UI polish" pass A (one item at a time).
00. **Later 2026-11-08 (docs only, no code: CodeMitra was running):** the user's mitra-try session ran CodeMitra 83f6245
   while E-049 (6a64ae6) was committed, so the chat's old plan check said ✓ and the night's new one refused (L-041).
   **Restart CodeMitra first.** Then, with CodeMitra stopped, build in order: E-050 (chat `run_plan` skips the check, wrong
   folder, model's test command, re-runs), E-051 (trailing `.` in args), E-052 (`/good`/`/bad` turn), then the
   [PLAN block "M2 UI polish"](archive/PLAN.md) (D-056, all 40 items, one at a time, passes A → B → C). Restart CodeMitra after
   each batch so the changes show. mitra-try/brick-breaker/plan.md still fails the new check (T1 needs itself,
   `brick-breaker/` paths, bare pytest): ask CodeMitra to rewrite it after the restart.
0. 02:00 note: the user's first `/run` attempts ran an old CodeMitra in mitra-try with a plan that had 0 tasks
   (a CodeMitra-written test document, not the `### T1:` format): nothing ran. Fixed (D-054): plan check, background
   run, live view in the chat, `/night`. Verified with a real 1-minute background run in brick-breaker-night
   (cleaned up afterwards: branch deleted, project back on master).
1. **Read the night:** `C:\Users\prash\projects\brick-breaker-night\NIGHT_REPORT.md` (started by the user with
   `/run C:\Users\prash\projects\brick-breaker-night\plan.md 4`, qwen3.5:latest 256K, CodeMitra writes its own tests).
   Score it with the hidden judge (`brick-breaker-night-judge\JUDGE.md`, 25 tests, proven against a reference
   kept out of the project); compare with CodeMitra's own tests (test quality). Look at the night in the dashboard.
2. **PLAN block X** ([EXPERIMENTS.md](archive/EXPERIMENTS.md), I-20): first registry entry, `codemitra judge`, Experiments
   section on the dashboard, model screen re-run (qwen3.5 / mimo-v2.6:9b / deepseek-r1:8b --think on), E-048.
3. **Decide I-19** ([PIPELINES.md](archive/PIPELINES.md)): the phase loop (14e) as a LangGraph pipeline with checkpoints +
   approval interrupt + bigtool (BM25) retrieval; then week 2 of [FIRST_TWO_WEEKS.md](archive/FIRST_TWO_WEEKS.md)
   (`/plan`, plan check, re-plan, planner experiment).
- Still open: A6 adaptive thinking (+ its benchmark night), E-045 flaky MCP test, push (several local commits; the user has not said push yet), memory clean-up offer (WSL, Research Desk server).
- Machine: Ollama 0.40.15 (flash attention + q8_0 KV); models qwen3.5:4b/latest, mimo-v2.6:9b, deepseek-r1:8b.

## Next
2026-11-08 night: A1-A3 + E4 built (append_file, check_code also after every .py write, run_tests targets, crash
hint); E-047 fixed (/model vs /mode, lost Ollama → wait + retry, real pytest summary, no input gap); overnight
stopgap `codemitra night` / `/run` (D-053). First night: C:\Users\prash\projects\brick-breaker-night (plan.md,
tests-first, CodeMitra writes tests; hidden judge in brick-breaker-night-judge). Ollama updated to 0.40.15 by the user;
mimo-v2.6:9b downloaded; model screen re-run stopped so the brick-breaker night gets the machine (user chose); re-run tomorrow (daytime). A6 adaptive
thinking and E-045 still open.

2026-11-08, role routing (D-052): `/role [name]` swaps model, max context, tools, MCP servers and thinking live;
`/model use` switches without a restart; defaults deepseek-r1:8b (planner, reviewer) and mimo-v2.6:9b (tester,
builder, debugger, deployer), falling back to the chat model until installed; builder cannot edit tests/; filesystem
MCP off; header shows roles / learning / dashboard. Downloads of deepseek-r1:8b and mimo-v2.6:9b running; the
model screen (14f) runs when they finish. Phase loop itself (planner → tester → builder ...) still to build.

2026-11-07 night, dashboard reworked after looking at it (headless Edge screenshots): most useful first
(headline with counts, trend tiles, improving per version, your judgment, where it works, sessions, tools/models,
training, then self-improvement internals with problem patterns folded); compact tables (no cut-off columns); real
tool times only (no idle gaps); output tokens instead of summed context; sessions split at each CodeMitra start;
"not recorded (older)" labels.

2026-11-07 night, item 0 built (D-044): code version, machine state, Ollama prompt/load time, your corrections
(diffs), declines, /good /bad, wrap-up / compaction / failed calls traced, crash rows; dashboard: trends day by day,
per CodeMitra version, by project / model / kind, first try, time to green, your judgment, crashes, project filter.
Live: streamed replies keep Ollama's timings (4B: load 7.6 s). No chat has run on the new code yet (0 traces):
the user waits to start. Pushed both repos earlier (11 + 1 commits). Brainstorm: I-14 friend's data, I-15 shared
knowledge base (SCOPE).

2026-11-07 late, brainstorm documented (no code): [SELF_IMPROVEMENT.md](archive/SELF_IMPROVEMENT.md) (loop, what we
have / miss, item 0 recording design, trends, dashboard views, link); PLAN "Next up" item 0 first; the user's
running chat (started 19:18) was on pre-D-041 code: records merged by hand, restart needed for traces. The user
asked to keep brainstorming and documenting before building.

2026-11-07, MCP next steps added to PLAN M4 (no code): Serena on/off trial on a playground level, Playwright
when the first web project starts, Research Desk MCP as planned. Other candidates noted in chat (DuckDB, ABDM docs,
Docker) are not planned yet.

2026-11-07, E-046 (committed locally): compaction now at 80% of the context (was a fixed 120K, so 256K was half
unused); `/context 128k|256k|auto` switches the size live, kept per model. I-7 plan (+ step M: prompt-processing time)
and I-8 (one explore sub-agent, after M) waiting for the go; no sub-agents otherwise (user, 2026-11-07).

2026-11-07, dashboard I-6 / D-041 (committed locally, not pushed):
- Central append-only store `~/.codemitra/data/` (records + traces, every folder CodeMitra ran in, never deleted); full traces
  with thinking; turn outcomes; page `~/.codemitra/dashboard.html` with sessions, tools/MCP, models, improvement per harness
  version, training data; rebuilt on session end and by `/report`; `codemitra report --export-training`.
- Live on real data: 8 sessions / 31 turns imported, build 2.1 s; run_command failed 19/20 (mostly real game bugs, plus
  pre-E-040/E-041 cases); 0 usable training turns yet (all records predate traces).
- D-042: `codemitra dashboard` serves it on http://127.0.0.1:8765/ with a Refresh button (live check: page 25 ms
  from cache, Refresh 0.5 s).
- Next: the user looks at the page (PLAN I-6 step 6), then push. E-045 (flaky MCP start timeout under load) open.

2026-11-07 (D-039, D-040 pushed; E-044 committed locally):
- E-044: a cut-off Qwen3.5 tool call (Ollama `XML syntax error ... unexpected EOF`) no longer crashes the turn: the
  model is told and retries in parts (max 2). Seen live on "make a detailed report" (one 5.2K-token call, 3m20s).
- D-039: flash attention + q8_0 KV in Ollama; the 9B (`qwen3.5:latest`) runs at 256K (12 GB, 43% GPU); last model set
  to it.
- D-040 / E-043: memory check at every start (`app/fit.py`): one line ✓/⚠/✗, and when not comfortable the programs
  to close and a smaller option; also in `/doctor`. 15 tests; 570 pass. Live: ✗ with 6.3 GB free (VS Code 2.1 GB, a
  `pt_train.py` job 1.9 GB listed).

2026-11-06 night, self-improvement (D-038):
- Step 0 (E-033): shell chains / cd / Git Bash paths; guard counts real failures; failed commands show why.
- Step 1: harness settings (`app/core/harness.py`, `codemitra harness`), used by solve, plans and chat.
- Step 2: `codemitra report` (failure patterns from `.codemitra/runs/**/*.jsonl`, `app/core/analyze.py`) and
  `codemitra report --html` (dashboard at `~/.codemitra/dashboard.html`, `app/core/dashboard.py`). Level runs now keep their
  records in `codemitra-playground/.codemitra/runs/level-*`. First report: Level 01 run, 28 calls, 4 tool errors (reading
  paths that do not exist yet).
- Step 3: `codemitra improve` (`app/core/improve.py`): local proposer (9B by default, needs ~11 GB free RAM; `--proposer
  qwen3.5:4b` otherwise) suggests one rule / tool text / limit for the top pattern; the builder solves the bench tune
  half with the current and the proposed harness; kept only if more pass (hidden tests) at <=120% prompt tokens.
  Attempts in `~/.codemitra/harness/attempts.jsonl` and on the dashboard. Live dry run (4B proposer): "verify file
  existence with list_files before reading or editing" for the tool_error pattern, 10 s.
- Deep dive (E-036..E-039): improve looks only at the current harness version's records, model errors and broken
  grading stop the A/B, proposer unloaded + free-RAM check, worst-case harness within the prompt budget, harness
  step limit applies to `codemitra solve`, every subprocess has a timeout; health check has a self-improve step.
- Live session 2026-11-06 (brick breaker in mitra-try, user playing): E-040 (quote-blind chain split) and E-041
  (a running game reported as failed) fixed; chat prompt: project questions are answered from the files, not the web.
  Open: CodeMitra has no way to start a program and leave it running for the user (games, servers); pip installs went
  to the user Python, not a project venv.
- Next: step 4 overnight runs (needs the user's ok to create a scheduled task); more run records from real sessions.

2026-11-06 evening (all pushed; 431 tests; Windows + Linux CI green):
- **M1 core loop** (`app/core/`): one loop, 7 tools, tests decide done; `codemitra solve "task"` and `codemitra solve --plan plan.md`
  (task by task until each task's "Done when" test passes). Live: fizzbuzz solved in 4 steps / 12 s.
- **The chat runs on it** (D-037): every message is one agent loop until the model answers (tools: core + shell, web,
  MCP, run_plan); ask / auto-edit / plan modes; `/fix` = the loop until the command passes. Live: the user's
  "plan, implement, test, fix, repeat" message -> 10 steps, failing test fixed, all tests pass.
- **Old engine removed**: router, planner/brainstorm/reader/subagent/registry, file/shell/web agent loops, LangGraph
  fix workflow, work modes, plugins, advisor, cloud builders (-5,212 app lines, -2,805 test lines).
- **Level 01** (codemitra-playground): plan + 17 visible + 55 hidden tests + reference; `scripts/run_level.py`.
  Waiting on the user's ok to run CodeMitra on it.
- 4B and 9B at 128K (D-036); context use = latest prompt size (E-025).

2026-11-06, terminal assistant session (all pushed; 645 tests; Windows **and Linux** CI green, Linux blocking again):
- **Interface (D-031..D-035):** `app/ui/` with the Phosphor theme, live streaming, thinking line, one line per tool
  step, inline arrow-key approvals with coloured diffs, startup straight to the header (remembered model), framed
  input + status line, multi-line input (shift+enter), saved history, `/` and `@` menus, paste folding, esc to stop
  with type-ahead, shift+tab modes (ask / auto-edit / plan), title + bell notifications, folded output + ctrl+o.
  Mock: https://claude.ai/artifact/DgT44qmxc48rG9n3LB6hiR. Person-only key checks: USER_TESTS.md (2026-11-06).
- **Models (D-032, D-033):** only official qwen3.5 tags with 4B+ are listed; context measured on this machine:
  4B at 64K (100% GPU, 82 tok/s), 9B at 128K (47% GPU, 10 tok/s). EVALS 2026-11-06.
- **Bugs fixed:** E-016 (thinking dropped), E-017 (old/new interface mixed), E-018 (bad tool args crashed a turn),
  E-019 (questions started builds; nested project copies), E-020 (silent turns; removed commands in replies),
  E-021 (Windows quotes), E-022 (keyword routing), and the old review findings E-001, E-002, E-003, E-005.
- **Playground:** leftovers from CodeMitra's runs moved out (backup in the session scratchpad); `.codemitra/` ignored.

**Next decision (user):** go for M1, the core loop that can run plan -> implement -> test -> fix on a playground
level; it replaces the keyword router and the planner/file/shell agent hand-offs that caused E-019, E-020, E-022.
Level 01 needs its `plan.md` and tests written first (no level content exists yet). Still waiting on the user's OK:
starting the real MCP servers (downloads + GitHub token). M0 baselines still need ~10 GB free RAM.

Earlier:
2026-11-05: code renamed to Mitra (920ee63); MCP client on the official SDK with day-one servers (8a91474, D-030):
git, GitHub (remote HTTP, token from `gh auth token -u prashanth-ds-ml` via `~/.codemitra/mcp.json`), Context7,
filesystem, Semgrep on; fetch, AWS docs, Serena off. 640 tests pass (Windows CI green; Linux has the same 8 E-005
failures as before). **Not yet done:** starting the real servers (`python -m app.main mcp test <name>` from this
folder) needs the user's OK, because it downloads the packages (`uvx`/`npx`) and sends the GitHub token to GitHub's
MCP endpoint. Pin their versions after the first good start.

M2 design written: [M2_PLAN.md](archive/M2_PLAN.md) (D-028 MCP). Models stay qwen3.5:4b + 9b (D-029).

Plan v2 agreed 2026-11-05 (D-017..D-027): terminal coding assistant on local models (M2); CodeMitra plans and builds
locally, unattended (M3); Claude Code only as a fallback; practice ladder in a separate repo `codemitra-playground`;
MCP + Harness² in M4; fine-tune last (M7). Old scope and plan in `docs/archive/`. GitHub milestones and tracking issues renamed to M0-M7 (old M8 closed).
Practice ladder repo created: https://github.com/prashanth-ds-ml/codemitra-playground (public; skeleton, plan format v0,
`scripts/check_level.py`, CI green). Both repos push as prashanth-ds-ml via a repo-local credential helper.

The next unticked items in [PLAN.md](archive/PLAN.md), M0:
1. Baseline runs: 5 stock agents x qwen3.5:4b and qwen3.5:9b on the 10 tasks. Start the bench server first
   (`python bench/ollama_server.py`, port 11435), then per agent and model:
   `python bench/run.py --agent bench/configs/<agent>.toml --model <model>`. At ~1-15 min per run this is several hours;
   the 9B runs need ~9.6 GB free RAM by the preflight rule (it worked at 6 GB with 3.2 GB lowest, see EVALS).
2. Kill check 1 (together), then release v0.0 + post 1 (lock file of tested versions first; release check shown to you)

Done 2026-10-26: model check, prompt overhead, 64K context setup (see EVALS.md). A Med360 overnight experiment was
running on this machine (uses a remote vLLM, not the GPU); RAM was ~6 GB free.

Session closed 2026-10-26: the bench Ollama server is **not running**. Claude Code stopped it while the session was
idle because the machine ran critically low on memory (nothing lost; all results were already pushed). Before the
baselines: free RAM first (U-006: close Edge, Chrome, the ChatGPT app, or reboot), then start the server and let
preflight check RAM.

To restart Research Desk afterwards: in `portfolio/04-local-deep-research-vertical`, run
`uv run langgraph dev --no-browser --no-reload --port 2025`.

## Bench tools
- `bench/bench.py` (tasks, grading, validate) · `bench/proxy.py` (logs every model call) ·
  `bench/preflight.py` (refuses unready runs) · `bench/run.py` (one agent x tasks, records in `results/runs/`) ·
  `bench/model_screen.py` (12 native tool-call cases per model, plus speed and GPU fit at 32K/64K) ·
  `bench/ollama_server.py` (bench Ollama on 11435: 64K context, one model, one request; D-016) ·
  `run.py --overhead` (stops an agent after its first work call and records its prompt cost)
- Stock agents installed: Claude Code 2.1.310, Codex 0.162.1, OpenCode 1.17.8, dsh 0.1.5-rc.1, Aider 0.86.2
  (uv tool, Python 3.12), deepagents-code 0.2.1 (uv tool, Python 3.14, Ollama extra,
  `--with colorama`: without it its local server crashes on Windows)

## Machine
- GPU: NVIDIA GeForce RTX 5050 Laptop, 8 GB (8151 MiB), driver 610.47; `nvidia-smi` power limit N/A (default 80 W)
- RAM: 24 GB · Ollama 0.40.8 · Python 3.12 (shared root `.venv`)

## Notes
- local-codex was imported from its public GitHub version (commit dd93fa6). Its own docs, AGENTS.md, CODEMITRA.md,
  skills.md and codemitra.toml are in `docs/archive/local-codex/` (history, not instructions).
- The package is not installed into the shared venv (a top-level `app` package would clash with other projects); run
  tests from this folder with `../../.venv/Scripts/python.exe -m pytest`.
- `requirements.txt` (old pins) was dropped; a lock file from the tested versions is due before the v0.0 release.
- Shared venv has an unrelated pre-existing conflict (`langgraph-api` vs `opentelemetry-exporter-prometheus`).

## Where things are
| File | What it tracks |
|---|---|
| `CLAUDE.md` | Rules for working in this repo; read-first order |
| `docs/PLAN.md` | The checklist; tick items with dates |
| `docs/SCOPE.md` | What and why, impact scoring, ideas to test, honest limits |
| `docs/DECISIONS.md` | D-numbered decisions (append-only) |
| `docs/ERROR_LOG.md` | What went wrong (E-nnn) |
| `docs/FIX_LOG.md` | What we changed (F-nnn), incl. fixes that failed |
| `docs/LESSONS.md` | Rules learned so mistakes are not repeated (L-nnn) |
| `docs/PROGRESS_LOG.md` | Timeline + scoreboard |
| `docs/EVALS.md` | Benchmark method and every result |
| `docs/CASE_STUDY.md` | One-page story (written at v1.0) |
| `docs/USER_TESTS.md` | Only the checks that need you |
| `docs/POSTS.md` | LinkedIn drafts, links, feedback |
| `CHANGELOG.md` | Changes per release |
