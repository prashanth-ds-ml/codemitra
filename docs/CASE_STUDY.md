# Case study: CodeMitra

One page for outside readers (recruiters, clients, engineers). Written at M4 (v1.0); updated only when results change
materially. Details live in [PROGRESS_LOG.md](PROGRESS_LOG.md) and [EVALS.md](EVALS.md).

> **DRAFT - to be rewritten in the author's voice.** Claude drafted this from EVALS, DECISIONS and the sprint log
> below (2026-12-17). Every number here is in [EVALS.md](EVALS.md).

## Problem
Coding agents like Claude Code, Codex and OpenCode can talk to local models, but they are built for frontier models.
Their fixed prompt alone is 2.7K-12.2K tokens before any code is read (measured, EVALS M0), they offer many tools,
and they expect strict tool-call formats. On a 4-9B model running on an 8 GB laptop GPU they often break: broken tool
calls, loops, and "done" when nothing works. The user is me: I wanted a coding partner for my own projects that runs
on my own machine, with no API key and no subscription.

## Approach
- **Built for a small model:** a small prompt, few tools, tolerant parsing of tool calls a small model writes as
  text, a loop guard, and a step budget the model can see.
- **A finish gate:** "done" is accepted only when the checks pass. Your tests decide, not the model's word.
- **Standard parts where they exist:** the loop is LangChain's `create_agent` on LangGraph; CodeMitra adds only what
  no component does, as its own middleware (finish gate, text tool calls, loop guard, local records).
- **Local first:** the laptop GPU through Ollama, or a free Kaggle GPU when the laptop is too small.
- **An honest benchmark:** 23 tasks from written specs, judged by hidden tests the agent never sees (hashed in the
  repo), 3 repeats, false "done" counted on every run.

**Constraints:** one person, an 8 GB GPU and 24 GB of RAM, a free Kaggle GPU with weekly hours, one model loaded at
a time. **Key decisions:** build for small models instead of adapting a frontier agent (D-001); move to LangChain and
LangGraph instead of a home-made loop (D-086, D-090); hidden, hashed tests decide pass or fail; learning from use
only when the user starts it, from signals the user reviewed (D-098); a closed v1.0 list instead of an open plan
(D-110).

## Results
On its own benchmark with qwen3.5 9B, CodeMitra passes about half the builds: **0.49 and 0.51** in two setups
(95% interval about 0.32-0.67), and **about 1 in 4 "done" claims is wrong** (10 of 41 and 10 of 43). A task passes
at least once in 3 tries 65-70% of the time, and every time 30-35%. A median build takes about 3 minutes and 64-74K
tokens. These are the tasks the harness was tuned on, not a held-out test.

**Null results, reported as they came:**
- Two extra self-checks before "done" (re-reading the request, reviewing its own diff) made no measurable difference:
  one build apart out of 69, better on 5 tasks and worse on 4.
- The project's own bar for this stage (a score of 0.7, stable, false "done" near 0) was never met. Its own rule says
  a 9B model near 0.5 means the model is the limit.
- A self-tuning experiment (G2) stopped at 2 of 23 builds when the laptop ran out of memory; it is parked.
- There is no measured gain from "learning from use" yet, so the README no longer claims it.

## What did not work
- **The model's own tests:** most false "done" claims come from tests the model wrote that miss the real case
  (E-201, still open).
- **Rolling back too far:** when a build hit its step limit, it rolled back to the start, even when it had passed
  every test on the way.
- **Spreadsheet edits:** unattended builds have no tool to run a script, so editing an `.xlsx` was 0 of 6 on three
  tasks (E-284).
- **One unfair benchmark task:** a check of all 23 tasks found one that asks less than its hidden test checks
  (E-282); it accounts for 6 of the 20 false "done" claims.
- **The laptop as a lab:** long runs on 8 GB of GPU beside daily apps got killed for memory; Kaggle's queue was slow.

## Lessons
1. **On a small model, the checks outside the model do the work.** Tests, tool output and the user's "no" help; asking
   the model to check itself helped little.
