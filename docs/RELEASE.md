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
