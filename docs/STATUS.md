# Status

Current state only; the history of this file is at the end of [PROGRESS_LOG.md](PROGRESS_LOG.md). The plan is
[ROADMAP.md](ROADMAP.md), "Final plan (D-104)"; the release list is [RELEASE.md](RELEASE.md).

**2026-12-10: the full audit is done ([AUDIT_2026-12-10.md](archive/AUDIT_2026-12-10.md)), all five batches.**
42 fixes with tests (E-226..E-270): CI green again (E-227), secrets never printed or passed on, a faster start
(no `ollama list` subprocess, Kaggle check 8 s at most), Kaggle in the chat follows a run after ctrl+c, keys and menus
fixed, one claim rule set, empty replies are errors, ~1,300 lines of dead code removed, docs archived and trimmed.
Full suite in batches: 1,948 tests pass (the full run found E-268/E-269 that per-fix runs missed). CI: the first
run failed on E-270 (no `uv` on CI), the second is green on Linux and Windows (d799d84). One helper agent did Batch 3's
core items. Pushed d799d84. **Shipped 2026-12-16:** stable fast-forwarded to d8b1c3b and the uv tool reinstalled (httpx now declared).
**Next:** your live checks (USER_TESTS, "The audit of 2026-12-10"); the items the audit left on purpose are listed at
the top of the archived audit.

**2026-12-16: D-107 built (not shipped):** at the compaction point CodeMitra asks to grow the context when a bigger one fits free memory; default stays 128K. 7 tests; full suite 1,955 green. Live session check today found E-271 (look-up answered without searching) and E-272/E-273 (musing and self-questions sent to the planner); fixed at the root (D-108, F-266/F-267), not shipped. Ornith-1.5 9B researched ([report](../reports/Ornith%201.5%209B%20model%20check.md)): user decided to keep qwen3.5:latest, no change.

**2026-12-16: D-109 code items C1-C6 built (committed; not shipped):** path rules
(`/rules`), debug journal, three-angle `/review`, fail-first for the chat's new tests, the "blocked" rule with `source`
on record rows, specbench milestones with criteria and process. 26 new tests (23 fail on the old code; 3 cover the new G2 loop). CI for the
pushed 5e5e44b is green (Linux, Windows, secrets). **Running:** G1 on Kaggle (bench home `C:/Users/prash/codemitra-bench/g1home`, log `logs/g1.log`; arm A self-checks off, then
arm B on; ~10 h). G2 (`bench/h2lite.py`, the lite loop you chose) runs on the laptop after G1: run together, free RAM fell to 1.7 GB.
While G1 runs, do not `/kaggle start` in your daily CodeMitra: it would replace the bench's notebook.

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