2. **Count false "done" on every run.** It is the number that tells you whether you can trust the tool.
3. **Check the benchmark, not only the agent.** A do-nothing run must score 0, every task needs a known good answer,
   and tasks that always fail need reading by hand.
4. **With 23 tasks, a difference of one or two builds is noise.** Report intervals, not single numbers.
5. **Write the finish line down.** An open plan kept growing; a closed list of 12 items made the release possible.

## What's next
After v1.0: maintenance only, root fixes from daily use. If one thing is picked up again, it is keeping the best
passing point instead of rolling back to the start, or a larger model (Gemma 12B) to test "the model is the limit".

**How AI was used:** the code and docs were written with Claude Code as a pair programmer; the decisions, the daily
use and the live checks are mine. (Author: confirm or rewrite this line.)

## Sprint log

### 2026-12-24 · 1.0.0 and 1.0.1 (D-116 to D-120)
- **Trigger:** the user wanted the input line at the bottom of the window, always; then a friend's update from v0.8.9
  ended in "No module named 'langchain'" and "Access is denied".
- **What worked:** driving the real chat in a real Windows console with key presses; repeating the friend's exact path
  on a v0.8.9 copy with one CodeMitra open, which gave the same two errors, and then passed.
- **What did not:** the resize check looked only at the box, so the text left in the middle was missed (E-346). Going to
  the bottom at the start left a hole under the command (D-120). A grey block behind every question had been there since
  v0.1; the first screenshot in colour showed it (E-348).
- **Built:** updates that install their own packages, ✓ and ✗, one line per build step. Released before the W9 benchmark
  at the user's word (D-119); the README says so.

### 2026-12-22 · the v1.0 review (D-112)
- **Trigger:** "lets do a detailed review and lets plan to complete this version 1": the workflows were built, shipped and green, and had not been used once.
- **What it found:** 28 bugs that 2,124 passing tests had missed. The clearest: every piece of the "work on a branch" design was built and tested, but the chat called the step runner with git off, so no plan ever got a branch. Others needed the user's own state to show: unsaved edits, staged files, a `.env`, Ctrl+C in the middle.
- **What worked:** reading the code against the agreed design, then reproducing each suspicion in a throwaway repo before calling it a bug; one helper on its own branch with its own files; new tests run on the old code first, to see them fail.
- **What did not:** two test launches with broken file splitting ran the whole suite in one piece, and one shared a temp folder with another run, so its errors meant nothing and it was thrown away.
- **Lesson:** L-083: a promise in the design gets a test through the real entry point.

### 2026-12-18 · the five workflows built (D-111)
- **Trigger:** "i need workflows as a part of version 1 release": the design agreed item by item that day became v1.0 scope.
- **What worked:** most of each workflow already existed (the debug and fix flows, the step runner, `/try`, the learning round), so each was built as fixed steps around working code; the shared parts (run log, handoff note) came first, so every later workflow started and ended the same way. Three helper agents built the parts that touch the least shared code on their own branches; each merged cleanly.
- **What did not:** chat tests that used `/do` to mean "skip planning" broke when `/do` became auto-approved Change, and one Fix question read stdin under test; both were fixed in the tests or by asking through the chat's menu.
- **Built:** `runlog`, `handoff_note`, `fix_workflow`, `fix_memory`, `workbranch`, `change`, `router`, `run_new`, `libs`, `improve_summary`, `improve_rounds`; E-283 and E-284 closed; about 100 new tests.

### 2026-12-17 · v1.0 prep (D-110)
- **Trigger:** "when can we call codemitra complete": research set a closed finish line of 12 items.
- **What worked:** checking the benchmark itself (do nothing = 0, a known good answer per task, the always-failing tasks read by hand) found one unfair task behind 6 of 20 false "done" claims.
- **What did not:** the spreadsheet tasks measure a tool gap (no way to run a script in `solve`) more than the model.
- **Built:** README results and limitations, `bench/report_g1.py`, SECURITY / CONTRIBUTING, path clean-up, drafts for the changelog, release notes, this case study and the post.

