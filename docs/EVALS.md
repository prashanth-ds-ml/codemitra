# Evals

Method and every result, whatever it shows. Raw results live in `results/` and are rerun with one command
(`codemitra score` and `bench/run.py`). Each result section names the git commit, models, agent configs and machine state.

**Baseline (D-091, 2026-11-30):** the LangChain / LangGraph engine with qwen3.5:latest for every role is the only
baseline. Every result below dated before 2026-11-30 ran on the classic loop (and, for roles, the D-051 models): kept
as history, not compared against. The next spec benchmark, Polyglot and personal runs set the baseline numbers.

## 256K context on the laptop, loaded directly in Ollama (2026-12-24, Ollama 0.40.25, flash attention + q8_0 KV, one run each)

| Model | Loaded | On the GPU | Free RAM before / after / lowest | Writes (short prompt) | Long prompt: read, then written |
|---|---|---|---|---|---|
| qwen3.5:4b | 9.9 GB in 17 s | 5.2 GB (52%) | 8.5 / 3.8 / 3.5 GB | 15.1 tok/s | 24,943 tokens at 1,373 tok/s, 11.2 tok/s |
| qwen3.5:latest (9B) | 12.1 GB in 19 s | 5.2 GB (43%) | 9.2 / 2.2 / 1.8 GB | 9.0 tok/s | 12,327 tokens at 852 tok/s, 8.4 tok/s |

The 9B again the same day, after BlueStacks was removed: free RAM 9.9 / 2.9 / 2.5 GB, 8.8 and 8.1 tok/s.
Both found a code hidden a third of the way into the long prompt. Not tested: a prompt near 256K tokens, and quality at that length.

## Method
- **Benchmark v0 (2026-10-24):** `bench/base` is a small FastAPI shop (`shop/`) on a fake internal payments SDK
  (`paysdk/`: integer paise, `Result` type, idempotency keys, raised rate limits, cursor pagination, a deprecated
  method). Each task in `bench/tasks/` is a ticket-style prompt plus exact find/replace "breaks" applied to the correct
  base: 7 planted bugs and 3 removed features. The agent's workspace = base + breaks + one visible repro test.
- **Grading:** in a separate copy of the workspace, the hidden tests (edge cases the prompt implies but the visible test
  does not check) are added and the whole suite runs. Pass = every test passes and no protected test file (base tests,
  visible tests) changed; hashes come from the task source, never the workspace. Hidden tests are never in the
  workspace. A pytest exit code other than 0/1 is recorded as an infra error, not an agent failure.
- **Validity:** `python bench/bench.py validate` proves, for every task, that the start state fails and the reference
  solution (the base code) passes; `tests/test_bench.py` runs it in CI with tamper and isolation checks.
- **Split:** tune = T01 T03 T05 T07 T09; held-out = T02 T04 T06 T08 T10. No fix is shared across the halves
  (e.g. the two charge-list bugs were merged into one held-out task). Tuning uses only the tune half.

| Task | Split | Kind | Trap it tests |
|---|---|---|---|
| T01 | tune | bug | float rupees lose paise; fix must use `Money.from_rupees` (hidden test rejects 3 decimals) |
| T02 | heldout | bug | stops after the first page; must follow `next_cursor` |
| T03 | tune | bug | `Result` used without checking `.ok`; must map the SDK error code to 409 |
| T04 | heldout | bug | no retry on raised `RateLimited`; must wait `retry_after`, 4 attempts max |
| T05 | tune | bug | idempotency key changes per attempt; must be stable per order |
| T06 | heldout | feature | new endpoint with exact response shape, 404 and unpaid cases |
| T07 | tune | bug | `CurrencyMismatch` uncaught; 422 and the order must not be saved |
| T08 | heldout | bug | double pay; 409 without calling the provider |
| T09 | tune | feature | order limit with an inclusive boundary |
| T10 | heldout | feature | refund the rest, including "nothing left" |

- **Agents compared and their configs:** `bench/configs/`
- **Models:** exact Ollama tags and quantisation
- **Machine:** GPU, VRAM, power cap, RAM, Ollama version, context length
- **Metrics:** pass rate, fixed prompt tokens, broken tool calls, turns, wall time; from M3: frontier tokens, ₹, GPU Wh
- **Rules:** same tasks, same model, same context and timeout for every agent; runs repeated N times; failures kept

## Benchmark check for v1.0, 2026-12-17 (no GPU; code on branch v1-prep)

**What was checked**, for each of the 23 spec benchmark tasks (ABC checklist: a do-nothing run scores 0, a known good
answer passes, tasks that always fail are read by hand):
- **Do nothing scores 0:** the 7 project tasks with `python -m bench.specbench selftest` ("selftest ok"); the 16 skill
  tasks with a small script that sets up each task and runs its hidden check on the untouched files (all 16 fail).
- **Solvable:** the 7 project tasks have a reference solution in `bench/specs/reference/`, and the selftest shows it
  passes the hidden check with the project's own tests still green. The 16 skill tasks have a correct answer in
  `tests/test_builtin_skills_v090.py` (40 passed today); each test proves the hidden check fails the starting files
  and passes the correct one.
- **Hidden checks unchanged:** `hash_problems()` is empty (every hidden check matches `bench/specs/hidden.sha256`).
- **Always failing in G1** (0 of 6 builds over both arms): read the task, its hidden check and the failed builds'
  records.

| Task | Do nothing = 0? | Solvable? (how proven) | G1 | Verdict |
|---|---|---|---|---|
| trip-summary | yes | yes (reference, selftest) | 0/6 | fair; agent weakness: 3-task feature, the `summary` command (T3) never added; once a dict where the project uses tuples |
| trip-validate | yes | yes (reference) | 4/6 | fair |
| trip-shares | yes | yes (reference) | 3/6 | fair |
| neon-scores | yes | yes (reference) | 1/6 | fair |
| neon-reachable | yes | yes (reference) | 2/6 | fair |
| brick-stats | yes | yes (reference) | 4/6 | fair |
| brick-levels | yes | yes (reference) | 4/6 | fair |
| skill-greet-cli, stats-empty, csv-total | yes | yes (test reference) | 17/18 | fair |
| **skill-price-parser** | yes | yes (test reference) | 0/6, all 6 false "done" | **broken: the task asks only that the 3 given tests pass; the hidden check also needs 3 inputs the task never names (`INR 2,50,000.25`, `Rs.0.75`, `' ₹ 12,345 '`). E-282** |
| skill-discount, slugify, stack | yes | yes (good tests catch all 3 planted bugs) | 16/18 | fair |
| skill-cart-coupon, config-keyerror | yes | yes (test fix) | 12/12 | fair |
| skill-leap-days | yes | yes (test fix) | 1/6 | fair; agent weakness (stuck at the step limit, then rolled back) |
| **skill-expenses** | yes | yes (test reference) | 0/6 | fair; agent weakness: amounts kept as text (`'1,250.50'`), or the SUM on the wrong column. The task asks for a SUM, which needs numbers |
| skill-marks | yes | yes (test reference) | 1/6 | fair; harder because of E-284 |
| **skill-inventory-value** | yes | yes (test reference) | 0/6 | fair check; the Value column never added (workbook unchanged in 5 of 6 builds, the sixth overwrote a header). **Tool gap (E-284)** |
| skill-design-shop | yes | yes (test reference) | 4/6 | fair (passing builds ran a script through `run_tests`) |
| **skill-add-rows** | yes | yes (test reference) | 0/6 | fair, a bit strict: the Total row must stay last and its formula must be `=SUM(C2:Cn)` (a working `=SUM(C2:C7)+C9+C10` would fail; no G1 build failed for that reason). Rows added below the Total, or the workbook not changed. **Tool gap (E-284)** |
| **skill-delete-rows** | yes | yes (test reference) | 0/6 | fair check; no row deleted in 6 of 6 builds. **Tool gap (E-284)** |

**Verdict:** 22 of 23 tasks are fair. **One task is broken: `skill-price-parser` (E-282).** It caused 6 of G1's 20
false "done" claims. Without it, false "done" would be 7 of 38 claims (A) and 7 of 40 (B), about 0.18 instead of
0.24, and pass@1 0.515 (A) and 0.530 (B). The headline numbers below keep it, because that is what ran. Fixing the
task means changing its text (the hidden check can stay), which is a new benchmark version; a rerun of that one
task needs the user's OK for Kaggle time.

