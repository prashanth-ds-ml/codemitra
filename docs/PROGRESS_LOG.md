# Progress log: how CodeMitra was built

The detailed record behind the [case study](CASE_STUDY.md): one row per working session or milestone, in order.
Numbers link to [EVALS.md](EVALS.md); bugs to [ERROR_LOG.md](ERROR_LOG.md); fixes to [FIX_LOG.md](FIX_LOG.md);
decisions to [DECISIONS.md](DECISIONS.md).

## Timeline

| Date | Milestone | What happened | Release / post |
|---|---|---|---|
| 2026-10-24 | Planning | local-codex reviewed (E-001..E-003); deepseek-harness, Harness², Uber Debug Assist, Deep Agents, bigtool studied; research on local-model support in coding agents; scope, checklist and impact scoring agreed (D-001..D-012); repo set up with docs only | - |
| 2026-10-24 | M0 | Public repo created and pushed; local-codex (dd93fa6) imported, its docs archived; 561 tests pass in the shared venv; lint gate (undefined names) found and fixed E-004; CI added (Linux + Windows tests, gitleaks) | - |
| 2026-10-24 | M0 | Benchmark v0: fake payments SDK + FastAPI shop, 10 tasks (5 tune / 5 held-out), visible + hidden tests, tamper check; all 10 validated; 17 harness tests | - |
| 2026-10-24 | M0 | Bench tooling: logging proxy (every model call, tokens from Ollama itself), preflight (blocks at 3.8 GB free RAM), run recorder (fresh git workspace, timeout with process-tree kill, diff, grading, fingerprinted completion marker, infra kept apart); 15 new tests, 593 total | - |
| 2026-10-24 | M0 | Stock-agent configs from Ollama's own integration docs (Claude Code, Codex, OpenCode, Aider, deepagents-code; clean per-run config dirs); Ollama docs say these agents need >= 64K context; deepagents-cli found deprecated, replaced by deepagents-code; E-006/E-007 caught by tests before any real run | - |
| 2026-10-24 | M0 | Model choice made a measurement (D-014): `bench/model_screen.py` runs 12 native tool-call cases (exact `str_replace`, error recovery, no-tool restraint, ~10K-token prompt) plus speed and GPU fit on 13 local tools-capable models; 7 scorer tests | - |
| 2026-10-25 | M0 | Screen not run: free RAM 2.7 GB even after stopping the Research Desk backend (9.6 GB); browsers and the ChatGPT app hold ~10 GB more. Blocker recorded as U-006 | - |
| 2026-10-26 | M0 | Models picked from published benchmarks (D-015): qwen3.5:4b + qwen3.5:9b. Bench-owned Ollama server at 64K (D-016). Model check: 4B 9/12 at 81 tok/s, fully on GPU at 64K; 9B 11/12 at 20 tok/s, 64% on GPU. Prompt overhead of 5 stock agents: 2.7K-12.2K tokens. First real runs found 4 bench bugs (E-008 cut prompt in our own screen, E-009..E-011), all fixed with tests; README/SCOPE overhead claim corrected to measured numbers | - |
| 2026-10-26 | M0 | Session closed. Idle bench Ollama server stopped by Claude Code for critically low system memory; U-006 (free RAM) reopened before the baselines | - |
| 2026-12-18 | v1.0 workflows (D-111) | Design agreed item by item (WORKFLOWS.md), then W1-W8 built: run log, handoff note, Fix, Change, Chat + router, Run, Commands, improvement loop; E-283 / E-284 fixed (F-275, F-276); 3 helper agents on branches, merged; full suite: 2,124 tests pass (3 parallel batches; 1 timing test that tripped under that load passes alone) | not released (W9 measurement next) |
| 2026-12-17 | v1.0 prep (D-110) | The v1.0 finish line set (B1-B12). On branch `v1-prep`: personal paths out of tracked files, SECURITY / CONTRIBUTING, README results with intervals (`bench/report_g1.py`) and limitations, a benchmark check of all 23 tasks (E-282 one unfair task; E-283, E-284), CHANGELOG and release notes drafts, case study and post drafts, a fresh-clone install test; full suite 2,012 passed | - (not pushed) |

## Scoreboard

Filled from EVALS.md at each milestone.