### 2026-12-17 · G1 measured, G2 started (D-109)
- **Trigger:** "lets complete what are pending and what are partially built": the two GPU items G1 and G2.
- **What worked:** running G1's two arms side by side on one Kaggle notebook (same model, queued requests); a 69-build run per arm said clearly that the self-checks change little (0.493 vs 0.507) and pointed at what does: false done, rolling back past a passing version, the model writing its own input files, and three CodeMitra bugs.
- **What did not:** the laptop. G2 at 128K needs 7-8 GB of RAM beside the user's other apps, and Claude Code's low-memory guard killed it twice; Kaggle's queue held the notebook 45+ min. Claude also misread several interim counts during G1 and corrected them to the user.
- **Built:** E-276 fix, Kaggle remote and pause/resume for the G2 loop; G1 in EVALS; E-277..E-280 logged open.

### 2026-12-16 · the parked reference items, built (D-109)
- **Trigger:** "lets complete what are pending and what are partially built": 9 of 54 reference items were parked on triggers by D-104.
- **What worked:** putting each item in the one place every path goes through: path rules in `loop.run_tool` (chat and solve share it), the debug journal beside the fix flow's existing "earlier attempts", fail-first on the undo journal the chat already keeps, the blocked rule as one more finish-gate check, `source` derived from the row kind (no caller changed).
- **What did not:** two of Claude's first tests were wrong, not the code: an `edit_file` without a read first (refused, as it should be), and a test that passed without the per-turn reset. Both were fixed so that each new test fails on the old code (23 of 23; plus 3 for the G2 loop).
- **Built:** C1-C6 (`rules.py`, `debug_journal.py`, three-angle reviewer, `fail_first.py`, the blocked gate and `source`, specbench milestones with criteria and process). G1 and G2 wait for GPU time.

### 2026-12-16 · root fixes from a live session (D-108)
- **Trigger:** Claude read the user's session of the day: a musing was planned and built, a question about CodeMitra went to the planner, and a look-up answered from memory while saying "I searched". The user: "we should not patch these fixes, we need to fix these at root level".
- **What worked:** asking where each decision is made. The router sized messages and never asked whether the user had asked for anything; the look-up phase asked the model to search instead of searching. Two decisions changed, and no phrase pattern was added.
- **What did not:** the history: six phrase patterns and three "please search" notes, each fixing one sentence.
- **Built:** `intent.instructs` (mood before size), a yes-to-the-offer path that plans with the talk, `ChatSession._search_first`; 9 regression tests from the live messages, 8 of them fail on the old code.

### 2026-12-16 · ask before growing the context (D-107)
- **Trigger:** "i want codemitra to ... scale the context size to max based on the space available", then "keep the default to 128k ... if we can scale ... we ask the user".
- **What worked:** most of it was already there (E-221 fits the context to free memory at start); the new part is one question at the compaction point, reusing that fit check.
- **What did not:** the user's own /context 128k had switched the start-up fit off, so the feature looked missing. And Claude ran the full suite during the user's live session: free RAM fell to 2.3 GB and a planned build paused before T3 (now a rule: check for a running CodeMitra first).
- **Built:** `_offer_bigger_context`, a session-only grown size kept across role switches, 7 tests; suite 1,955 green.

### 2026-12-10 · a full audit, then all five batches (E-226..E-270)
- **Trigger:** "do a proper audit across all the docs and code, each and every file; I think we can polish the terminal", then "plan and complete all the batches with proper tests and use 1 helper agent".
- **What worked:** five read-only reviewers split the repo; their ~230 findings were checked against the code before anything changed, and grouped by risk (broken and security first, then the terminal, the records, the docs, dead code). Each fix got a test that fails without it. One helper agent took the self-contained `app/core` items (13 fixes, 8 commits) in its own worktree while I did the terminal and the docs, and its branch merged with no conflict.
- **What did not:** CI had been red since the 8 Dec pushes and nobody looked (now a rule: check CI after every push). The first helper stopped on a rate limit with work uncommitted. Unifying the claim rules changed a turn's flow, not only a verdict (the finish gate now also catches "Fixed" after failing tests); one test had to be rewritten to the new, stricter behaviour. A test command without file names ran the whole suite on this low-RAM machine and looked like a hang.
- **Built:** 42 fixes with tests, about 1,300 lines of dead code removed, STATUS from 559 lines to 38, 15 finished or parked docs archived with their links fixed.

