# Posts (building in public)

One LinkedIn post per release. Draft here first; after posting, add the link and what people said (questions and
requests become candidates for "Ideas to test" in SCOPE.md).

## Template
1. Hook: one number or chart
2. What I tried (2-3 lines)
3. What happened, including what failed
4. One lesson other engineers can use
5. Link to the release + what's next
One image, ~200 words, no hype words.

## Index

| # | Release | Title | Status | Link | Notable feedback |
|---|---|---|---|---|---|
| 1 | v0.0 | Why coding agents break on your laptop | planned | - | - |
| 2 | v0.1 | Cutting the agent prompt from ~12K to ~3K tokens | planned | - | - |
| 3 | v0.2 | Same model, five agents: the table | planned | - | - |
| 4 | v0.3 | % solved on my GPU, and what the cloud cost for the rest | planned | - | - |
| 5 | v1.0 | Article: method, results, honest limits | planned | - | - |
| 6 | Stage 3 | My coding agent said "done" 12 times when it wasn't | draft | - | - |

## Drafts

### Stage 3 · draft (2026-11-24) · "My coding agent said 'done' 12 times when it wasn't"

My coding assistant, CodeMitra, runs on a 9B model. I gave it 23 tasks from written specs: features in 3 of my own
projects plus small coding tasks. Each one was judged by hidden checks it never sees. Twice each.

Score: 0.565 on both runs. That isn't the number that worried me.

Of the 37 times it said "built", 12 were wrong (32%).

The steps were right in every run: it wrote a test first, saw it fail, changed the code, ran the test again. So I
read the failures. In almost every one, its own test tried only the example in my request.
- I said "Feb 28 to Mar 1 should be 2 days". It tested exactly that. A whole leap year still came out as 365.
- I said "parse '₹1,234.50'". 'INR 2,50,000.25' came back as 0.0.

The test passed, the run stopped, and it said "done".

Lesson: "the tests pass" means only as much as the tests. A small model writes the narrowest test that passes.

The fix: before "done", it gets one extra round to test the inputs beyond the example. It also re-runs the checks
of tasks it finished earlier, because one feature broke an earlier one. The rerun is next. I'll post the new
number either way.

[link] · Next: the same 9B with a stock agent on a public benchmark.

Numbers: results/specbench/20261123-150739.jsonl, EVALS.md (Stage 3 baseline). Repeat 3 was not run (the laptop
ran out of memory); the two repeats agree exactly. Update the post with the rerun before posting.

### v0.8.0 · draft (2026-11-14) · "I pasted a game spec and my assistant asked me 'should I start?' six times"

I pasted a full game spec into CodeMitra, my coding assistant for small local models, and said "yes".
It answered "Should I create all the initial files now?". I said yes six more times. Same question, word for word.

What happened: before acting, the 9B model decides "talk or work?". It kept choosing "talk", and once its question
sat in the history, it copied it. The fix is not a better prompt: when the assistant offered work and you say yes,
the harness starts that work; a repeated answer is not accepted.

The next session (22 turns building the game) found six more faults: "fix it" stuck in read-only mode, another
project's tests reporting green, "fixed" when nothing changed. Each is now a test built from the real turn.

Lesson: my first fix passed 7 tests and never fired live, because real answers end in **bold** questions.
Build a fix's tests from the model's real output, then replay the session that found it.

Also new: the assistant reads your next message as feedback ("why don't you…" = it went wrong), so every turn is
labelled without asking. And it is called CodeMitra again.

v0.8.0: github.com/prashanth-ds-ml/codemitra · next: friends' sessions as the test set.
