# Status

Current state only; the history of this file is at the end of [PROGRESS_LOG.md](PROGRESS_LOG.md). The plan is
[ROADMAP.md](ROADMAP.md), "Final plan (D-104)"; the release list is [RELEASE.md](RELEASE.md).

**2026-12-24 (late night): deleting is built and the live session's problems are fixed (D-121, E-349..E-364), pushed to `main`; the daily install follows once GitHub's tests pass.** The user's delete of `calculator/` went wrong in many ways; now code runs it, it always asks, and `/undo` brings it back. Tried with the real 9B on a copy of `mitra-try`: which one, the question, the delete, `/undo`. **Open:** a plan step that only writes a document has no valid check (E-365); LangSmith tracing is not blocked (E-366); a real build with a delete in it; the trash is never emptied; 256K still leaves little memory for builds (said, not solved). **Next:** E-365, then the user's yes to release 1.0.2. Proposed, not agreed: replay a few real requests with the 9B before each release.

**2026-12-24 (night): 1.0.1 is released (D-120, E-348), on `main` (fe1706a) and in the daily install.** It starts right under your command, no grey block behind choices, the version in the start box. Full suite passed on GitHub: 2,462 on Windows, 2,458 on Linux. The update from 1.0.0 was tried on a separate copy. **Open:** friends' results on their own laptops; one friend's v0.8.9 install may be half deleted ("Access is denied") and needs `setup.ps1` once; a long build on the new screens with the real model; Mac. **Next:** friends' first problems, then W9 on a free Kaggle GPU (ask first).

**2026-12-24 (evening): a friend's update from v0.8.9 is fixed (D-117, E-345..E-347), and the nine screen fixes are built (D-118); 1.0.0 is released (D-119).** The update and the start install missing packages; setup handles an open CodeMitra; the text follows the box in a taller window; Kaggle's advice is gone. Walked on a v0.8.9 copy with one CodeMitra open. An install on Python 3.11 made itself again. Not checked on another laptop. With the real model: one short edit (qwen3.5:4b) worked. W9 (the benchmark of D-112) has not run. Full suite 2,472 passed.

**2026-12-24 (later): the box stays on the last rows of the window (D-116; E-343, E-344), pushed to `main` (277eb62) and in the daily install the same day.** The user asked for it. Full suite 2,459 passed; checked in a real Windows console with real key presses and a fake model at 92 and 60 columns (start, menus, a long answer, an edit question, a typed answer, `!`, `/test`, ctrl+l, resizing). Not checked with the real model or in the user's own Windows Terminal. The other screen fixes followed the same day (D-118).

**2026-12-24: CodeMitra finishes a document by itself (E-338..E-342), pushed to `main` (98e7a62) and in the daily install the same day.** The math-viz session: "yes please" to "expand the PRD?" opened a read-only step, four writes were refused, a plan skipped the step that writes it, and the answer said it was added. Full suite 2,445 passed; "yes please", "complete the PRD" and "why are you missing ..." replayed with the real qwen3.5 on copies of the project: each one saved new sections in one turn (one run did 2 sections and offered to go on). Not checked: the quality of the text, and the whole chat window with the real model.

**2026-12-23 (late night): the seven screen fixes after the live session are built (D-115, E-336, E-337), pushed to `main` (a85e700) and in the daily install the same day.** One closing card, a short spec card, the project in the status line and `/project`, plain words, whole words at the line end, a short start, fewer false alarms. Full suite 2,411 passed; old and new compared in a real Windows console at 92 and 160 columns with a fake model. Not checked with the real model.

**2026-12-23 (night): four problems of the second live session are fixed (E-332..E-335).** Pushed to `main` and in the daily install the same day. A yes builds what was offered, in the right project; "done" needs the project's tests and every criterion; only the spec's own project is tested at the end; a spec with a known problem is fixed or asked about first. Full suite 2,382 passed; both offers of that session were planned again with the real qwen3.5 (right project, the app itself); no whole build with it yet. **Noted, not fixed:** the timeout report names the line that happened to run, not the loop; checks of a document only look for words; a plan document takes the whole spec flow; words split at the line end.

**2026-12-23 (evening): the first long live session after D-114 was watched, and what it showed is fixed (E-323..E-331, and E-048).** Pushed to `main` and in the daily install the same day. Tests that hang say where; a stuck turn is ended by code; "continue" goes on with the same work; "tests pass" is checked; Kaggle starts in the background and says "ready" only for a working address; the box stays together. Full suite 2,354 passed; checked in a real Windows console with a fake model. **Not checked yet:** the new notebook on Kaggle itself, and all of it with the real model.

**2026-12-23 (later): the box and the status line stay at the bottom while it works (D-114), and E-322 is fixed.** In the daily install; pushed to `main` the same day.