### 2026-12-09 · main.py split by a script, and the reference items recounted (D-104 D2, D-105)
- **Trigger:** "go ahead with D2 and the two small fixes", "check the implementation of ideas we adopted from references", then "plan to complete the Qwen Code partly built ones if they are useful".
- **What worked:** a small AST script moved each command group out of `main.py` and wrote every name `main` still owns as `M.name`, so the tests' patches on `app.main` kept working; only 24 patches had to point at the new modules. Four steps, each checked by the 614 tests that touch `main`, none failed. A read-only audit recounted the 54 reference items: 43 built, up from 21.
- **What did not:** the audit found one item counted as done that was not (Qwen Q7, a model-side "prove it" audit), and the old table had miscounted Mingbird (17 rows where its list had 18). My first plan for Q10 said a fail-first check targets E-201; it would not have caught it (the wrong tests failed on the stub too), so Q10 is parked with the right reason. Step 5 of D2 turned out to be a rewrite of the chat loop, not a move, so it is parked.
- **Built:** `app/commands/` (7 modules, `main.py` 5,373 -> 3,013 lines); the build flow's Verified lines; E-223 (an XML "1.50" stays text); Q6's verified-vs-assumed sentence.

### 2026-12-08 · one final plan, and phases A-C built in an evening (D-104)
- **Trigger:** "check all the plans ... this will be our final plan"; then A to D.
- **What worked:** three read-only audits in parallel (core plans, 17 other plans, errors and gaps) checked every open item against the code; one rule (serves the goal or keeps the code safe) turned ~25 documents into four phases and a parked list with triggers. Helper agents in their own worktrees built B1-B4 at the same time.
- **What did not:** two worktrees started from a commit four decisions old, so their code was tested against old code (E-224); the full suite on main caught it. C's first trigger words loaded "About you" for "hi mitra" and "what about you"; the old phased tests caught both. The leftover modules D1 meant to delete are still in use.
- **Built:** finish-gate checks for named files, an honest end line, schema-based argument fixes, shell-command undo, per-message notes (~410 tokens off each phased call), 3 dead functions out.

