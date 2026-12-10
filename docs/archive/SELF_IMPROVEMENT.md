> **Archived 2026-12-10** (done or parked; see [ROADMAP](../ROADMAP.md) and [STATUS](../STATUS.md)).

# Self-improvement: how CodeMitra gets better as you use it (design, brainstorm 2026-11-07)

Status (2026-12-08): **design notes from the 2026-11-07 discussions; part of "missing" is built since.** Built: run
records (`app/core/runinfo.py`), your `/good` and `/bad` marks (`app/main.py`), the keep/drop gate
(`decide` in `app/core/improve_chat.py`), the coach (`app/core/coach.py`), replay cases (`app/core/cases.py`) and the
D-098 signal review (`app/core/signal_review.py`). The rest is parked by the final plan at the top of
[ROADMAP.md](../ROADMAP.md) (D-104); it comes back after your review of the 40 signals (D-098). The "Have" column below
is as of 2026-11-07. Related plans: [DASHBOARD_PLAN.md](DASHBOARD_PLAN.md) (built, D-041/D-042),
[SESSION_GAINS_PLAN.md](SESSION_GAINS_PLAN.md) (I-7), [HANDOFF_VAULT_PLAN.md](HANDOFF_VAULT_PLAN.md) (I-9, I-10).

## 1. The loop
```
 use ─► 1 record ─► 2 judge ─► 3 find patterns ─► 4 propose a fix ─► 5 test the fix ─► 6 keep or undo
  ▲                                                                                         │
  └──────────── 7 remember (project facts, lessons) · 8 train (fine-tune, later) ◄──────────┘
```
Rule for every stage: **measured, never claimed**. A change counts as an improvement only when the numbers after it
are better on enough turns (20+) or on hidden tests.

## 2. Each stage: what we have, what is missing, how it helps

| Stage | Have (2026-11-07) | Missing | How it helps |
|---|---|---|---|
| 1 Record | step records; full traces with thinking (new sessions); central never-delete store; turn outcome; model + context per turn | CodeMitra code version, machine state, prompt-processing time, wrap-up / compaction / failed calls, crashes (item 0, A5) | every result tied to *which CodeMitra* under *which conditions*: fair before/after |
| 2 Judge | inferred: tests passed/failed, stopped by you, tool failures, retries | **your verdict** (`/good` `/bad`, A4), **your corrections**, **declined edits** (item 0) | ground truth: "answered" does not mean "right" |
| 3 Find patterns | `analyze.py` failure patterns (missing files, no tests after code, interrupted, ...) | patterns from your marks and corrections; "check_code would have caught this" (A2) | fix what hurts you most first |
| 4 Propose | `codemitra improve`: local 9B proposes one rule / tool text / limit for the top pattern | proposals from real-session patterns (E24) | fixes aimed at your real problems |
| 5 Test | A/B on the bench tune half; kept only if more hidden tests pass at <=120% tokens | more levels per kind (D17-20), night runs (D22, your OK) | proven on many tasks before it reaches you |
| 6 Keep / undo | versioned harness, `codemitra harness revert N` | auto-suggested undo when real-session numbers get worse after a change (E24) | bad "improvements" do not stay |
| 7 Remember | `.codemitra/context.md` (hidden from Obsidian); compaction summaries lost | the vault: facts, `remember` / `recall`, summaries, handoffs (B8-B12) | no relearning the same project every session |
| 8 Train | `codemitra report --export-training` | usable turns (needs use + marks), before/after pairs (S3), fine-tune (M7) | the model itself gets better at your work |

Weakest stage today: **2 (judge)**, then **7 (remember)** and the **volume** behind 4, 5 and 8.

## 3. Found 2026-11-07: the running session was on old code
The chat started at 19:18; the store and traces (D-041) were committed at 19:52. That session kept writing its
normal record (merged into the store by hand, 40 lines) but no traces and no outcomes. **A restart (`exit`, then
`codemitra`) loads the new code** (checked: the `codemitra` command imports this repo). Until the code version is
recorded (item 0), the dashboard cannot split sessions before and after such a change.