**2026-12-23: the terminal experience for v1.0 is built (D-113), on the local branch `v1-ui`; in the daily install and pushed to `main` the same day.** The queue, live steps, welcome, suggestions, themes, `/rewind` and quick exit; three older bugs fixed on the way (E-317..E-319). Checked in a real Windows console with real key presses and a fake model; not yet with the real model. Your first try found E-320 (no sign of life, and a very slow start, in a folder of 131,000 files), fixed with E-321. **Next:** R3, real use of the five workflows (USER_TESTS, "D-113" and "the five workflows in real use").

**2026-12-22: the v1.0 review is done and its findings are fixed (D-112), pushed to `main` and shipped to the daily install on 2026-12-23 (d19efa1, CI green).** Two reviews of W1-W8 against WORKFLOWS.md found 28 bugs, all fixed with tests (E-286..E-296, E-300..E-316). The big ones: work could lose your unsaved edits or leave you on a work branch, `/do` could approve a later plan, plans in the chat never got their branch, `.env` could enter the first commit, `/add` could break pyproject.toml. No public 0.9.0: next is 1.0.0. Full suite on the merged code: 2,264 tests pass (5 parallel parts). The new workflows have no real use yet: the last live record is of 16 Dec. **Next:** ROADMAP "The last steps to v1.0", R3: your OK to push and ship, then 2-3 days of use (USER_TESTS, "the five workflows in real use"); then W9 on this code (`w9/code100` must be moved to it first).

**2026-12-19: W9 not started: Kaggle's GPU queue.** E-282 fixed (task text, user's OK). Two notebooks waited 2 h each in Kaggle's queue (18 Dec 19:20 and 21:31) and never started; no GPU hours used. E-285 fixed on the way (a network loss ended the queue wait; the fix held live once). Ready to run: `~/codemitra-bench/w9/run_w9.sh` (code090 = 4368cd3 + E-282 text, code100 = 6932a3b; home `w9home`), after `codemitra kaggle start` with CODEMITRA_HOME=w9home reaches ready. Expect 8-10 h for both arms on one notebook.

