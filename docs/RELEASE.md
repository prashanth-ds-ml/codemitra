# Every release

Run this list at the end of every milestone (moved here from the archived PLAN.md, 2026-12-10). Copy it into the
release issue.

- [ ] All automatable tests run and pass (in batches on this machine); fresh clone works
- [ ] Secret scan clean, versions pinned, no personal paths
- [ ] README results table matches `results/`
- [ ] CHANGELOG.md, git tag, GitHub release notes
- [ ] PROGRESS_LOG.md row, STATUS.md updated, this checklist ticked
- [ ] Release check shown to the user before anything is pushed or published
- [ ] Push as `prashanth-ds-ml` (GH_TOKEN for the command), then check CI with `gh run list`
- [ ] Ship to the daily install (`codemitra-stable`, ff-merge) only on the user's go, with CodeMitra closed
- [ ] LinkedIn post in POSTS.md: hook number → what I tried → what happened (incl. failures) → one lesson → link +
  what's next; one image, ~200 words, no hype words

## Repo rules
- README top says "building in public" and links the roadmap
- Every number reproducible with one command; every agent config published under `bench/configs/`
- `good first issue` label for benchmark tasks
- Docs: STATUS, PROGRESS_LOG, DECISIONS, EVALS, CASE_STUDY, USER_TESTS, ERROR_LOG, FIX_LOG, LESSONS

## What stays stable in 1.x

From 1.0.0 these do not change in a way that breaks you without a 2.0. Wording on screen, the look, the prompts, and
how well the model does may change in any release.
- **Commands:** `codemitra` (the chat), `codemitra setup`, `codemitra update`, `codemitra solve`, `codemitra kaggle
  start|stop|status`, `codemitra share`, `codemitra --version`, and the chat's slash commands in
  [docs/guide/USING.md](guide/USING.md). Other commands (`score`, `improve`, `coach`, `practice`, `trace`, `harness`,
  `cases`, `night`, `dashboard`, `report`) are for experiments and may change.
- **Config files:** `~/.config/codemitra/codemitra.toml` (your defaults) and `codemitra.toml` in a project; the keys
  that exist today keep their meaning.
- **Your files:** `~/.codemitra/` (settings, sessions, `me.md`), and `.codemitra/` in a project (`notes.md`,
  `memory.md`, `rules/`). The record format is read by every later 1.x.
- **Environment variables:** `CODEMITRA_HOME` (where CodeMitra keeps its things), `CODEMITRA_NO_UPDATE_CHECK`,
  `CODEMITRA_LOOP_EXTRAS`, and Ollama's own `OLLAMA_HOST`.
- **Install and update:** a git clone with `setup.ps1` / `setup.sh`; `codemitra update` pulls the newest code.

## How the update check sees a release

`codemitra` asks GitHub once a day for the newest releases (`app/update.py`). It takes the most recently created
release that is not a draft, and compares its tag (`v1.0.0` → 1.0.0) with the version in `pyproject.toml`.
- A normal (not pre-release) `v1.0.0` release is seen. Checked 2026-12-17 by reading the code and its tests.
- **Pre-releases are not ignored:** they count, on purpose, because every release so far was one. After 1.0, a
  pre-release such as `v1.1.0-rc1` would be shown as "v1.1.0-rc1 is out" to everyone. Publish only normal releases,
  or change this rule first.
- **Order matters:** it takes the release created last. If 0.9.0 is published after 1.0.0, users see 0.9.0 as the
  newest. Publish them in version order.
- Before tagging, rename `## [Unreleased] (draft for the next release)` in CHANGELOG to `## [x.y.z] - date · title`:
  `codemitra update` shows the CHANGELOG sections newer than the user's version, and it skips "Unreleased".

## GitHub release notes for 1.0.0

> **CodeMitra v1.0.0: a coding assistant for small local models, with honest numbers**
>
> CodeMitra is a coding assistant in your terminal that runs on small local models through Ollama, or on a free
> Kaggle GPU. It reads your code, changes files when you approve, runs your tests and fixes what fails.
>
> **What is new since v0.8.9:** a new engine on LangChain and LangGraph; project memory, so "let's continue" works;
> fixed flows for fixing a failing test, running your app and undoing a change; path rules, a debug journal and a
> three-way `/review`; secrets kept out of logs and remote calls; a calmer terminal (your input line stays at the bottom, ✓ and ✗, one line per build step); and many fixes from a full audit. Full list:
> [CHANGELOG](CHANGELOG.md).
>
> **How good is it?** Measured on the code of 2026-12-16/17, not yet on 1.0.0 itself: on its own 23-task benchmark, with qwen3.5 9B, it passes about half the builds (0.49-0.51,
> 95% interval about 0.32-0.67), and about 1 in 4 of its "done" claims is wrong. These are the tasks it was tuned
> on. Details: [Results](README.md#results) and [Limitations](README.md#limitations).
>
> **Upgrading from 0.8.x:** run `codemitra update`, then start `codemitra`: it installs what is missing by itself
> (ignore the reinstall command the old version prints). Your settings and sessions stay.