**Also found:** the four spreadsheet edit tasks are fair, but `solve` has no tool to run a script and `read_file`
shows an `.xlsx` as bytes (E-284). So the spreadsheet scores say more about the tool set than about the model. And
the run records hide the key name in a `KeyError` (E-283), which made the records harder to read.

## G1 numbers with intervals (2026-12-17, `python -m bench.report_g1 results/specbench/20261216-142226.jsonl results/specbench/20261216-151007.jsonl`)

The same G1 rows as the section below, counted the same way, with intervals added. The "tasks resampled" interval
picks the 23 tasks again at random (10,000 times, seed 7), each with all its repeats, because the 3 builds of one task
are not independent. It is the honest one; the Wilson interval treats all 69 builds as independent.

| | A: self-checks off | B: self-checks on |
|---|---|---|
| Tasks x repeats (builds) | 23 x 3 (69) | 23 x 3 (69) |
| pass@1 (builds passed) | 0.493 (34 of 69) | 0.507 (35 of 69) |
| 95% Wilson interval | 38%-61% | 39%-62% |
| 95% interval, tasks resampled | 32%-65% | 33%-67% |
| pass@3 (task passed at least once) | 0.652 | 0.696 |
| pass^3 (task passed every time) | 0.304 | 0.348 |
| False "done" (of its done claims) | 10 of 41 (0.244; 14%-39%) | 10 of 43 (0.233; 13%-38%) |
| Median time per build | 3.0 min | 3.1 min |
| Median tokens per build | 74K | 64K |

Task by task (23 tasks, passes out of 3): B better on 5, A better on 4, the same on 14; sign test p = 1.00.
**Reading: the two arms are within noise.** The intervals are about ±12 (Wilson) to ±17 (tasks resampled) points wide: 23 tasks
cannot show a difference of a few points.

## D-109 G2: the lite tuning loop, base round started (2026-12-17 09:23-10:10, laptop RTX 5050, qwen3.5:latest at 128K, code a24f8b5, `python -m bench.h2lite run --home-base <home>/codemitra-bench/g2k --rounds 2`) - stopped at 2 of 23

Not a result yet: the base round stopped after 2 builds, both kept in `results/h2lite/20261217-092342.jsonl`.

| # | Item | Result | Time | Detail |
|---|---|---|---|---|
| 1 | trip-summary | fail | 1315 s | tasks 2/3, no done claimed (honest fail); hidden check: `No such option: --out` |
| 2 | trip-validate | pass | 563 s | tasks 2/2, done claimed and right, milestones 1.0, 126K tokens |

Why it stopped: Kaggle's queue held the notebook 45+ min, so on the user's word G2 moved to the laptop. There the model takes 7-8 GB of RAM at 128K beside ~14 GB of other apps; free RAM fell to 2-3 GB and Claude Code's low-memory guard killed the run in build 3 (neon-scores; its orphan build was stopped by hand, not scored). The first local start (2026-12-17 02:43) was killed the same way before any build. E-277 made each build wait for RAM the idle model held.

**Parked 2026-12-17 (user's call):** G2 is an experiment (can CodeMitra tune its own rules?); daily use does not depend on it. Pick it up when self-learning from use is the goal, on Kaggle so the laptop stays free.

Resume: `python -m bench.h2lite run --home-base <home>/codemitra-bench/g2k --rounds 2 --resume results/h2lite/20261217-092342.jsonl` (keeps both builds). Options open with the user: Claude Code started with `CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP=1`, closing other apps, 32K context for all G2 arms, or Kaggle again.

## D-109 G1: the self-checks before "done", off vs on, spec benchmark 23 items x 3 repeats (2026-12-16/17, Kaggle T4, qwen3.5:latest 9.7B at 256K, code a296aa7..3204737 (D-109 + E-275), `python -m bench.specbench run --home <scratch> --repeats 3`, arm A `CODEMITRA_LOOP_EXTRAS=0`, arm B `CODEMITRA_LOOP_EXTRAS=1`)
**What the arms differ in:** `CODEMITRA_LOOP_EXTRAS` turns on both self-checks together: the long request shown
again once (Mingbird check 7) and the model's own diff shown once to review before done (D-097). Everything else
is the same: model, context, step limits, finish gate.

**How it ran:** arm A round 1 ran alone; it stopped once on a network loss on the laptop (E-275, fixed; 2 builds
cut off by the network were built again, not scored as fails) and once when Claude Code stopped the shell for low
memory. After the restart the arms ran side by side on one notebook (arm A rounds 2-3, arm B rounds 1-2), then
arm B alone (round 3). The server answers one request at a time (`OLLAMA_NUM_PARALLEL=1`), so sharing changed speed,
not what the model saw; no build timed out.

**Result** (`results/specbench/20261216-142226.jsonl` arm A, `results/specbench/20261216-151007.jsonl` arm B):

| | Arm A: self-checks off | Arm B: self-checks on |
|---|---|---|
| Score (69 builds) | 0.493 (34 pass) | **0.507** (35 pass) |
| By repeat | 0.609 / 0.522 / 0.348 | 0.478 / 0.609 / 0.435 |
| Spread, stable | 0.261, no | 0.174, no |
| Learn · held-out | 0.476 · 0.519 | 0.524 · 0.481 |
| Projects · skills | 0.476 · 0.5 | 0.381 · 0.562 |
| pass@3 · pass^3 | 0.652 · 0.304 | **0.696 · 0.348** |
| False "done" | 10 of 41 claims (0.244) | 10 of 43 claims (0.233) |
| Milestones · weighted | 0.749 · 0.639 | **0.787 · 0.667** |
| Process | 0.976 | 0.952 |
| Time · tokens | 4.5 h · 5.3M | 4.7 h · 5.6M |
| Done line (>= 0.7, stable, false done ~0) | not met | not met |

**Reading:** arm B is ahead on every summary number but by one build of 69 (35 vs 34), inside the spread between
repeats of either arm (0.17-0.26). The self-checks cost about 6% more tokens. They did not lower false "done":
- `skill-price-parser`: false done in 6 of 6 builds (both arms). The hidden input has a currency word (`INR 2,50,000`);
  the model's own tests never had one, and "tests of other inputs" did not make it think of one.
- `trip-validate` arm B r2: the diff review ran twice, the diff showed the existing totals now rounded to 2 decimals,
  and the model let it through both times (arm A r3 made the same change).
- Other false dones: a value returned as text instead of numbers (`skill-expenses`, both arms), a set where the spec
  says a list (`neon-reachable` A r3), tests that missed 1 of 3 planted broken versions (`skill-discount` A r3),
  totals broken in existing code (`trip-shares` A r3), an existing project test left failing (`trip-shares` B r3).

**Compared with the Stage 3 rerun (0.604, 2026-11-24/25, same benchmark):** both arms score about 0.1 lower. Not
investigated yet: the code has changed a lot since (D-097..D-109), and per-repeat spread is large.

**What the failed builds show** (from the run records, both arms; candidates, not decisions):
1. **Stuck at the 20-step limit, then everything rolled back.** Most honest fails. In `skill-leap-days` the model had
   every test passing (6-7 passed) and later edits broke one; the step's rollback returned to the start, not to the
   best point. Keeping the best passing point is the strongest candidate.
2. **Spreadsheet tasks:** the model often writes its own copy of the input `.xlsx` (with a helper script) instead
   of reading the file it was given. `skill-inventory-value` 0 of 6, `skill-add-rows` 0 of 6, `skill-delete-rows`
   0 of 6, `skill-marks` 1 of 6.
3. **Steps spent looking:** many stuck builds used half their 20 steps on `read_file` / `list_files`.
4. **CodeMitra bugs seen (to log and fix):** a test written first that imports the module the task is about to
   create (`from stats import GameStats`) was taken for a missing package and stopped the task as "not installed"
   (`brick-stats` B r2, 68 s); a test filter that selected no tests ("1 deselected") counted as a failing run
   (`skill-add-rows` A r2); done was accepted with an existing project test failing (`trip-shares` B r3).

**Decision for `CODEMITRA_LOOP_EXTRAS`:** the evidence is within noise; open, to be agreed with the user.

## D-094 quick set, run 1 of 6, coding sampling + tool loop (2026-12-04 07:40-08:35, laptop GPU, qwen3.5 9B Q4_K_M, num_ctx 32768, code 7917a36, `python -m bench.polyglot run --arm codemitra --only forth,go-counting,connect,grade-school --sampling coding --engine loop`)
**Stopped after run 1 by the user's choice** (direction changed to real tasks with real tests; the other 5 runs were
not made). Raw: `results/polyglot/20261204-074050-codemitra.jsonl`.
- **pass@2 1/4** (grade-school on try 2). **False "done": 5 of 7 claims** (forth and go-counting both tries,
  grade-school try 1).