## 4. Item 0: record everything that helps self-improvement (design)
Small additions to what is already recorded; each has a dashboard view (section 6).

| Signal | How it is captured | Row |
|---|---|---|
| **CodeMitra code version** | short git commit of the CodeMitra repo (+ `-dirty` if uncommitted changes), read once per process with a timeout | `code_version` on `turn_start` / `start` and in trace calls |
| **Machine state** | at session start: model, context, memory-fit verdict, free RAM, free VRAM; per turn: free RAM (cheap) | `session` row; `ram_free_gb` on `turn_start` |
| **Your corrections** | at the end of each turn CodeMitra keeps the content it left in the files it changed; at the next turn start it compares; a file you changed in between is a correction, saved with a short diff (scrubbed, capped) | `user_edit` (author `user`, `of_turn` = the turn it corrects) |
| **Declined edits / commands** | where an edit approval is refused (`_before_write`) and where a command is declined (`ShellResult.denied`), with your reason if given | `declined` (author `user`, tool, path or command, reason) |
| **Calls not traced yet** | the wrap-up call at a step limit, the compaction call, and failed calls (E-044 parse errors, model errors: input saved, reply empty, error text) | trace `call` with `error` / `purpose` (`wrap_up`, `compact`) |
| **Crashes** | the chat's error handler also writes a row (error + last traceback lines), not only `.codemitra/errors.log` | `crash` |
| **Prompt-processing time** (A5) | from Ollama's reply metadata: prompt tokens processed, prompt time, generation time, **load time** (shows model reloads) | on each trace `call` |
| **Your verdict** (A4) | `/good [note]`, `/bad [why]` on the last turn; the last one counts | `feedback` (author `user`, `of_turn`, verdict, note) |

Rules:
- Rows written by you (`user_edit`, `declined`, `feedback`) attach to the turn they judge and **do not** make that
  turn "written by someone else" for training (D-022 is about Claude output, not your judgment).
- Training data: `/bad` and corrected turns are out (kept as "before" for future before/after pairs, S3);
  `/good` turns are usable even without tests (open question 1).
- Nothing is sent anywhere; the store keeps it all (D-041).

## 5. Trends: how CodeMitra changes with use
Two views, both from the store:

**a) By day (or week), usage and health over time** - one row per metric, a small line per metric, the latest
value and the change since the first week:

| Metric | Shows |
|---|---|
| sessions, turns, model steps, tool calls | how much CodeMitra is used |
| tokens in / out per turn, context used (median, max) | cost and context pressure |
| steps per turn, seconds per turn, tok/s, prompt-processing seconds, model reloads | speed |
| tool failures per turn, retries per turn, crashes | robustness |
| tests passed share, finished share (not stopped / interrupted) | results |
| 👍 / 👎, your corrections per turn, declined per turn | your judgment |
| usable training turns (cumulative) | progress to the fine-tune (target 300) |

**b) By CodeMitra version (and harness version), is it improving** - the same metrics per version, so a code change or
a learned rule shows as a before/after. "Not enough data" under 20 turns.

Small inline SVG lines (no chart library), so the page stays one local file.

## 6. Dashboard: what each view adds
Existing: Sessions, Tools, Models, Is CodeMitra improving (by harness version), Training data, Problems, Learned rules,
Improve attempts, Harness history, Playground results.

To add (with item 0, A4, A5 and trends):
- **Trends** (section 5a) at the top.
- **Is CodeMitra improving** grouped by **CodeMitra version · harness version**, with 👍/👎, corrections, declines, tokens
  and tok/s columns (section 5b).
- **Sessions**: machine state on each session line; 👍/👎, corrections and declines on each turn; a project filter;
  all sessions listed (folded), not only the newest 40.