| Metric | Stock agents (best) | CodeMitra v0.1 | v0.2 | v0.3 |
|---|---|---|---|---|
| Pass rate, qwen 4B | - | - | - | - |
| Pass rate, qwen 9B | - | - | - | - |
| Fixed prompt + tools (tokens) | - | - | - | - |
| Broken tool calls per task | - | - | - | - |
| % solved locally (with escalation) | n/a | n/a | n/a | - |
| Frontier ₹ per task | - | - | - | - |
| GPU Wh per solved task | - | - | - | - |
| 2026-11-10 | v0.1.0 preview | Colleague preview prepared: deep-dive review fixes (E-050..E-066), `/free`, Kaggle GPU (`codemitra kaggle start|stop|status`, first live start worked: mimo 256K fully on GPU, 37.6 tok/s), README rewritten for first-time users, feedback + bug issue forms, dependencies pinned, fresh-clone install checked in isolated dirs (9 s, `mitra 0.1.0`), secret scan of files and history clean | v0.1.0 (tag + push waiting for the user's go) |
| 2026-11-11 | D-068 steps 1-3b | v0.4.0-v0.7.0 in two days: everyday chat (mail, general), the explainer, `codemitra score` (sorting, behaviour, writing, explain, ideas, small, medium; validated set), two deep dives (13 + 4 fixes, E-076..E-100), status line + working footer, conversation memory (threads), output cap + runaway guard. Root-level redesign: the word-rule router replaced by One CodeMitra, phased (decide with only look / change / plan, then act). Model: qwen3.5:latest replaces mimo-v2.6 (mimo turned conversation into builds; plain-chat probe + A/B). A/B (qwen, 64K): phased 13/19 in 8.3 min, router 12/19, one 11/19; mimo best 11/19 in 25 min. 882 tests | v0.7.0 (1e811cc), pushed |
| 2026-11-12 to 11-14 | D-078, E-125/E-126, D-079, D-080 · v0.8.0 | D-078 phases 1-3 (tests after every change, honest partner, `codemitra practice` 13/20 → 18/20, /bad → held-out case); the user's Neon Chomp PRD session found a yes-loop (E-125) and six trust faults in 22 turns (E-126: change requests stuck read-only, another project's tests, false "fixed", drift, 524 = "Kaggle ended"), fixed with 44 tests from the real turns; feedback on every turn from the next message + one key (D-079: 11 unhappy + 13 happy on 169 old turns, no action); renamed Mitra → CodeMitra (D-080, folders moved: 899 files, 322 MB, nothing lost); fresh clone installs and passes 1,068 tests | v0.8.0 published (pre-release, tag v0.8.0), repos renamed |
| 2026-11-14 | D-081, D-083 · v0.8.1 | `codemitra share` (light, scrubbed sessions → private logs repo prashanth-ds-ml/codemitra-logs; 0 leaks on 27 real sessions); one-command setup (`setup.ps1` / `setup.sh` → `codemitra setup`: Ollama, model by GPU/RAM, Kaggle guided, name, sharing; end-to-end on a fresh Windows clone); clean README + docs/guide/; D-082 learn-first plan recorded; 1,092 tests | v0.8.1 published (pre-release), CI green |
| 2026-11-15 to 11-16 | E-132..E-136 · v0.8.6 | issue #12 fixed (v0.8.5, never published alone); threads keep links, coach writes guidance only (D-082); six research quick wins (E-133); skills and MCP servers from the CLI (E-134); Kaggle queue wait (E-135); issue #13: Kaggle install time limits, progress line and a 45-minute watchdog so a stuck run cannot burn GPU hours (E-136); 1,255 tests | v0.8.6 released 2026-11-16 (CI red: E-138) |
| 2026-11-17 | E-141 · v0.8.9 | Your mitra-try turn (and saran on Kaggle): a long markdown file written as one silent tool call stopped the turn. Prompt fix alone failed live (584 lines in one call). Proxy keep-alives for Kaggle (live through the real proxy: 82 s call, 60 s timeout), laptop stall limit from measured speed, retry in parts; also SCOPE I-36 (document skills) and the learning-loop explainer; 1,285 tests | v0.8.9 |
| 2026-11-17 | I-34, E-139 · v0.8.8 | v0.8.7 published (CI green), #13 replied; saran's v0.8.7 run named his account and the no-internet cause in seconds. User: "guide the users directly in codemitra", "show completed steps as completed": Kaggle setup checklist (5 steps checked live), `kaggle check` with a CPU-only internet probe (proven live: 25 s / 46 s, no GPU hours), start checks first, guided fix; 1,274 tests | v0.8.8 |
| 2026-11-16 | E-137, E-138 · v0.8.7 | saran's retry on v0.8.6 showed the root cause of #13: his Kaggle notebook has no internet (phone not verified; hours show before). Notebook checks internet first; Kaggle's saved settings read back; account + key named on start/status/setup; another account's key refused. CI's prompt-budget failure fixed (worst case 2,974). Ideas I-31 (learning-curve proof), I-32 (task records, verified outcomes), I-33 (usage report) written up; 1,260 tests | v0.8.7 committed, push on the user's OK |
| 2026-11-18 to 11-19 | ROADMAP order, Stage 1, Stage 2.1 · not released | User: "proper spec driven development", "logging traces needs to be perfect", "use the MCP servers which are already present". ROADMAP reordered (logs -> spec-driven core -> specs as benchmark -> skills + existing MCP by trigger -> self-improvement; MongoDB parked). Stage 1: `codemitra trace check / last / replay`, 8 questions; baseline 0 of 226 stored turns answer all 8, live on Kaggle 10 of 10 after E-148; E-149 claims about earlier turns. Stage 2.1: big requests go to the real planner + step runner; live: the 9B never chose to plan (E-150, rules decide now), Done-when checks that test nothing (E-151), a missing package loops (E-152). Embedded C parked (I-38). 1,378 tests | - |
| 2026-11-20 | Stage 2.2-2.4 · pushed to main (no release tag) | Specs before code: `specs/F-nnn-<name>.md` with criteria each checked by its own new test or "you check", approved by you, `/spec`; fail-first checks (E-151: the docs feature now really gets its README link, live); 2.3 checked against the ROADMAP and 4 gaps fixed (E-153); one finish gate from Mingbird in the chat and the step runner, a missing library stops a step and is offered for install (E-152). Live check found E-154 (a benchmark-runner check installed fpdf into the system Python; uninstalled, runs never install, installs always ask) and E-155 (a criterion test written around the missing library; specs missing libraries are not built). 23 local commits pushed; friends get them with `codemitra update`. 1,412 tests | - |
| 2026-11-21 | Stage 2.7, Stage 2 done · not pushed | `codemitra status` + plan after compaction; Stage 2's done line on the 9B, unattended: a 3-task spec 3/3 with its criteria true on run 4 of 4. Runs 1-3 found E-162..E-165 (the worst: run 2 "passed" while it had broken optimize_settlements, caught only by reading the diff; now a finish-gate check). Naming check on GitHub: ~55 small CodeMitra repos, no trademark found; the name stays | - |
| 2026-12-22 | v1.0 | Review of W1-W8 against the design: 28 bugs fixed with tests (E-286..E-296, E-300..E-316); plans in the chat now get their own branch; no public 0.9.0 (D-112); docs and CHANGELOG brought up to the code; 2,264 tests pass | - |
| 2026-12-23 | v1.0 terminal | The v1.0 review shipped to the daily install (d19efa1, CI green). Then the terminal experience (D-113), from a look at Claude Code, Antigravity CLI and Qwen Code: queue, live steps, welcome, suggestions, themes, `/rewind`, quick exit. Tried in a real console with real key events, which showed E-318; E-317 and E-319 found by reading | - |
| 2026-12-24 | v1.0 | The input box stays at the bottom (D-116); a friend's update from v0.8.9 failed and showed three faults (E-345..E-347), so updates now install their own packages (D-117); nine screen fixes (D-118); 1.0.0 released before W9 (D-119) | v1.0.0 |
| 2026-12-24 | v1.0.1 | It starts right under your command (D-120), no grey block behind the choices (E-348), the version in the start box; the full suite ran on GitHub because a live chat was open here | v1.0.1 |