### 2026-12-08 · defaults from others' evidence, not a 3-hour run (D-103)
- **Trigger:** before spending ~3 h of GPU on loop vs flow, the user asked what others had already measured.
- **What worked:** splitting the run into its questions showed most were answered elsewhere (Agentless vs agents on
  the same 32B, SWE-agent's and JetBrains' masking results, little-coder's retry). Only "our flow vs our loop at 9B"
  stays open, so the run waits for daily use to show the flow failing. Every reason and the revisit triggers are in
  ROADMAP D-103, so the choice can be re-opened from evidence, not memory.
- **What did not:** no one has measured a diff review before "done" or a checklist at this size; those stay off on
  indirect evidence (self-checks are weak at 9B), which is the weakest part of the decision.
- **Built:** fix flow first in `solve` (`--loop` skips it); last 5 outputs, repeat-read note and capsule always on;
  9 tests (`tests/test_d103.py`).

### 2026-12-08 · the reference items finished (D-102)
- **Trigger:** the user asked whether the best parts of deepseek-harness and the other references were taken and
  fully built; then "complete all the partly built ones, plan first and implement".
- **What worked:** checking each reference item against the code (not the docs) gave a clear list: 22 items built
  in part, and one doc claim that was wrong (FLOWS_AND_TOOLS said plan-named files were checked; they were not).
  Running the full suite in batches of 15 files, one process each, finished with ~6 GB free (last time one process
  ran out of memory at 28%).
- **What did not:** the solve finish gate's re-read fired on every plan task (each has 3+ lines), which the plan
  runner's tests caught; it is now for direct requests only. A heredoc in the Bash tool again turned an escaped
  newline into a real one (L: write edit scripts with the Write tool, as the memory says).
- **Built:** P1-P16 with 28 tests (`tests/test_d102.py`); P17 found the chat prompt's two knowledge blocks, to move
  into skills with a live check.

### 2026-12-05 to 12-06 · fixed flows for everyday asks, then every known gap at its root
- **Trigger:** the user asked for intent detection with fixed flows, GitHub push/pull, and then "investigate all
  the gaps at root level and fix all of them 1 by 1".
- **What worked:** writing FLOWS_AND_TOOLS.md (every path as built) surfaced 9 gaps; checking each against the
  user's real projects (mitra-try) instead of toy cases found the real faults: `/try` missed 4 of 6 apps, and the
  page check found a real bug in calculator.html on its first run.
- **What did not:** the first page check called a canvas game "blank" (no text); only looking at the screenshot
  caught it (now: blank = no text and one colour). A heredoc again collapsed a doubled backslash in an edit script. The full
  suite was stopped at 28% by low memory, so this work is not yet shipped.
- **Built:** GitHub as the user's account (D-099), the debug flow and quick commands (D-100), MCP tools removed
  from the model (D-101), E-216..E-222 (see STATUS).

### 2026-11-12 to 11-14 · from a yes-loop to a one-command friends release (v0.8.0, v0.8.1)
- **Trigger:** the user pasted a game PRD; CodeMitra answered "Should I create all the initial files now?" and the
  user said yes six times: the same question, word for word (E-125). The next 22-turn session found six trust
  faults (E-126): "fix it" stuck in a read-only phase (5 turns of "apply it manually"), another project's tests
  reporting green, false "fixed" / "running successfully", drift to the wrong project, a 524 reported as "Kaggle
  ended".
- **What worked:** reading the user's real records turn by turn; tests built from the real turns (44 for E-126);
  replaying the real conversation, which reproduced the bug where a clean test case could not (old logic started work
  1 of 3 times); replaying the new claim check over the 22 live answers (12 caught).
- **What did not:** E-125's first fix passed 7 tests and never fired live: real answers end in **bold** questions
  and add a line after them (L-049). A blanket rename rule missed `Mitra` after `
`; heredoc and sed edits mangled
  backslashes again (use Edit). A stale `~/.codemitra` from July nearly replaced the real 322 MB home in the
  rename (caught, moved aside).
- **Built:** feedback on every turn from the next message + one key (D-079: 11 unhappy + 13 happy labelled on 169
  old turns with no action); the rename back to CodeMitra (D-080, folders moved with nothing lost); shared sessions,
  light and scrubbed, to a private logs repo (D-081: 0 leaks on all 27 real sessions); one-command setup (D-083,
  end-to-end on a fresh Windows clone).
- **Direction set by the user (D-082):** CodeMitra must learn by itself first; a frontier coach comes in only when it
  is measurably stuck, and then only guides.

### 2026-11-18 to 11-21 · Stage 1 and 2: logs, specs, one finish gate, an honest unattended build
- **Trigger:** the user asked for "proper spec driven development" and traces that answer every question.
- **What worked:** a live check after every step, on the 9B, with the failure traced to its cause in the records
  before any fix; each run found one CodeMitra gap and the next run showed whether its fix held (4 runs for the done
  line). Mingbird's finish gate and loop ladder ported with credit.
- **What did not:** run 2 met every criterion and still broke an existing function the task only had to call; the
  checks and gates were all green. Only reading the diff found it (L-062). My first scope rule would have let that
  exact case through (the task text named the function); the live case became the test.
- **Built:** `codemitra trace`, specs with fail-first criteria, one finish gate (now with `outside_task`), the loop
  guard, the evidence report, `codemitra status`.