- **Your corrections and declined edits**: per session, with the diff or reason.
- **Crashes**: time, error, session.
- **Models**: prompt-processing seconds and model reloads.
- **What CodeMitra learned**: each rule with its effect since it was added (failures per turn before → after).

## 7. The dashboard link
- Live: **`http://127.0.0.1:8765/`**, always the same, while `codemitra dashboard` runs (Refresh button). If the port is
  taken it says so; `--port` picks another.
- File: **`C:\Users\prash\.codemitra\dashboard.html`**, always the same, rebuilt when a CodeMitra session ends.
- Option (not decided): start `codemitra dashboard` at Windows login (a scheduled task, a few MB of RAM).

## 10. Breaking work down is the key differentiator (user, 2026-11-07)
Evidence: the same 4B scored 71/72 on Level 01 with a good plan and tests, and looped on crashes free-form
(brick breaker). Four parts, all needed:
1. **A good plan** (the weakest spot for a small model): you approve it; plan templates per kind of project from
   levels that passed (experience recall, I-13); a plan of plans for big projects.
2. **Small steps**: each task fits one short context (a few files, one test).
3. **Every step checked**: red-then-green (the test fails before, passes after), so "done" is proven.
4. **Recovery**: retry with the error, then re-plan the step (split it, or fix an earlier one), then "needs help".
Today: 2-4 partly work (`run_plan`, tests decide, fresh rounds). Missing: the planner (`/plan`, plan check) and
re-planning, now first after item 0 and A1-A5 ([FIRST_TWO_WEEKS.md](FIRST_TWO_WEEKS.md)). Measured per kind of
project: tasks passed first try, re-plans, needs help, plan edited by you before approval, and the planner
experiment (hand-written plan vs CodeMitra's own plan on the same level).

## 11. More users (brainstorm 2026-11-07): I-14, I-15 in SCOPE
- A friend's sessions: export on his machine, import into your store under his name; explicit consent, incl. for
  training. The version and machine fields from item 0 keep mixed data comparable.
- A shared knowledge base: only general, reviewed, benchmark-passed lessons; personal and project memory stays in
  each person's vault. Pooled verified turns reach the training target faster, with consent.

## 9. Does the model's reasoning improve with use? And training on usage (brainstorm 2026-11-07)
**The model's own reasoning does not change with use**: Ollama runs fixed weights. What improves with use is
everything around it, so its *effective* reasoning (model + what it is told) gets better:
1. the harness (learned rules, tool texts, limits from `codemitra improve`);
2. memory (project facts, handoffs, lessons in the vault);
3. when it thinks (adaptive thinking, E2);
4. **experience recall (new idea, I-13):** for a task like one solved before (tests passed or 👍, not corrected),
   a short "how it was solved" note is put in the prompt. Learning from examples, no training; uses the vault;
5. a better base model when one comes out (model screen, one command to switch).

**Training on usage data (M7, rules in SCOPE / D-022): yes, planned.**
- Data: only verified turns (tests passed or 👍, no corrections, all CodeMitra, traced), with the thinking.
- Methods: fine-tune on its own verified trajectories (rejection-sampling fine-tuning / STaR style) + learning
  what to avoid from 👍/👎 (KTO, which needs no matched pairs) and before/after pairs (DPO, S3).
- Then: GGUF into Ollama as a new model, model screen + playground hidden tests vs the base model; **kept only if
  it wins on held-out tasks**.
- Limits: mostly teaches behaviour (tool choice, your style, fewer format mistakes); deep reasoning gains need far
  more data than a few hundred turns. The 4B fits a QLoRA run on the 8 GB GPU with sequences cut to ~4-8K tokens;
  the 9B on long traces likely needs a rented GPU (to decide later; D-025 local-only is about running CodeMitra).
  Training on its own outputs can amplify mistakes, hence verified turns only and the held-out test. Check the
  Qwen licence before training (believed Apache 2.0).
- What to do now: restart CodeMitra after updates, use it on tasks with tests, mark turns 👍/👎: every verified turn
  becomes a training example.

## 8. Answers (user, 2026-11-07)
| # | Question | Answer |
|---|---|---|
| 1 | `/good` on an untested turn | **Usable for training**, marked `untested` in the export so a training run can leave such turns out or give them less weight |
| 2 | Trends | **Day by day** |
| 3 | Your corrections | **Store the diffs**: capped ~4K chars per file, secrets scrubbed, never for `.env`-like or binary files, local only (the diff is the "after" half of a before/after pair) |
| 4 | Dashboard start | **Only when you run `codemitra dashboard`** (no auto-start at login) |
| 5 | More trends | By **project**, **model**, **kind of task** (game / site / DB / app / other, from the project's files); two headline numbers: **first-try success** (tests pass, no correction from you) and **time to green** (first code edit to tests passing) |
| 6 | Experience recall (I-13) | **Open, think it through**: how "similar" is judged, stale solutions, a wrong lesson repeated, token budget |
| 7 | Training and domain reasoning | Corrected together: Research Desk MCP + the vault add **knowledge and context** (better in the domain from day one, no change to the model); training on verified usage changes **behaviour in the domain** (stack, conventions, tool choice, fewer repeat mistakes: a narrow reasoning gain); much harder tasks than the base model can do are not expected from a 4B/9B and a few hundred examples: they come from `/plan` breaking work into tested steps. Knowledge + behaviour + structure together; held-out domain tests show what each adds |

## 9. Does the model's reasoning improve with use? And training on usage (brainstorm 2026-11-07)
**The model's own reasoning does not change with use**: Ollama runs fixed weights. What improves with use is
everything around it, so its *effective* reasoning (model + what it is told) gets better:
1. the harness (learned rules, tool texts, limits from `codemitra improve`);
2. memory (project facts, handoffs, lessons in the vault);
3. when it thinks (adaptive thinking, E2);
4. **experience recall (new idea, I-13):** for a task like one solved before (tests passed or 👍, not corrected),
   a short "how it was solved" note is put in the prompt. Learning from examples, no training; uses the vault;
5. a better base model when one comes out (model screen, one command to switch).

**Training on usage data (M7, rules in SCOPE / D-022): yes, planned.**
- Data: only verified turns (tests passed or 👍, no corrections, all CodeMitra, traced), with the thinking.
- Methods: fine-tune on its own verified trajectories (rejection-sampling fine-tuning / STaR style) + learning
  what to avoid from 👍/👎 (KTO, which needs no matched pairs) and before/after pairs (DPO, S3).
- Then: GGUF into Ollama as a new model, model screen + playground hidden tests vs the base model; **kept only if
  it wins on held-out tasks**.
- Limits: mostly teaches behaviour (tool choice, your style, fewer format mistakes); deep reasoning gains need far
  more data than a few hundred turns. The 4B fits a QLoRA run on the 8 GB GPU with sequences cut to ~4-8K tokens;
  the 9B on long traces likely needs a rented GPU (to decide later; D-025 local-only is about running CodeMitra).
  Training on its own outputs can amplify mistakes, hence verified turns only and the held-out test. Check the
  Qwen licence before training (believed Apache 2.0).
- What to do now: restart CodeMitra after updates, use it on tasks with tests, mark turns 👍/👎: every verified turn
  becomes a training example.

## 8. Open questions (for the brainstorm)
1. `/good` makes an untested turn usable for training, or only tested turns ever count?
2. Trends by day, by week, or both?
3. Your corrections are stored as diffs of your code (scrubbed of secrets, local only). OK, or only "file X was
   changed, N lines"?
4. Auto-start `codemitra dashboard` at login: yes / no?
5. Anything else you want to see trending (e.g. per project, per kind of task: game / site / DB / app)?
6. Experience recall (I-13): worth planning, and before or after the vault?
7. Training: 4B locally first, and is a rented GPU for the 9B acceptable later?

## 12. Where self-improvement stands (2026-11-11, v0.7.0)

User: "as we use it, it will improve its harness right and that will resolve these issues right?" Not yet, and not
by itself:

- **Recorded today:** every turn (kind, path, machine, notes version, time to first word), quiet signals (rephrase,
  interrupt, `/undo`, `/copy`), `/good` `/bad`, your edits after a turn, threads.
- **`codemitra improve` exists but is manual and coding-only:** a local model proposes one harness change for the top
  *coding* pattern in the records (tool errors, repeats); the benchmark's tune half (coding tasks) decides. It cannot
  see or prove a conversation fix. The harness is still v0 with no learned rules.
- **Of the 6 misses left after the A/B,** about 4 are rule-type (small talk mentions the project folder; the memory
  answer drifts to the folder's project; no question back when you are thinking; a brainstorm about the code does not
  look first) and a learned rule could fix them; 2 are mostly model accuracy (a date in a summary, a missing detail).

What is missing for "it improves as we use it" (Phase B in BUILD_ORDER):
1. **The judge is `codemitra score`** (behaviour, writing, explain, ideas, coding), not only the coding benchmark.
2. **The proposer reads conversation signals** (rephrases, `/bad`, interrupts) and the score's failed cases.
3. **It runs on a schedule** (nightly or every few sessions), keeps only changes that hold or raise the score, and
   shows you what changed, with an undo.

Next choice for the user: fix the 4 rule-type misses directly (fast, proven by the score), or first wire
`codemitra improve` to `codemitra score` + conversation signals so such misses get proposed and tested automatically.

**User chose both (2026-11-11).** The 4 misses were fixed by hand (E-101). Points 1 and 2 above are built as
`codemitra improve --chat` (D-073): the judge is the quick score's model categories, the proposer reads the score's
failed cases and your signals, one rule per round, kept only with +2 cases and no category lower. Point 3 (a
schedule) is open: it needs your choice of when, since a round holds the GPU for ~20 minutes. The real chat records
are thin so far (25 run files, 3 `/bad`, no rephrase signals): until they grow, the score's failures carry most of
the evidence. `/bad <why>` after a wrong answer is the most useful signal you can give.

## 13. The two layers (D-075, 2026-11-11) · layer 1's "at exit, by itself" replaced by D-098 (§16)

| | Layer 1: CodeMitra by itself | Layer 2: the coach (Claude) |
|---|---|---|
| Runs | at exit, in the background, when 3+ new signals or a queued rule wait | `codemitra coach`, when the header reminds you (7 days / 40 turns) |
| Sees | your signals + the score's failed cases | every recorded turn, flagged ones first |
| Changes | one rule per round, kept only if the score rises (+2, no category lower) | writes a report; its rules go to layer 1's queue; code fixes go to a Claude Code session |
| Where | ~/.codemitra/harness (attempts, queue, auto logs) | ~/.codemitra/coach (reports, digests) |

You no longer copy conversations into Claude Code: the records hold them. Still paste what the screen looked like
(layout problems are not in the records).

## 14. CodeMitra learns by itself first; a coach only guides (D-082, 2026-11-14) · PLAN, waiting for your go

**Your rule (2026-11-14):** "first of all i want mitra to self improve it self, even after having good amount of logs
and traces ig mitra is not improving then we will introduce coach either you or any frontier model to guide it and
tell what to do but not directly fix it, mitra should go through the guide or things told by the coach or frontier
model and then act based on that and learn."

**What it changes:** today `codemitra coach` (layer 2, D-075) runs whenever you call it, and its rules go straight
into the queue. Under D-082 the order is:

| Step | Who | What |
|---|---|---|
| 1 | CodeMitra alone | Every labelled turn (D-079) from you and friends (D-081, `codemitra share --pull`) is evidence. Each 👎 turn becomes a replay case (the conversation up to it + what a good answer must do). |
| 2 | CodeMitra alone | Its learning round proposes one change from that evidence, tests it fairly (temperature 0, the cases it targets must pass, no other case may fail in all of 3 runs) and keeps it or drops it (with the reason, so it is not tried again). |
| 3 | measured, not a timer | **"Stuck"** = the same kind of mistake keeps coming back: the "same mistake twice" count does not fall over N rounds (start: 3 rounds or 2 weeks with 30+ new labelled turns), or K proposals in a row are dropped. |
| 4 | the coach, only when stuck | A frontier model (Claude Code via `claude -p`, or another) reads the evidence and writes **guidance**: what goes wrong, why it thinks so, what to try, what to check. It writes no code, no rule text and no prompt edits. |
| 5 | CodeMitra | Reads the guidance, makes its own change (rule, prompt, setting; a code change is a proposal you approve), and step 2's test decides. The guidance is kept with the result, so we see which guidance helped. |

**Why the coach must not fix:** a fix written by the coach teaches CodeMitra nothing and hides whether its own loop
works. With guidance only, every kept change is CodeMitra's own, and the records show whether it can act on advice.

**What I would build, in order (each with tests, then a live round):**
1. The fair test (temperature 0, targeted + 3-run regression check). The 3 rules dropped so far fell to noise (§12).
   **Built 2026-11-15** (must-have 7, `improve_chat.decide`): the held-out set is your kept /bad cases ("real"); the
   replay cases of step 2 join it when they exist. A live round waits for free RAM or Kaggle.
2. Replay cases from real 👎 turns (yours + shared), half held out.
3. The "same mistake twice" number and the stuck trigger, on the dashboard.
4. `codemitra coach` becomes the guide: runs only when stuck (or when you ask), writes guidance, never rules.
5. CodeMitra's round reads open guidance and proposes from it.

## 15. Learn properly, prove it, at what cost (2026-11-17) · PLAN, waiting for your go

**Your words (2026-11-17):** "for a proper self improving agent/partner/codemitra i feel we need to have all that helps
it learn better and properly as well as we need to have proofs that it improved", "along with tokens used and time".
On live projects and on personal projects from scratch, not only on a benchmark. One plan for I-31, I-32, I-33 and
the replay set (I-35); §14 (D-082) stays the learning loop inside it.

**Where we are (honest):** measured gain from learning: none yet. Every gain so far came from code fixes; no learned
rule has been kept (§12). Checked 2026-11-17 on all 273 real session logs: ~490 turns, only 32 ran tests (8 passed,
24 failed), 413 just "answered"; ~270 turns have no request kind; 27 verdicts (12 good, 15 bad) and 20 automatic
signals; 0 `user_edit` records (only edits made during a session are seen). Tokens and seconds are on every turn and
every model call (load / prompt / generation time).

### A. Evidence: one task record per piece of work
| Part | Today |
|---|---|
| Request, project, kind (fix / feature / from scratch / question / setup) | kind missing on most turns |
| Snapshot at the start (git commit, else hashes of the files touched) so it can be replayed | missing |
| Turns, tools, laptop / Kaggle | have |
| **Tokens:** in / out per task, per model call, context used at the peak | per turn: have; per task: missing |
| **Time:** wall time; CodeMitra's working time split into model (load / prompt / generation) and tools (tests, commands); **your time** (waiting for you, reading, answering) apart; turns to done | per turn and call: have; tool time and your time apart: missing |
| Checks: tests before and after, the plan's "done when" checks | 32 of ~490 turns ran tests |
| Your reactions: ✓ / ✗, rephrasing, corrections, your edits after it, also after the session (seen at the next start) | during the session only |
| Ending + verified label (✓ done / ✗ failed / ? unverified) and the evidence that decided it | missing (I-32) |
| Mistake tag on a failure (false "done", wrong file, skipped tests, misunderstood, looped, ...) | missing |
| Lessons used on the task (not only the harness version) | version only |

### B. Learning: how it uses the evidence (§14 inside)
1. A failed task becomes a replay case: snapshot + request + a check that decides pass / fail.
2. CodeMitra writes its own lesson from it (`improve`).
3. Kept only if proven: the case passes with it and nothing else breaks in 3 runs (fair test, built 2026-11-15).
4. The relevant lessons are used per task, and the record says which.
5. A lesson that stops helping is retired (built).
6. Stuck (the same mistake keeps coming back): a coach writes guidance only, never the fix (D-082).
Later: a skill library (procedures that worked), best-of-N with tests as the judge, fine-tuning on verified successes.

### C. Proof: three levels, weakest to strongest; tokens and time in each
| Level | What | Better means |
|---|---|---|
| 1. Live report (describes) | per week and per version, by kind: verified success, interventions, turns to done, same mistake twice; **tokens and time per verified task** (median and total), your time per task, Kaggle GPU hours | more verified, fewer interventions and repeats, **fewer tokens and less time for the same kind of task** |
| 2. Replay set (your real failures) | every version re-runs them: fixed since, broke again; tokens and time per case, before vs after | fixed since > 0, broke again = 0, cost not up |
| 3. Held-out exam (I-31) | lessons on vs off, 2-3 repeats, paired per task, learning curve over rounds, frozen control | solved beyond the noise; **tokens and seconds per solved task** compared on the same tasks |

**Claim rule:** "CodeMitra improved" only when levels 2 and 3 show it beyond the noise and level 1 does not contradict
it. A gain in solved tasks that costs much more tokens or time is reported as a trade-off, not as a plain gain.
**Against cheating:** pass / fail from running checks only; CodeMitra never sees the hidden checks; a sample of
"wins" read by hand. Time is compared on the same machine (laptop vs Kaggle reported apart).

### D. Build order (each phase: tests, then a live check; starts on your go)
| Phase | What | Size |
|---|---|---|
| 1. Evidence | task records (I-32) with tokens and time per task (model / tools / your time), snapshot, edits after the session, kind, mistake tag, lessons used | 2-3 days |

**2026-11-17:** Phase 1's task records hang on the spec structure of [SPEC_DRIVEN.md](SPEC_DRIVEN.md) (I-37): a task is a spec task (feature / task / criterion IDs), chat work outside any feature is "unplanned"; build SPEC_DRIVEN S0-S3 as Phase 1.
| 2. Replay set | failures → cases, in the existing fair test, with cost per case | 1-2 days |
| 3. Proof baseline | live report (I-33) + held-out exam generation 0 (I-31), both with tokens and time | 1-2 days + Kaggle hours |
| 4. Learning rounds | generations 1, 2, 3 ... with the curve; coach only when stuck | ongoing |

## 16. Learn only from reviewed evidence (D-098, 2026-12-05)

**What happened:** at exit a background round took the newest 12 signals of all time, reviewed by nobody, and
proposed "when the user says 'why dont', act without asking". Its new evidence all came from one session broken by a
CodeMitra bug (E-208, other projects' tests). A rule cannot fix code, and the score gate cannot catch a wrong rule
whose situation is not in the score set: the gate checks the output; nothing checked the input.

**Why a person reviews, not a filter:** of the 10 real "unhappy" signals, 8 are on turns with no failed tool: the
frustration shows a turn after the cause. The detectors are guesses ("why dont you create a new folder" was a
suggestion). Research on self-improving agents says the same: lessons written from unverified outcomes store errors
as rules, and gating what goes into memory is the guard.

| Step | What |
|---|---|
| Record | unchanged: /bad, +/-, and the detectors (rephrase, interrupt, undo, unhappy) |
| Review | `codemitra improve --chat --review` (or the start of `improve --chat`): each new signal with its turn and the failures around it; you mark learn / bug / skip |
| Learn | a round reads only learn (plus the score's failed cases); one round only when you run it |
| Use once | a kept rule marks its signals used (with its version); a dropped rule leaves them |
| Undo | `codemitra harness revert <v>` reopens the signals of the rules it takes back |
| Bugs | "bug" signals are work for a code fix (Claude Code session or the coach), listed in `~/.codemitra/harness/signal_review.json` |