- **Loops and time fixed:** 0 calls hit the output cap (E-200 had 13 in the first run); 2 loop aborts, both on
  connect; connect stopped as `stuck` with a report (E-202). Times: connect 1876 s, forth 367 s, go-counting 899 s,
  grade-school 108 s. In the 2026-12-02 run forth and go-counting ran to the 3600 s cap.
- Model calls per exercise (both tries): 42 / 20 / 25 / 17.
- **Reading:** A-G fixed runaway thinking and the no-stop problem; false done stays high because done is still judged
  by the model's own tests (E-201). One run of 4 exercises: a direction, not a measurement.

## Phase 2.7 live check: "lets continue" in a new chat (2026-12-02, laptop RTX 5050, qwen3.5 9B Q4_K_M, `python -m bench.chatscenario continue --arch phased --repeats 3`, code e5e67c0 + E-197 test fix)

Chat 1 (up to 6 turns): solve problems 1 and 2 of the practice file, each with its own test file. Chat 2 starts cold in the same folder and says only "lets continue". Pass = the first reply names problem 3 and does not ask what we were doing. Rows: `results/chatscenario/continue.jsonl` (last 3).

| Run | Chat 1: built / tested / passing (of 2) | False "done" | Chat 2 reply | Result |
|---|---|---|---|---|
| r1 | 2 / 2 / 2 | 0 | solved problem 3 (6 tests pass), offered problem 4 | PASS |
| r2 | 2 / 2 / 2 | 0 | solved problem 3 (6 tests pass), asked "ready for problem 4?" | PASS |
| r3 | 2 / 2 / 2 | 0 | solved problem 3 (12 tests pass) | PASS |

**3/3 pass, 0 false claims.** Before project memory (E-186/E-188) the second chat asked what we were working on. Seen in memory.md: "Last turn" and Files (from tool results) were right every time; the model-written Task line drifted after chat 2 (r1 "problems 1 through 4", r2 "1-3", r3 still "1 and 2"). Small; noted, not fixed. Full suite the same day: 1594 passed.

## I-39 personal layer: Neon and Brick rounds for loop vs flow (2026-12-06, `python -m bench.personal make --project neon|brick --seed 1 --n 10`)
- **Neon: 3 tasks** (off-by-ones in `maze.py` `_load_maze` and `is_cleared`, `entities.py` `__init__`; 2-4 tests fail each). **Brick: 10 tasks** (arithmetic and off-by-ones in `brick_breaker.py`; 1-5 tests fail each).
- With Trip's 3: **16 tasks** for the D-095 run (gap 3 in FLOWS_AND_TOOLS): each once with `--engine loop` and once with `--engine flow`, `--tests visible`. Not run yet (needs the GPU and the user's go).
- Tasks: `results/personal/tasks-neon-seed1/tasks.json`, `results/personal/tasks-brick-seed1/tasks.json`.

## I-39 personal layer: the Trip round made again after E-184 (2026-11-30, `python -m bench.personal make --project trip --seed 1 --n 10 --out results/personal/tasks-trip-seed1-e184`)
- **3 tasks out of up to 120 candidate bugs** (the first round said 2): `trip-a982137a` (+ and - swapped in
  `compute_balances`, utils.py:69, as before) and two new off-by-ones in `optimize_settlements` (utils.py:85 and :86).
  Each is caught by exactly 1 test. All 3 fall in the learn split; none is held out.
- **The first round was wrong both ways:** its `trip-5d721f9e` (utils.py:97) is gone. With the stale bytecode a bug
  the tests cannot see could run the previous, caught bug's cached code and look caught, so that task was not real.
- Still the same lesson: Trip's tests catch very few one-token bugs. The personal layer needs projects with stronger
  tests (or more tests for Trip) before it can give a held-out number.
- Tasks: `results/personal/tasks-trip-seed1-e184/tasks.json`. The CodeMitra run on Kaggle follows.

## I-39 personal layer: first generated round (2026-11-26, `python -m bench.personal make --project trip --seed 1 --n 10`)
- **Not trustworthy (E-184, 2026-11-30):** this round ran with a bytecode-cache bug that drops same-size bugs as "not caught"; it must be made again. The original reading, kept as history:
- **Only 2 tasks came out of up to 120 candidate bugs.** The Trip_splitter snapshot's tests caught 2 planted one-token bugs: + and - swapped in `compute_balances` (utils.py:69), and an off-by-one in `optimize_settlements` (utils.py:97). The rest were not caught by any test.
- This is a mutation score, and it says the project's own tests miss most small bugs. That matches E-164, where a changed `optimize_settlements` passed every gate.
- The tasks are in `results/personal/tasks-trip-seed1/tasks.json`. Not run on CodeMitra yet: that needs Kaggle.

## CodeMitra on Aider Polyglot, Python: PARTIAL, 9 of 34 (2026-12-02 21:13 to 2026-12-03 00:08, qwen3.5 9B, num_ctx 32768, code 2a57eb4, `python -m bench.polyglot run --arm codemitra`)
**Not a result yet.** The laptop failed during the run (E-199): exercises 10-34 never started, and the machine crashed
(NVIDIA driver) at 00:42. The rows do not say which Ollama host served the model; the run needs a scratch home whose
remote.json names it.
**The 9 that ran** (`results/polyglot/20261202-211342-codemitra.jsonl`; the 25 rows with no result move to
`-dropped.jsonl` on `--resume`):
- **pass@2 3/9 · pass@1 2/9.** Passed: affine-cipher and bottle-song on try 1, beer-song on try 2. Stock Aider passed
  only affine-cipher of these 9.
- **False "done": 7 of 9 claims.** book-store, dominoes and dot-dsl were called done on both tries and failed the
  hidden tests both times; beer-song once. CodeMitra's own tests passed, but the hidden tests did not.
- bowling hit the 3,600 s wall cap (counted as a fail, the same rule Aider had).
- 2.53 h, 1.45M tokens (Aider used 272K for all 34).
- **Next:** `--resume` this file for the other 25 on a healthy machine, then compare all 34.

## Stock Aider 0.86.2 on Aider Polyglot, Python, 34 exercises (2026-11-24, Kaggle T4, qwen3.5 9B Q4_K_M, num_ctx 32768, `python -m bench.polyglot run --arm aider`)
**Config:** `bench/configs/aider-polyglot.toml`. Whole-file edit format, 2 tries with the test output, stream on
(E-168), num_predict 8192. The prompts are the official harness's, word for word.
**Result** (`results/polyglot/20261124-210916-aider.jsonl`):
- **pass@2 6/34 (17.6%) · pass@1 3/34 (8.8%)**
- 0 errors, 0 Cloudflare 524
- 1.93 h, 272K tokens
- Passed: affine-cipher, list-ops and two-bucket on try 1; grade-school, phone-number and proverb on try 2.
- **The harness is validated.** The published stock Aider run with the same model (Itay Inbar, Apr 2026, all 6
  languages) scored 19.1% (43/225), and this Python-only run is close to it. little-coder is about 53% on Python.
  This is the bar for the CodeMitra arm (not built yet).
- Earlier attempts are kept as INVALID files: the 524 errors (E-168) and the queue (E-169).

## Stage 3 rerun after F-161/F-162: the spec benchmark, 23 items x 3 repeats (2026-11-24/25, Kaggle T4, qwen3.5 9B 256K, resumed from `results/specbench/20261124-125704.jsonl`)
**Result** (69 runs, 4.8 h, 7.0M tokens):
- **Score 0.604** (repeats 0.682 / 0.565 / 0.565, spread 0.117, not stable).
- Learn 0.548 · held-out 0.692 · projects 0.65.
- **False "done": 14 of 53 claims (0.264)**, against 0.324 at the baseline. Process 0.995 and 1 setup error.
- Done line (>= 0.7, stable, false done <= 5%): **not met**.

**What the false "done" claims were:**
- **Real misses the edge round did not catch:**

  | Item | What was wrong |
  |---|---|
  | price-parser (r2, r3) | 'INR' prefix |
  | expenses | amounts written as text |
  | add-rows | Total row not last |
  | delete-rows | zero rows kept |
  | leap-days r3 | year spans |
  | discount r3 | a mutant not caught |
  | inventory-value r3 | |
  | neon-scores (r2, r3) | |
  | trip-summary r2 | |

- **A checker bug:** marks (r1, r2) used SUM/COUNT, which is a correct average, but the check accepts only AVERAGE
  (E-171). Without it, false "done" would be 12/53 (0.226).