**2026-12-18 (later): the v1.0 workflows are built (D-111, W1-W8), not measured yet (W9).** On `main` (pushed and shipped to stable the same day, 1b0e738). W1 run log (`core/runlog.py`), W2 handoff note (`core/handoff_note.py`, `/last`), W3 Fix (`core/fix_workflow.py`, `fix_memory.py`, `workbranch.py`; retries by progress, the evidence step), W4 Change (`core/change.py` in the step runner; kinds, tries by progress, the done check, failure reports; `run_script` closes E-284), W5 Chat + router (`core/router.py`: the small-edit trial, two jobs fix first, `/do` = auto-approved Change), W6 Run and W7 Commands (`/try` asks and remembers, `/new`, `/add`, `/help` top 12), W8 improvement loop (lessons review, top problems, rounds record, `results/improvement.csv`), plus run log and notes for Run and Commands. E-283 fixed. Three helper agents built W6/W7, W8 and the Run/Commands logging on their own branches, merged. Full suite: 2,124 tests pass (3 parallel batches; 1 timing test that tripped under that load passes alone). **Next:** your live check of the new flows in daily use; your OK for W9 (Kaggle time, and E-282's task text); then 0.9.0 / 1.0.0.

**2026-12-18: the workflows design is agreed and is part of v1.0 (D-111).** 5 workflows (Chat + router, Change, Fix, Run, Commands) and 4 shared parts (handoff note, run log, fix memory, improvement loop), agreed one by one in the Claude Doc "CodeMitra workflows" and written up in [WORKFLOWS.md](WORKFLOWS.md). Plan: 0.9.0 from today's code (after `v1-prep` is reviewed and merged, and E-283 is fixed), then W1-W9 (ROADMAP "v1.0 workflows") for 1.0.0. **Next:** the user reviews the `v1-prep` summary; then E-283; then the plan for W1 (run log), shown before code.

**2026-12-17 (v1.0 prep): the v1.0 finish line is set (D-110, ROADMAP "v1.0 finish line").** a5aa245 is pushed, CI green, and shipped to stable. v1.0 = the 12 items B1-B12; nothing else blocks it. Claude's part is on the local branch `v1-prep` (not pushed): no personal paths in tracked files, SECURITY and CONTRIBUTING, README results (G1: 0.49 / 0.51, 95% interval about 0.32-0.67, false done about 0.24) and limitations, the "learns from its mistakes" claim removed, a benchmark check of all 23 tasks (one unfair task, E-282; E-283, E-284 open), a CHANGELOG draft, the stable surface and release notes draft in RELEASE.md, CASE_STUDY and post drafts, the demo script (U-004). Fresh clone from the README installed and ran without a model. Full suite: 2,012 passed. **Next, yours:** the U1-U12 list in that ROADMAP section.

**2026-12-10: the full audit is done ([AUDIT_2026-12-10.md](archive/AUDIT_2026-12-10.md)), all five batches.**
42 fixes with tests (E-226..E-270): CI green again (E-227), secrets never printed or passed on, a faster start
(no `ollama list` subprocess, Kaggle check 8 s at most), Kaggle in the chat follows a run after ctrl+c, keys and menus
fixed, one claim rule set, empty replies are errors, ~1,300 lines of dead code removed, docs archived and trimmed.
Full suite in batches: 1,948 tests pass (the full run found E-268/E-269 that per-fix runs missed). CI: the first
run failed on E-270 (no `uv` on CI), the second is green on Linux and Windows (d799d84). One helper agent did Batch 3's
core items. Pushed d799d84. **Shipped 2026-12-16:** stable fast-forwarded to d8b1c3b and the uv tool reinstalled (httpx now declared).
**Next:** your live checks (USER_TESTS, "The audit of 2026-12-10"); the items the audit left on purpose are listed at
the top of the archived audit.

**2026-12-16: D-107 built (not shipped):** at the compaction point CodeMitra asks to grow the context when a bigger one fits free memory; default stays 128K. 7 tests; full suite 1,955 green. Live session check today found E-271 (look-up answered without searching) and E-272/E-273 (musing and self-questions sent to the planner); fixed at the root (D-108, F-266/F-267), not shipped. Ornith-1.5 9B researched (a local research note, not in the repo): user decided to keep qwen3.5:latest, no change.

**2026-12-17 (later): G2 parked; E-278..E-280 fixed (F-271..F-273).** G2 is not needed for daily use; its resume command stays in EVALS. The three G1 bugs are fixed with 4 tests (3 fail on the old code). E-277 (G2 only) waits with G2. `LOOP_EXTRAS` default unchanged (off) until the user decides.

**2026-12-17: G1 done, G2 stopped at 2 of 23 (nothing running).** G1 (Kaggle, 23 items x 3): self-checks off 0.493, on 0.507, within noise; false done 10 and 10; findings and the 3 bugs it showed (E-278..E-280) in EVALS. E-276 fixed (`kaggle start` waits for a new notebook's address). G2 can now use a Kaggle remote (72a824e) and pause / resume (a24f8b5); Kaggle's queue was too long, so it ran on the laptop and Claude Code's low-memory guard stopped it after 2 builds (1 pass, 1 fail). **Next, your choices:** how to resume G2 (EVALS: reap guard off, close apps, 32K, or Kaggle); whether self-checks default on; then fix E-277..E-280 and try "keep the best passing point" instead of rolling back to the start. A queued Kaggle notebook from today may still sit in Kaggle's queue: CodeMitra cannot cancel it; remove it on kaggle.com (it stops itself 30 min after starting unused). (Since then pushed: a5aa245 is on GitHub, CI green, and shipped to stable.)

**2026-12-16: D-109 code items C1-C6 built (committed; not shipped):** path rules
(`/rules`), debug journal, three-angle `/review`, fail-first for the chat's new tests, the "blocked" rule with `source`
on record rows, specbench milestones with criteria and process. 26 new tests (23 fail on the old code; 3 cover the new G2 loop). CI for the
pushed 5e5e44b is green (Linux, Windows, secrets). G1 and G2: see the 2026-12-17 entry above.

## Open
- E-226 part 2: a recalled claim is now "recalled" (shown faint, not false); watch live use.
- D2 step 5 (D-104) parked. USER_TESTS: the live checks for D-104 C and E-225.

## Machine
- GPU: NVIDIA GeForce RTX 5050 Laptop, 8 GB; RAM 24 GB (often ~5 GB free: run tests in batches) · Python 3.12
  (shared root `.venv`) · Ollama on 127.0.0.1:11434.
- Daily tool: an editable uv install of `projects/codemitra-stable` (ship = ff-merge from this repo, then restart).

## Notes
- Run tests from this folder: `../../.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider <files>`.
- local-codex docs are history in `docs/archive/local-codex/` (not instructions).
- Bench tools: `bench/benchlib.py` (tasks, grading), `bench/run.py`, `bench/proxy.py`, `bench/preflight.py`,
  `bench/model_screen.py`, `bench/ollama_server.py`, `bench/h2lite.py` (D-109 G2: the lite tuning loop).

## Where things are
| File | What it tracks |
|---|---|
| `CLAUDE.md` | Rules for working in this repo; read-first order |
| `docs/ROADMAP.md` | The plan (D-104) |
| `docs/SCOPE.md` | What and why, ideas to test, honest limits |
| `docs/DECISIONS.md` · `ERROR_LOG.md` · `FIX_LOG.md` · `LESSONS.md` | Decisions, bugs, fixes, rules learned |
| `docs/PROGRESS_LOG.md` · `EVALS.md` · `CASE_STUDY.md` | Timeline, benchmark results, the story |
| `docs/USER_TESTS.md` · `POSTS.md` · `RELEASE.md` | Checks that need you, post drafts, the release list |
| `docs/FLOWS_AND_TOOLS.md` | Every flow, loop and tool as built |
