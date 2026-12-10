# Status

Current state only; the history of this file is at the end of [PROGRESS_LOG.md](PROGRESS_LOG.md). The plan is
[ROADMAP.md](ROADMAP.md), "Final plan (D-104)"; the release list is [RELEASE.md](RELEASE.md).

**2026-12-10: the full audit ([AUDIT_2026-12-10.md](AUDIT_2026-12-10.md)), batches 1-5 in progress.** Batch 1
(broken + security: E-227..E-235, CI green again after E-227), Batch 2 (terminal: E-236..E-247 and polish), Batch 4
(docs: this file, the archive, CLAUDE.md) are committed on main; Batch 3 (records) and Batch 5 (dead code) follow.
E-225 (a Kaggle run stuck in the queue blocked every start) is fixed and shipped.
**Not pushed, not shipped:** everything after 9bdafa1 (codemitra-stable is at 9bdafa1). Push on the user's word;
ship with CodeMitra closed.
**Next:** finish batches 3 and 5, the full suite in batches, then the release check (RELEASE.md).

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
  `bench/model_screen.py`, `bench/ollama_server.py`.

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