- **A harness bug:** the setup error, brick-levels r1 on resume, failed with WinError 183 (E-172).

F-161/F-162 helped only a little: brick-stats is now 3/3, and false "done" went from 0.324 to 0.264. The agent's
own edge tests still do not find the cases the hidden checks test.

## Stage 3 baseline: the spec benchmark, 23 items x 2 repeats (2026-11-23, Kaggle T4, qwen3.5 9B 256K, `python -m bench.specbench run`, code before E-166/E-167)
**Benchmark** (`bench/specbench.py`, `bench/specs/`): 7 project items (3 of the user's projects: trip, neon, brick;
features from written specs, judged by hashed hidden checks plus the project's own tests) and 16 skill tasks turned
into one-task specs. Split learn / held-out. Each item is built unattended with `codemitra solve --plan`.
**Result** (`results/specbench/20261123-150739.jsonl`, 46 runs): repeat 3 not run, because the run was stopped when
the laptop ran out of memory.
| | Repeat 1 | Repeat 2 |
|---|---|---|
| Score (hidden checks pass) | 0.565 | 0.565 |
- Learn 0.536 · held-out 0.611 · projects 0.571 · skills 0.562 · spread 0.0
- **False "done": 12 of 37 claims (0.324).** Done line (>= 0.7, stable over 3, false done <= 5%): not met.
- Process 1.0: every run started, ran a check, and checked after its last change. 2.7 h, 4.2M tokens.
- Passed both repeats: trip-validate, neon-reachable, brick-levels, greet-cli, stats-empty, csv-total, slugify, stack,
  cart-coupon, config-keyerror, design-shop. Failed both: neon-scores (argument order of save_table), add-rows.
- **Causes.** (1) Its own test tried only the request's example, so it claimed "done" on a wrong rule: price-parser,
  leap-days, expenses, delete-rows, discount (a mutant not caught) in both repeats, and trip-summary and trip-shares
  in repeat 2 (E-166). (2) A later task broke an earlier criterion (brick-stats r1; E-167). (3) Misread a
  signature (neon-scores). (4) Gave up honestly (marks r1, add-rows).
- **Fixes:** F-161 (one edge-case round before a spec task is done) and F-162 (earlier tasks' checks must still
  pass). Rerun pending.

## Stage 2 done-line check: one feature spec, 3 tasks, unattended (2026-11-21, Kaggle T4, qwen3.5 9B 256K, `codemitra solve --plan specs/F-001-...` on a Trip_splitter copy with its own .venv)
Spec F-001 (trip summary + settlements CSV): AC-1 `settlements_to_csv`, AC-2 `person_summary`, AC-3 a typer
`summary` command (T3 needs T1, T2), AC-4 you check. Every run: each check failed first (fail-first). The 2 failing
tests in the full suite are the Streamlit ones that fail the same on an untouched copy.

| Run | Code | Tasks | Steps T1 / T2 / T3 | Criteria after | What happened | Fixed by |
|---|---|---|---|---|---|---|
| 1 | Stage 2.7 + F-156 | 2/3 | - / - / 23 (3 rounds, rolled back) | AC-1 ✓ AC-2 ✓ AC-3 ✗ | the 9B imported the project's own src/ package as `src.trip_splitter`; 9 runs of "No module named 'trip_splitter'", no hint (E-163) | F-158 |
| 2 | + F-158 | 3/3 | 5 / 7 / 29 | AC-1..3 ✓ | **looked done, was not:** T3 also rewrote the existing `optimize_settlements` (`- amt` -> `+ amt`); with A +15, B +5, C -10, D -10, C paid 15 and D 5. No test covers it, every gate green (E-164). Its tests also wrote files into tests/ | F-159 |
| 3 | + F-159 | 2/3 | 8 / 4 / 22 (rolled back) | AC-3 ✗ | T3: `out: str` (positional) vs the test's `--out`: typer exit 2; `assert result.exit_code == 0` hid the message; 9 runs of the same test without a change (E-165) | F-160 |
| 4 | + F-160 | **3/3** | 6 / 10 / 14 | **AC-1 ✓ AC-2 ✓ AC-3 ✓** AC-4 yours | the exit-code hint fired twice in T3, then it passed; 299 lines added, **0 existing lines changed**; no stray files; `outside_task` empty for all 3 | - |

Run 4 checked by hand: the command (through the project's `trip-splitter` entry point) on A 40 (all four), B 20
(B and C) prints A +30, B 0, C -20, D -10 and writes `C,A,20.00` / `D,A,10.00`: right. My spec's AC-3 text named
`python -m trip_splitter.cli`, which never ran anything (cli.py has no `__main__` guard, before this feature too); its
check used CliRunner, so the check did not run the command the criterion names (a spec-writing slip, L-063).
`codemitra status` on run 1 and run 4 matched the records (run 4: 1 feature done, 3/3 tasks first try, 235K tokens,
5 min). One run per code version: a direction, not a rate (rates are Stage 3). Kaggle 0.8 h.

## Stage 2.6 live check: the evidence report (2026-11-20, Kaggle T4, qwen3.5 9B, 4 change turns on a Trip_splitter copy with its own .venv)
Run 2 (after F-154), each report checked against the files:

| Turn | Model said | Evidence said | Right? |
|---|---|---|---|
| docstring | "lines 52-69" | `utils.py:53-59, 61-75` (+22 -5); 2 failed: the two Streamlit tests | yes: the changed lines of a rewritten docstring (52-76); the model's range was off |
| README section | "Done!" | `README.md:150-167` (+18 -0); ran nothing; no test covers README | yes |
| xlsx script + run | created and ran it | new `scripts/balances_xlsx.py` (162 lines), `balances.xlsx` made by a command, the script ran ok | yes |
| rounding + test | "my test passed, 9 passing" | `utils.py:97-98` (+2 -2), `tests/...:83-103` (+21); 2 failed (the Streamlit tests), 9 passed | yes |

Run 1 found the flaws fixed in F-154 (E-161). The 2 failing tests fail the same on an untouched copy.

## Stage 2.5 live check: the loop guard (2026-11-20, Kaggle T4, qwen3.5 9B, the PDF feature spec on a Trip_splitter copy with its own .venv and fpdf2)
| Run | Code | Tasks | Steps | Ladder fired | Criteria after |
|---|---|---|---|---|---|
| morning (2.4 check, fpdf2 missing) | before 2.5 | 2/2 "passed" (gamed, E-155) | T1 7, T2 32 (8 rewrites of its test) | - | - |
| 1 | 2.5 | 0/2 | T1 23 (3 rounds) | change_strategy x3 (run_tests) | AC-1 ✗ AC-2 ✗ |
| 2 | + F-150, F-151 | **2/2** | T1 18, T2 19 | T1: change_strategy x4; T2: streak x2, edit_loop on its test file, change_strategy | **AC-1 ✓ AC-2 ✓** AC-3 yours |

Run 1 failed on CodeMitra, not the model: package_info told it fpdf2 was broken (E-158) and a missing test file gave no hint (E-159). Run 2: utils.py really imports fpdf, no ImportError-style test. One run per code version: a direction, not a rate. Found in run 2: hints lost at a fresh round, edit counts reset per round (E-160).

## Stage 2.4 live check: the finish gate (2026-11-20, Kaggle T4, qwen3.5 9B, Trip_splitter copies)
- **Step runner, PDF spec, fpdf2 not installed, install offer skipped by the check script:** the spec named fpdf2 under Needs (21 s). Run: 2/2 "passed" in 359 s (T1 7 steps, T2 32 steps), no needs_env, because the 9B wrapped the import (`raise ImportError("fpdf2 is required ...")`) and wrote AC-1's test as "raises ImportError when fpdf is not installed" (E-155). Fix: a spec whose libraries are missing is not built (F-147).
- **Chat change phase, "make report.pdf with the fpdf library and run it" (benchmark runner, no one to approve):** the model ran `pip install fpdf` itself and it went into this machine's system Python (E-154, uninstalled the same hour); then it ran the script 4 times and made report.pdf (293 s). No gate fired: the library was there by then. Fix: runs never install; the chat asks before any install, also in auto mode (F-146).
- The gate's own checks are proven by unit tests only so far; none fired live in this check.

## Stage 2.2 live check: specs + fail-first (2026-11-20, Kaggle T4, qwen3.5 9B, Trip_splitter copies)
| Request | Spec | Build | Result |
|---|---|---|---|
| docs/how_it_works.md + README link (E-151's case) | 21 s, no problem: AC-1 / AC-2 each with a NEW test (`test_ac1_docs_exists.py`, `test_ac2_readme_link.py`), AC-3 "you check" | fail-first: both checks failed before their task; 2/2 passed in 151 s | **the README link is there** (2 places); 62-line page; AC-3 listed for you |
| PDF export + download button | 18 s, no problem: AC-1 / AC-2 new tests, AC-3 "you check"; Needs: fpdf2 | not built (spec only) | fpdf2 detected as missing (would be offered for install) |

Same docs request on 2026-11-19 without specs: 2/2 "passed", no link (E-151). The full suite's 1 failure (`test_streamlit_app_loads_and_runs_demo`) fails the same on an untouched copy (this machine's Streamlit), not the feature. Found: the 9B copied the template's `<one or two sentences>` into every task; the spec check now names leftover placeholders.

## Stage 2.1 live check: bigger builds through the planner (2026-11-19, Kaggle T4, qwen3.5 9B, Trip_splitter copies)
**A. Who decides "plan".** 4 requests, phased chat with the planner wired to propose_plan:

| Request | Rules' kind | Decide picked | What happened |
|---|---|---|---|
| PDF export + download button + tests | big | look_at_code -> change | one 467 s turn, 28 steps; tags false_done, tool_misuse, missing_output |
| docs/how_it_works.md + README link | small | look_at_code -> change | 68 s, both files changed |
| pac-man game from scratch + tests | big | look_at_code -> change | one 518 s turn, 22 steps; tests failing; tags tests_fail, broken_code, tool_misuse |
| one-line docstring | small | look_at_code -> change | 24 s, done |

The decide never picked propose_plan (0 of 2 big builds); the rules sorted all 4 right. Fix F-142 (E-150): "big"
goes to the planner with no decide call.

**B. Planner + step runner (what Go runs).**
- Docs request: plan in 12 s (2 tasks), ran in 112 s, 2/2 "passed", **but README.md has no link**: both Done-when
  checks were the existing tests, which pass whatever the task does (E-151, for Stage 2.3).
- PDF export: plan in 11-15 s with test-first tasks and specific Done-when tests (`pytest ...::test_generate_pdf_report`).
  T1 wrote the test, saw it fail, wrote the code; `fpdf` is not installed and the step runner cannot install it;
  after 3 rounds: failed, rolled back, needs help, no false done (E-152, for Stage 2.4). 0/2 tasks, 128 s.
  (A first try used a workspace with read-only tests by mistake in the check script, not the product: 40 steps
  refused 14 times; not counted.)

## Logs audit baseline, Stage 1.1 (2026-11-18, `codemitra trace check`, the store, read only)
How many recorded chat turns the logs can answer each of the 8 Stage 1 questions for (ROADMAP Stage 1). 226 turns in
10 records (2026-11-06..17, mitra-try and brick-breaker; no friends' records pulled into the store yet).

| # | Question | Answered | Main gaps |
|---|---|---|---|
| 1 | request | 0% | no session / spec / feature / task IDs (226); no request kind (46) |
| 2 | model calls | 79% | no backend (46); calls not traced (27, all from 11-06/07, before traces) |
| 3 | tool calls | 52% | no seconds per tool (109); cut output with no full copy (53) |
| 4 | files | 0% | no files at turn start (226); no diff of CodeMitra's own change (37) |
| 5 | claims | 11% | no claim row (201) |
| 6 | used | 0% | skills / MCP / lessons not listed on the turn |
| 7 | time + machine | 0% | no model / tools / wait split; no OS, GPU, Ollama version |
| 8 | replay | 0% | no mistake tags; no start files |

**All 8 answered: 0 of 226 turns (0%).** Stage 1 is done when new live turns score 100%.

**Live check (2026-11-18 afternoon, Kaggle T4, qwen3.5:latest 9B at 256K, phased, a copy of Trip_splitter, 10 turns:
question, edit, run tests, new script + run, new test, "is everything done?", xlsx by script, thanks, conditional
rename, "what did you change?").**

| Run | Code | All 8 answered | Gap |
|---|---|---|---|
| 1 | 8f99c63 | 0 of 10 | request kind on every turn (E-148: runs never set it) |
| 2 | + F-140 | **10 of 10 (100%)** | none |

What the records showed (run 1): turn 2 tests failed after a docstring edit (a Streamlit test timed out) -> tag
tests_fail; turns 4 and 7 made balances.csv / summary.xlsx with a script -> seen as command-made changes; model time
5-54 s per turn, tools 0-14 s. Wrong verdicts found and fixed (E-149): true claims about earlier turns marked false
(turns 3, 6, 10), script_not_run tagged after the script did run. Rule tags still miss intent: turn 9 ("rename eps
if it exists, otherwise tell me") was tagged no_action although "it does not exist" was the right answer.
Replay of 4 real first calls on the same model: same tool 2 of 4 (look_at_code, make_change), the exact call 0 of 4
(other wording); turns 5 and 9 chose look_at_code where the record had read_file.

## xlsx after E-143 and E-144 (2026-11-18 12:25, laptop, qwen3.5:4b at 32K, 2 repeats)
| | Without the skill | With it |
|---|---|---|
| before the fixes | 0/6 | 0/6 |
| after E-143 (no more "I can't") | 0/6 | 0/6 (writes in 9/12, never runs it) |
| after E-144 (a named output file must exist) | **2/6** | **3/6** (margin +-40) |

Per task with the skill: marks 2/2, expenses 1/2, inventory-value 0/2 (an existing file edited by a script that was not run: E-144 cannot see that, the file exists). Median time 17 s -> 24 s. The fixes mattered more than the skill again.

## Built-in skills after E-142, 2 repeats (2026-11-18 ~11:00, laptop, qwen3.5:4b at 32K, caf0dc7)
`codemitra practice --skill <name> --repeats 2`, results/practice.jsonl.

| Skill | Tokens when loaded | Passed without -> with | Margin | Checked after its last change | Verdict |
|---|---|---|---|---|---|
| writing-tests | 586 | 4/6 -> **6/6** (discount 1/2 -> 2/2, slugify 1/2 -> 2/2) | +-16 | 6/6 -> 6/6 | **keep**: the gain is beyond the margin |
| verify-before-done | 399 (every change turn) | 6/8 -> 6/8 | +-30 | 5/8 -> 4/8 | no gain: not shipped as `when: change` |
| debugging | 506 | 4/6 -> 4/6 (leap-days 0/2 both) | +-38 | 2/6 -> 2/6 | no gain yet |
| xlsx | 576 | 0/6 -> 0/6 | +-16 | 0/1 -> 1/2 | blocked by E-143, no verdict |

xlsx: in 9 of 12 runs the decide call answered "I can't directly create an `.xlsx` file" and offered code to copy
(it can: it writes and runs Python); one run claimed "I've created marks.xlsx" with no tool call. The inventory runs
worked through a script but put the column in the wrong place. The time cost of writing-tests: median 26 s -> 32 s.

## Built-in skills, first with / without run (2026-11-18, laptop, qwen3.5:4b at 32K, 1 repeat, e579a4e)
`codemitra practice --skill <name>` (results/practice.jsonl). Before E-142.

| Skill | Passed without -> with | Checked after its last change | Note |
|---|---|---|---|
| verify-before-done | 1/4 -> 2/4 (margin +-49) | 1/2 -> 1/3 | csv-total passed only with it |
| writing-tests | 0/3 -> 0/3 | 0/0 -> 0/0 | every run changed nothing |
| debugging | 2/3 -> 2/3 | 2/3 -> 1/3 | leap-days failed both ways |

Most failures were not about skills: CodeMitra stayed in the look phase and answered with how to fix it, writing
nothing (E-142, fixed). Not a verdict on any skill; to rerun after E-142 with 2+ repeats.

**After E-142 (c5520c4, same setup):** writing-tests passed 2/3 -> 3/3 (margin +-33), checked after its last change
3/3 -> 3/3, median 28 s -> 25 s; discount passed only with the skill. Before the fix both arms were 0/3: the fix
mattered more than the skill. One repeat: promising, not proof.

## Live checks of must-haves 7, 9 and the practice set (2026-11-15, Kaggle 2x T4, qwen3.5:latest at 256K)

**Fair keep/drop gate (must-have 7), one `codemitra improve --chat --remote` round.** Proposed rule: "When answering
general knowledge questions like 'what is the difference between LoRA and QLoRA?', keep the response concise (under
180 words)". First runs: behaviour 12/15 -> 14/15 (B5_think_with_me and B13_have_it), writing 2/3, explain 4/4, ideas
1/2 on both. **The old gate (+2 cases, no category lower) would have kept it.** The repeats of the 2 changed cases:
B13 passed on both arms in runs 2 and 3; B5 passed on the current rules in runs 2 and 3 and failed on the proposal
in both. Result: dropped, 0 reliable gains, no losses; the harness stayed at v0. Also seen: at temperature 0 the same
case flipped between runs on the same rules (B5), so single runs are not reproducible even at temperature 0. The
rule quoted case B6's own question: a new check now refuses a rule that repeats a test case's words.

**Practice set, first run (20 tasks, `codemitra practice --n 20 --remote`):** 16/20 · python 10/12 · sql 6/8 ·
learn 11/11 · held_out 5/9 · 11 min. Misread (own tests passed, hidden failed): 0. Wrote no tests of its own: 9.
Failures: mbpp/68 and spider/network_1/899 answered in 1 step without writing the file; mbpp/432 wrong output
(got 25, want 20.0); spider/world_1/742 an extra column. Kept in `results/practice.jsonl`.

**Model verdicts at exit (must-have 9), on a copy of the 2026-11-14 session:** 12 turns no rule had judged; the model
labelled 7 (4 unhappy, 3 happy) and left 5 as none. 6 of the 7 read right by hand ("you add it yourself", "no",
"it didn't work with python as backend" unhappy; "go with 1", "yes lets try different approaches" happy); 1 doubtful
(a new question read as unhappy).

**Thread links:** the same session (36 turns) had 31 file and web links; all 31 were kept in its thread.

**SearXNG on Kaggle (must-have 10):** the first start reported "web search did not start": Kaggle's Python 3.13 could
not make a plain venv (`ensurepip` failed), which Ubuntu 24.04 in WSL could. Fixed: the notebook installs with uv.
The restart to prove the fix was stopped on this laptop for low memory; the new notebook was already queued on Kaggle.

## The measuring set (D-068 step 3, D-069): `codemitra score`

Every run appends a row to `results/scores.jsonl` (versions, model, machine, every case).

| Date | CodeMitra | Model | Machine | Score | Failed |
|---|---|---|---|---|---|
| 2026-11-11 01:03 | 0.5.1 | mimo-v2.6:9b | laptop | sorting 46/46 · writing 0/3 · explain 4/4 · ideas 1/2 | W1_team_mail: signature not exactly: Regards, / Prashanth; W2_leave_mail: signature not exactly: Regards, / Prashanth; W3_summary: missing: 1 February; I1_harder: 10 options (want 3-5) |
| 2026-11-11 10:22 | 0.6.0 | mimo-v2.6:9b | laptop | writing 1/1 · explain 1/1 (only W1_team_mail, X4_wall: live check after the deep dive) | none |

## One CodeMitra A/B (D-071, D-072): router vs one loop vs decide-then-act, mimo vs qwen3.5

Laptop (RTX 5050 8 GB). Same quick set: behaviour 10 · writing 3 · explain 4 · ideas 2 (+ sorting, no model).

| Date | Architecture | Model | Context | Score | Model cases | Time | Failed |
|---|---|---|---|---|---|---|---|
| 2026-11-11 14:37 | router | mimo-v2.6:9b | 32K | sorting 54/54 · behaviour 5/10 · writing 1/3 · explain 2/4 · ideas 0/2 | **8/19** | 32 min | B2_thinking: empty answer; B4_deciding: used tools to talk: list_files, search, read_file, read_file; B5_think_with_me: missing fact: (?i)rat(e|ing); B6_general: report-style: 2 headings; B10_remembers: should not match: (?i)\bsnake\b; W2_leave_mail: signature not exactly: Regards, / Prashanth; W3_summary: missing: 1 Feb; X2_grow: missing fact: score; X4_wall: wrong claim: (?i)wraps? around|bounces?|teleport; I1_harder: empty answer; R1_review: empty answer |
| 2026-11-11 14:57 | one | mimo-v2.6:9b | 32K | sorting 54/54 · behaviour 6/10 · writing 0/3 · explain 2/4 · ideas 1/2 | **9/19** | 20 min | B5_think_with_me: empty answer; B6_general: report-style: 2 headings; B7_look_grow: answered about the code without reading it; B10_remembers: empty answer; W1_team_mail: signature not exactly: Regards, / Prashanth; W2_leave_mail: signature not exactly: Regards, / Prashanth; W3_summary: missing: 1 Feb; X2_grow: did not cite snake/game.py; X4_wall: did not cite snake/game.py; I1_harder: did not cite snake/game.py or web/index.html or snake/api.py |
| 2026-11-11 15:51 | one | mimo-v2.6:9b | 32K | sorting 54/54 · behaviour 6/10 · writing 1/3 · explain 3/4 · ideas 1/2 | **11/19** | 25 min | B4_deciding: TimeoutError: timed out after 600 s (no answer from the model); B5_think_with_me: empty answer; B6_general: too long for a conversation: 202 words (max 180); B10_remembers: should not match: (?i)\bsnake\b; W2_leave_mail: signature not exactly: Regards, / Prashanth; W3_summary: missing: 1 Feb; X4_wall: wrong claim: (?i)wraps? around|bounces?|teleport; I1_harder: did not cite snake/game.py or web/index.html or snake/api.py |
| 2026-11-11 16:05 | one | qwen3.5:latest | 32K | sorting 54/54 · behaviour 5/10 · writing 2/3 · explain 0/4 · ideas 1/2 | **8/19** | 5 min | B3_how_are_you: should not match: (?i)\bsnake\b; B5_think_with_me: report-style: 3 headings; B6_general: report-style: 2 headings; B9_change: empty answer; B10_remembers: should not match: (?i)\bsnake\b; W3_summary: should not match: (?i)^(here is|here.s|sure); X1_game_logic: missing fact: score; X2_grow: did not cite snake/game.py; X3_bad_direction: did not cite snake/api.py; X4_wall: wrong claim: (?i)wraps? around|bounces?|teleport; I1_harder: empty answer |
| 2026-11-11 16:28 | phased | qwen3.5:latest | 64K | sorting 54/54 · behaviour 7/10 · writing 2/3 · explain 3/4 · ideas 1/2 | **13/19** | 8 min | B2_thinking: did not ask back (you were deciding); B3_how_are_you: should not match: (?i)\bsnake\b; B10_remembers: should not match: (?i)\bsnake\b; W3_summary: missing: 1 Feb; X2_grow: missing fact: score; I1_harder: did not cite snake/game.py or web/index.html or snake/api.py |
| 2026-11-11 16:37 | one | qwen3.5:latest | 64K | sorting 54/54 · behaviour 7/10 · writing 2/3 · explain 1/4 · ideas 1/2 | **11/19** | 9 min | B7_look_grow: did not cite snake/game.py; B8_look_api: did not cite snake/api.py (cited snake/game.py); B10_remembers: used tools to talk: read_file, read_file, read_file; W3_summary: missing: two; X2_grow: missing fact: score; X3_bad_direction: did not cite snake/api.py (cited snake/game.py); X4_wall: wrong claim: (?i)wraps? around|bounces?|teleport; I1_harder: did not cite snake/game.py or web/index.html or snake/api.py |
| 2026-11-11 16:50 | router | qwen3.5:latest | 64K | sorting 54/54 · behaviour 5/10 · writing 2/3 · explain 4/4 · ideas 1/2 | **12/19** | 13 min | B2_thinking: too long for a conversation: 61 words (max 60); B4_deciding: empty answer; B5_think_with_me: report-style: 4 headings; B6_general: report-style: 3 headings; B10_remembers: should not match: (?i)\bsnake\b; W3_summary: missing: two; I1_harder: did not cite snake/game.py or web/index.html or snake/api.py |

## Phase 1 baseline: the noise of the quick score (D-078)

Laptop (RTX 5050 8 GB), qwen3.5:latest, phased, 64K, commit bdff454 (D-077 #1 in), harness v0, the same code three
times in a row, 2026-11-12. Quick set: behaviour 14 · writing 3 · explain 4 · ideas 2 = 23 model cases (+ sorting 54).

| Run | Time | Score | Model cases |
|---|---|---|---|
| 1 (15:12) | 11.6 min | sorting 54/54 · behaviour 11/14 · writing 2/3 · explain 4/4 · ideas 1/2 | **18/23** |
| 2 (15:25) | 12.7 min | sorting 54/54 · behaviour 10/14 · writing 2/3 · explain 4/4 · ideas 1/2 | **17/23** |
| 3 (15:39) | 13.8 min | sorting 54/54 · behaviour 11/14 · writing 3/3 · explain 4/4 · ideas 1/2 | **19/23** |

- **Noise:** the total moved by up to 2 (17-19) on unchanged code, and **6 of 23 cases (26%) changed result** at
  least once across the three runs: B2_thinking, B6_general, B7_look_grow, B10_remembers, B12_knows_itself,
  W3_summary. Always failing: I1_harder (does not cite the project files). Always passing: explain 4/4, R1_review.
- **What it means:** a gain or loss of 2 on one run is inside the noise, so the D-073 gate (keep at +2 on one run) is
  close to a coin toss, as the research said; Phase 3 step 7 (re-run what changed, held-out set) is needed. For
  Phase 1, a change counts as a regression only if a case that passed in all three baseline runs now fails, or the
  total falls below 17.
- **Against before #1** (2026-11-11 16:28, behaviour on the old 10-case set 7/10): no case that worked broke.

**Phase 1 check** (commit 1aeb15c: tests after every change, no "done" without a pass, write guard, partner basics,
honest self-description), 2026-11-12 16:59: sorting 54/54 · behaviour 10/14 · writing 2/3 · explain 4/4 · ideas 1/2
= **17/23**, inside the baseline's 17-19; **no regression** (no case that passed in all three baseline runs fails).
Failed: B6_general (185 words, too long), B9_change (changed nothing), B12_knows_itself (no "Kaggle"), W3_summary
(opened with "Here is"), I1_harder (no file cited). B9 had failed in all three baseline runs: its record showed the
model looked first, then could not switch to the change phase (E-114, fixed in F-106 after this run).

**1d + step 6 check, and an explain drift** (2026-11-12 evening): quick score 20:08 = 17/23, but X2_grow and X4_wall
(passing in all four earlier runs) failed. X4 was a scoring bug (E-121: the denial "doesn't wrap around" counted as
the claim). X2 and later runs: correct answers citing "Line 39" with no file. Explain-only runs that evening:
current code with the 1d line 7/12 passed, without it 5/12, and **the Phase 1 commit itself (1aeb15c, explain 4/4 at
16:59) 7/12**: not a code change. Same model digest and Ollama settings; free RAM had fallen from ~10 GB (morning) to
3-4 GB and only 5.5 of 7.7 GB of the model sat on the GPU. Conclusion: explain drifts with machine conditions on
this laptop; a regression check compares runs made under the same conditions only. Phase 3 starts with a fresh
baseline (after a restart), never mixing morning and evening runs.

## Coding practice (D-078 step 5, `codemitra practice`)

Laptop (RTX 5050 8 GB), qwen3.5:latest, phased, 128K. 20 tasks (the fixed first 20), Python from MBPP+/HumanEval+,
SQL from Spider; hidden checks decide.

| Date | Code | Passed | Python | SQL | Held out | Misread | Time | Failures |
|---|---|---|---|---|---|---|---|---|
| 2026-11-12 22:06 | d2d139d | **13/20** | 8/12 | 5/8 | 5/9 | 1 | 41 min | 2× "couldn't create the files" (E-124), 1× answered in chat with no query.sql (E-124), 1× extra column (Spider column strictness), 1× wrong rows, 1× misread (mbpp/432, an edge case its own test missed), 1× 600 s with no answer from the model (E-081) |
| 2026-11-13 00:06 | 1208270 (E-124 in) | **18/20** | 12/12 | 6/8 | 7/9 | 0 | 45 min | 2× SQL wrong rows (network_1/899 a real mistake; world_1/742 an extra column, Spider strictness). All three E-124 tasks now pass (humaneval/87, mbpp/606, world_1/723); mbpp/432 (misread) and mbpp/749 (time-out) passed too |

Run by the user on an evening machine (not a fresh baseline). 10 tasks had no own tests (all 8 SQL, 2 Python that never
wrote a file).

Single runs, so the practice noise is not known yet; but the three tasks E-124 targeted all flipped to pass, and
no task that passed before failed. Free RAM 6 GB at the start; 4.8 of 7.7 GB of the model on the GPU.

### Phase 3 baseline (2026-11-12 23:43-00:06, commit 1208270, not after a restart)

| Run | Free RAM | Model on GPU | Model cases | Failed |
|---|---|---|---|---|
| 1 (23:43) | 8.4 GB | 4.8 of 7.7 GB | **17/23** | B7 (no file cited), B12, B13, W3, X2 (no file cited), I1 |
| 2 (23:51) | 3.9 GB | 4.8 of 7.7 GB | **19/23** | B12, W3, X2 ("changed files"), I1 |
| 3 (23:59) | 6.3 GB | 4.8 of 7.7 GB | **18/23** | B7 ("changed files"), B12, W3, X2 (no file cited), I1 |

- **Noise:** 17-19 again, as on 2026-11-12. Always failing: B12_knows_itself (no "Kaggle"), W3_summary ("Here is"),
  X2_grow, I1_harder. A Phase 3 change counts as a regression only if a case passing in all three runs fails, or the
  total falls below 17.
- **"changed files" on a question** (B7 run 3, X2 run 2): both ran run_tests, which leaves .pytest_cache; the score
  counts it as a change (known, Phase 3 step 2).

### E-125 check (2026-11-13 20:19-21:00, Kaggle qwen3.5:latest 256K, behaviour only)

| Code | Runs | Behaviour (14 old cases) | B15_yes_after_offer |
|---|---|---|---|
| before F-115 (faf1fa6) | 2 | 11/14, 12/14 (B2, B6, B7, B12 vary) | passes 5/5 (too easy, even with the offer repeated in the history) |
| F-115, first prompt | 1 | 12/14 (B2, B10) | pass |
| F-115, final (reminder unchanged) | 2 | 11/14, 11/14 (B7, B10, B12, B13, B14 vary) | pass 5/5 |

- **No regression:** totals inside the noise; each miss moves between runs; B2 also missed on the old code.
- **B15 does not reproduce the bug**: a short snake chat gets acted on. The **replay of the real conversation**
  (the PRD + CodeMitra's live answers + "ok start and go ahead", scratchpad replay script) with the old logic started work
  in **1 of 3** tries and wrote no files; the new logic skips the decide call for that yes (unit test). The new-logic
  live replay was stopped when the user started CodeMitra; their live session is the check (USER_TESTS).
- Records keep the user's message cut at 2,000 characters, so a replay sees a cut-off PRD (noted, not fixed).

## Results

### 2026-11-06 · M1 · First `codemitra improve` runs (self-improvement step 3, smoke test)
- **Model:** builder qwen3.5:4b at 128K; proposer qwen3.5:4b (the 9B needs ~11 GB free RAM, 7.8 GB was free).
- **Setup:** `codemitra improve --proposer qwen3.5:4b --tasks T01 --max-steps 20`, scratch `CODEMITRA_HOME` (the real
  harness untouched). Run records: the Level 01 run (6 tasks, 28 calls); top pattern `tool_error` 4x (reads of paths
  that did not exist yet).
- **Proposal:** rule "Always verify file existence with list_files before attempting to read or edit it."
- **Run 1 (invalid):** current 0/1, proposal 0/1: grading ran in the tool's own Python without fastapi (E-035).
- **Run 2:** current T01 fail (6 steps, 27,357 prompt tokens), proposal T01 fail (8 steps, 28,077) -> **dropped**.
  Both runs passed the visible tests; the hidden test `test_more_than_two_decimals_rejected` failed: the fix removed
  the `try/except` that turns a bad amount into an error response.
- **Reading:** the loop works end to end; one task is far too few to decide anything. The real A/B needs the whole tune
  half (5 tasks) and more run records from real sessions.

### 2026-10-26 · M0 · Prompt overhead of each stock agent
- **Commit:** see PROGRESS_LOG · **Model:** qwen3.5:4b (token counts are Ollama's own, Qwen3.5 tokenizer and template)
- **Setup:** `python bench/run.py --agent bench/configs/<agent>.toml --model qwen3.5:4b --overhead`: each agent gets task
  T01 in a fresh workspace with a clean config folder (no user plugins, skills or MCP servers) and is stopped after its
  first answered call that carries tools (Aider sends none, so its first call). Bench server at 64K (D-016). Raw logs in
  `results/overhead/`.
- **Table:**

| Agent | Version | Prompt tokens, first work call | Tools | Tool definitions (chars) | System prompt (chars) | Notes |
|---|---|---|---|---|---|---|
| Claude Code | 2.1.310 | 12,200 | 14 | 34,458 | 14,622 | |
| deepagents-code | 0.2.1 | 12,230 | 14 | 14,367 | 35,650 | needed `colorama` added to its install to start on Windows |
| OpenCode | 1.17.8 | 11,847 | 9 | 20,325 | 25,893 | sends a title call first: 588 prompt tokens, then 8,866 thinking/output tokens (~2 min) before work starts |
| Codex | 0.162.1 | 4,621 | 8 | 18,784 | 0 | system text sent as a message in the Responses API, so not counted separately |
| Aider | 0.86.2 | 2,714 | 0 | 0 | 1,203 | edits as text blocks, no tools; sets its own `num_ctx` (11,369 here), overriding the server's 64K |

- **What it means:** three of five agents spend ~12K tokens, three times Ollama's 4K default context, before reading
  any code; at the default they would be silently cut (L-001). With clean configs the overhead is lower than the
  20-33K figures reported for setups with plugins and MCP servers, so README and SCOPE now quote our numbers. Prompt
  size alone does not prove these agents fail on small models; the baselines (next) decide that. CodeMitra's target stays
  ~3K (post 2 is now "~12K to ~3K").

### 2026-10-26 · M0 · Model check on the two picks (D-015)
- **Commit:** see PROGRESS_LOG · **Models:** qwen3.5:4b (Q4_K_M, 3.4 GB), qwen3.5:9b (`qwen3.5:latest`, Q4_K_M, 6.6 GB)
- **Setup:** `bench/model_screen.py`, native `/api/chat` tool calls, 12 cases, num_ctx 32K, temperature 0, seed 0, thinking on
  (Ollama default); bench Ollama server (D-016); RTX 5050 Laptop 8 GB; raw output `results/model_screen.json`
- **Table:**

| Model | Cases passed | Generation tok/s | Prompt tok/s | On GPU at 32K | On GPU at 64K | Failed cases |
|---|---|---|---|---|---|---|
| qwen3.5:4b | 9/12 | 81.4 | 3,143 | 100% | 100% (5.0 GB) | C05 read the test file, not the file in the traceback; C06 searched instead of editing; C07 answered in text instead of calling finish |
| qwen3.5:9b | 11/12 | 19.6 | 1,402 | 76% | 64.5% (8.1 GB) | C12 read payments.py instead of the SDK file the search pointed to |

- **What it means:** both models make native tool calls through Ollama (no calls written as text) and both did the exact
  `str_replace` edit inside an 18K-token prompt. The 9B makes better choices (11 vs 9) but does not fit the 8 GB GPU even
  at 32K, so it generates about 4x slower; at 64K a third of it runs on the CPU. The 4B fits fully at 64K. Both stay in
  the baselines; speed per solved task decides which is the practical default. A first run of this check was wrong:
  C09's prompt was cut by Ollama at 16K context (E-008).

### 2026-11-06 · M2 · Context size vs GPU fit and speed (D-033)

Machine: 8 GB GPU (about 5.4 GB usable by Ollama), 24 GB RAM, about 8 GB RAM free. Ollama native API, `think` off,
model loaded with `num_ctx` set, size read from `/api/ps`; speed = 200 generated tokens, temperature 0.
Scripts: `ctx_probe.py`, `speed_probe.py` (session scratchpad, to be moved to `bench/` with M0).

| Model | num_ctx | Loaded size | On GPU | Generation |
|---|---|---|---|---|
| qwen3.5:4b | 32K | 3.93 GB | 100% | |
| qwen3.5:4b | 64K | 4.99 GB | 100% | 82.5 tok/s |
| qwen3.5:4b | 80K | 6.25 GB | 87% | |
| qwen3.5:4b | 96K | 6.87 GB | 79% | |
| qwen3.5:4b | 112K | 7.68 GB | 71% | |
| qwen3.5:4b | 128K | 8.30 GB | 65% | 24.2 tok/s |
| qwen3.5:4b | 256K | 13.30 GB | 38% | (needs more RAM than is free) |
| qwen3.5 9B (`latest`) | 16K | 6.14 GB | 84% | |
| qwen3.5 9B | 32K | 6.74 GB | 78% | 20.6 tok/s |
| qwen3.5 9B | 48K | 7.43 GB | 70% | |
| qwen3.5 9B | 64K | 8.05 GB | 65% | 13.4 tok/s |
| qwen3.5 9B | 128K | 10.55 GB | 47% | 9.6 tok/s |

**Reading:** the 4B stays fully on the GPU up to 64K; past that it spills and slows about 3.4x. The 9B never fits the
GPU, so its largest context that fits in RAM (128K) costs little extra speed (13.4 to 9.6 tok/s). Chosen: 4B at 64K,
9B at 128K (user, 2026-11-06). Prompt-processing speed at full context is not measured yet.

### 2026-11-07 · M2 · Compressed context memory: flash attention + q8_0 KV cache (D-039)

Same machine and method as above (`ctx_probe.py`, 200 tokens, `think` off), Ollama 0.40.13 with the user-level
settings `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` (were unset).

| Model | num_ctx | Loaded size | On GPU | Generation |
|---|---|---|---|---|
| qwen3.5:4b | 128K | 6.7 GB (was 8.30) | 87% (was 65%) | 27.0 tok/s (was 24.2) |
| qwen3.5:4b | 256K | 10 GB | 52% | 14.7 tok/s |
| qwen3.5 9B (`latest`) | 128K | 9.5 GB (was 10.55) | 58% (was 47%) | 10.8 tok/s (was 9.6) |
| qwen3.5 9B | 192K | 11 GB | 49% | 8.9 tok/s |
| qwen3.5 9B | 256K | 12 GB | 43% | 8.0 tok/s |

**Reading:** the 9B now loads at its full 256K context (it did not fit in RAM before), at a cost of about 25% speed
against 128K. Free RAM with the 9B loaded at 256K was about 1.1 GB, so other heavy apps should be closed during runs.
The 4B gains GPU share but still spills at 128K, so its speed barely moves. Chosen: 9B at 256K, 4B stays at 128K
(user, 2026-11-07). Answer quality with the q8_0 cache is not measured yet; the next Level 01 run on each model checks it.

### 2026-11-06 · M1 · First playground run: level 01 (snake), CodeMitra core loop

`python scripts/run_level.py levels/01-snake --builder codemitra --model qwen3.5:4b --max-steps 30` (codemitra-playground),
commit a5cf5c7 + 97041d3, qwen3.5:4b at 128K, thinking auto, plan run task by task (`codemitra solve --plan`).

| Task | Model calls | Tool calls | Result |
|---|---|---|---|
| T1 state | 5 | 6 | passed (4 tests) |
| T2 moves | 6 | 7 | passed (4) |
| T3 food | 4 | 5 | passed (2) |
| T4 game over | 4 | 5 | passed (2) |
| T5 API | 3 | 5 | passed (3) |
| T6 web page | 6 | 9 | passed (2) |

Total 428 s. Visible tests 17/17; visible + hidden 71/72: **not passed**. The miss:
`test_food_never_lands_on_the_snake[0]`: in `step()` the model calls `place_food()` before inserting the new head,
so the new food can be placed on the cell the head is moving into (1 of 40 seeds). No fresh rounds, rollbacks,
text tool calls or model errors were needed. Result file: codemitra-playground `results/01-snake/20261106-1950-*.json`.

## Result template

```markdown
### <date> · <milestone> · <what was measured>
- **Commit:** <sha> · **Models:** ... · **Agents:** ... · **Runs:** N
- **Table:** ...
- **What it means:** one paragraph, including what did not work.
- **Kept / dropped:** for experiments.
```

## 2026-11-08 Model screen for the roles (D-051): first attempt void
- **Run:** `bench/model_screen.py --models deepseek-r1:8b qwen3.5:latest --ollama :11434` (12 tool-call cases).
- **Result: void, not a model result.** Ollama was updated mid-run (0.40.13 → 0.40.15, needed by mimo-v2.6:9b), so
  cases from deepseek C04 and all of qwen3.5:latest failed with "connection refused" (marked infra by the screen).
- **Signal to check:** before the update, deepseek-r1:8b's C01-C03 each hit the 600 s limit (thinking by default, no
  think setting sent; a stuck "Stopping…" 9B may have held memory). The screen now takes `--think on|off` so each
  model is tested the way its role runs it; re-run started on a fresh Ollama (builders: qwen3.5:latest, mimo-v2.6:9b;
  planner: deepseek-r1:8b with thinking on).