## STATUS.md history (moved here 2026-12-10)

The dated status blocks as they were written, newest first. STATUS.md now holds only the current state.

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

**Before (2026-11-15):** v0.8.4 published; v0.8.5 (E-132, issue #12) + threads/coach/practice/live fixes + the six research quick wins (E-133/F-125, from a local research report, not in the repo) + skills and MCP servers from the CLI (E-134/F-126: `skills add|remove|import claude`, `mcp add|remove|import cursor|vscode`, short skill index + `use_skill`; 1,245 tests) are committed locally, **not pushed** (plan agreed: live checks, then release v0.8.6 on the user's OK). Live checks pending (Kaggle started 2026-11-15 evening, stayed queued for over 1.5 h): practice `--repeats 3` before/after E-133, and qwen3.5 vs qwen3.5-coderparse (laptop had 5.4 GB free RAM; Kaggle not started; the SearXNG uv fix on Kaggle is also unproven). Next from the research (medium): best-of-N on Kaggle with tests as the judge, 4B→9B on failing tests, verified lessons memory (ReMe rules), the D-082 replay + "same mistake twice". · **Last updated:** 2026-11-16 · **Repo:** https://github.com/prashanth-ds-ml/codemitra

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
1. **Read the night:** `<home>\projects\brick-breaker-night\NIGHT_REPORT.md` (started by the user with
   `/run <home>\projects\brick-breaker-night\plan.md 4`, qwen3.5:latest 256K, CodeMitra writes its own tests).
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
stopgap `codemitra night` / `/run` (D-053). First night: <home>\projects\brick-breaker-night (plan.md,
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
