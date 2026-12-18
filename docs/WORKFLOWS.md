# CodeMitra workflows

**Status: design agreed on 2026-12-18, part of v1.0 (D-111); built 2026-12-18 (W1-W8), not measured yet (W9).** The build order and state are in
[ROADMAP.md](ROADMAP.md), "v1.0 workflows (D-111)". What CodeMitra does today is in
[FLOWS_AND_TOOLS.md](FLOWS_AND_TOOLS.md). Each item below says whether it is the same as today or new.

CodeMitra is a coding partner that runs on a small model on your own computer. It has 5 workflows around one chat:
Chat, Change, Fix, Run and Commands. Each workflow is a fixed list of steps, because a small model does much better
following clear steps than deciding everything on its own. The workflows share 4 parts: the handoff note, the run
log, the fix memory and the improvement loop.

## Rules every workflow follows

1. **You see the plan before anything changes.** Reading and answering start at once; any change waits for Enter;
   anything that leaves your computer or installs asks y/n. The one exception is a shell command you type yourself
   with `!`.
2. **Change and Fix work on a separate branch.** Your main code stays untouched until you choose to keep the work.
3. **Code checks the result, not the model.** Tests and checks in code decide whether a step is done, or you do when
   no test can. The model cannot just say "done".
4. **When stuck, it stops and reports.** It never loops forever and never makes a fix you did not approve.
5. **Every workflow ends back in Chat** with a short handoff note, so you can ask about it.

## Words used here

- **Router:** the part that reads your message and picks which workflow handles it.
- **Test / test suite:** code that checks the program does what it should / all the project's tests together.
- **Branch and commit:** a separate copy of the code to work on / a saved point you can go back to. **Squash:** join
  several commits into one.
- **.venv:** a folder with the project's own Python and libraries.
- **Traceback:** the error report Python prints when a program crashes.
- **Handoff note:** the short summary a workflow leaves in Chat. **Run log:** the full record of a run.
  **Fix memory:** past errors with their causes and fixes.
- **Enter = go:** Enter starts the step, `n` cancels, `e` edits the plan first.
- **G1:** our benchmark of 23 build tasks, run 3 times each ([EVALS.md](EVALS.md)).

---

## Workflow 1: Chat (home) and the router

Every message lands in Chat. The router sends it to a workflow only when the message clearly asks for work, and asks
you when it is unsure. When a workflow ends, its result comes back to Chat.

```mermaid
flowchart TD
    M["Your message in Chat"] --> T1{"1. Slash command or quick phrase?"}
    T1 -- yes --> R["Risk check<br/>read only: starts at once<br/>any change: shows its plan, Enter = go<br/>install, push, delete: ask first"]
    T1 -- no --> T2{"2. Does a clear rule match?<br/>traceback to Fix, run it to Run, add to Change"}
    T2 -- yes --> R
    T2 -- no --> T3{"3. Model suggests ONE label"}
    T3 -- unclear --> A["Ask until clear<br/>1 to 3 short questions"]
    A -- your answer --> M
    T3 -- chat --> C["Chat answers"]
    T3 -- change, fix or run --> O["Offer first: Fix this? Enter = go"]
    O -- Enter --> W
    R -- start --> W["Workflow runs, jobs in order<br/>fixes first; Ctrl+C stops safely"]
    C --> B["Back in Chat with the handoff note"]
    W -- done or stopped --> B
```

Tiers 1 and 2 are fixed rules in code; only tier 3 asks the model, and the model can only suggest. If routing fails,
the message stays in Chat. Chat may read code and search the web, but never edits.

**Samples**

| You type | Route | CodeMitra |
|---|---|---|
| `how does the login check work?` | tier 3: chat, read only | reads `auth.py`, answers with `auth.py:42` |
| `add a logout button to the navbar` | tier 2: "add" → Change | `Plan: 1. logout() in auth.py 2. button in navbar.html. Enter = go` |
| a traceback ending in `KeyError: 'qty'` | tier 2 → Fix | `Plan: reproduce with a test, find the cause, fix, run all tests. Enter = go` |
| `the totals in the report look wrong` | tier 3 guesses fix | `This sounds like a bug. Fix it? Enter = go, n = just chat` |
| `make it better` | tier 3: unclear | `Better how? 1) faster 2) looks nicer 3) cleaner code` |
| `add a CSV export and fix the crash on an empty file` | one plan, fix first | `1. Fix: crash 2. Change: CSV export. Enter = go, e = reorder` |
| `push it` | tier 1 | `Push 3 commits to origin/main? y/n` |
| Ctrl+C during Fix | | `Fix stopped at step 6 of 10. Work kept on the fix branch.` |

**Decisions**

- Every change shows its plan first; a clear instruction is not enough to start. *New: today a clear instruction in
  chat can edit at once.*
- Unclear means ask: 1 to 3 short questions with options. It never guesses.
- Two jobs in one message run in order of priority: a fix for broken code first, then the order you wrote them.
- Small edits from Chat are decided by a trial: small edits alternate between "Chat edits directly" and "through
  Change", each logged (size, path, tests, undone or corrected later); after about 30, keep the better path, or the
  simpler one (through Change) if they are close.

---

## Workflow 2: Change

Change handles every code change, from one line to a full feature. Code gathers the context, the model writes a plan,
you approve it, then each task must prove itself with a check before the next one starts.

```mermaid
flowchart TD
    S1["1. Gather context, code<br/>files and functions named, project notes, past lessons"] --> S2["2. Plan, model writes, code checks<br/>ordered tasks, each with files and a check"]
    S2 --> S3["3. You approve the plan<br/>Enter = go, e = edit, n = cancel"]
    S3 --> S4["4. Save point, code<br/>a work branch; each passed task is a commit"]
    S4 --> TA
    subgraph LOOP["5. For each task"]
        TA["a. Write the check first<br/>behaviour change: a test that fails now"] --> TB["b. Make the change<br/>its files only; can run a script"]
        TB --> TC{"c. Check passes?"}
        TC -- yes --> TK["d. Done check, code<br/>whole suite passes, nothing changed outside the task"]
    end
    TC -- no --> RT["Retry while it improves<br/>stop after 2 tries with no progress, max 5; best kept"]
    RT -- try again --> TB
    RT -- no progress --> RP["Stop and report<br/>facts, guesses, the test; you pick"]
    TK -- next task --> TA
    TK -- all tasks done --> S6["6. Final check, code<br/>all tests and every task's check"]
    S6 --> S7["7. Back in Chat<br/>keep commits, squash to one, or drop"]
    RP --> S7
```

**What it fixes from G1:** code gathers context once (half the steps went on looking at files); the best point is kept
(work was thrown away at the step limit); "done" needs the whole suite and nothing changed outside the task (false
done); retries stop when progress stops (endless retries).

**Sample:** `add a CSV export to the sales report` → 2 tasks: behaviour (`export_csv()`, checked by
`test_export_csv`) and cosmetic (a menu label). Task 1's test fails first; try 1 passes 2 of 3 checks, try 2 passes
all, committed. Task 2 passes the existing tests, committed. Chat: `Done: 2 tasks, 2 commits, 18 tests pass. Not
checked: how the menu looks. Keep, squash or drop?`

**Decisions**

- **Test first only for behaviour changes.** Cosmetic changes (text, colours, comments, renames) need only the
  existing tests. The plan marks each task; code treats a "cosmetic" task that changes logic as behaviour.
- **Retries follow progress:** keep trying while each try passes more tests; stop after 2 tries with no progress;
  never more than 5. The best version is kept, a worse one undone.
- **A task that still fails stops with a report, never an automatic fix.** Saved in `.codemitra/reports/`, a 5-line
  summary in Chat. Facts (collected by code) and guesses (the model's, labelled) are kept apart; the test is shown with
  "Is this test right?". Your choices: 1) run the fix plan through Change 2) fix or replace the test 3) give a
  one-line hint 4) drop the task.
- **One commit per passed task, on a work branch.** At the end: keep, squash or drop.
- **A safe "run a script" tool** (project folder only, time limit, output logged). In G1 all 4 spreadsheet tasks
  failed for lack of it (E-284).

---

## Workflow 3: Fix

Fix handles every bug: a pasted error, "X is broken", a failing test, or a crash from Run. A bug is fixed when a test
fails for it before the fix and passes after, with every other test passing; for a bug no test can show, when you
confirm it by eye. The fix is then remembered.

```mermaid
flowchart TD
    F1["1. Collect the facts, code<br/>run it, keep the traceback, look up the fix memory"] --> F2["2. You approve the plan"]
    F2 --> F3["3. Save point: a fix branch"]
    F3 --> F4{"4. A test fails already?"}
    F4 -- no --> RT["Write a reproduction test<br/>no test possible: you describe it or send a screenshot"]
    RT --> F5
    F4 -- yes --> F5{"5. Cause clear?"}
    F5 -- no --> EV["Collect runtime evidence<br/>values at the failing lines + logs; all kept, model sees a slice"]
    EV --> F6
    F5 -- yes --> F6["6. Fix, model then code checks<br/>only the functions the evidence points to; no test edits"]
    F6 --> F7{"7. All tests pass?"}
    F7 -- no --> RY["Retry while it improves, max 5"]
    RY -- try again --> F6
    RY -- no progress --> RP["Stop and report, as in Change"]
    F7 -- yes --> F8["8. Clean up: remove temporary log lines"]
    F8 --> F9["9. Remember the fix<br/>the reproduction test stays as a guard"]
    F9 --> F10["10. Back in Chat"]
    RP --> F10
```

**What is new:** one way to fix instead of four (today: debug flow, fix flow, `/fix <command>`, chat edit with
failing tests); the evidence step (the LDB paper found runtime values help a model find the bug); the fix memory.

**Sample:** `KeyError: 'quantity'` from `inventory.py` → the model writes `test_load_rows_reads_qty`, which fails the
same way → evidence: the header row is `['Item', 'Qty', 'Price']` → `load_rows` accepts `Qty` → 15 of 15 tests pass →
remembered.

**Decisions**

- **A bug no test can catch:** you describe it or attach a screenshot (read only if a vision model is installed). If
  it still cannot be reproduced, the report is marked "not reproduced". A fix you confirm is marked "checked by you,
  not by a test".
- **A project with no tests:** Fix reads the project first, then plans the smallest test setup that fits; nothing is
  created before Enter.
- **Every log is kept; the model sees a short slice.** Temporary log lines (marked `# codemitra-debug`) have no fixed
  limit and are removed in step 8.
- **A quick, obvious error still shows its plan** (one line, one key press).

---

## Workflow 4: Run

Run starts your app, watches it, and says what happened: ended, still running, or crashed. It changes no code and
calls no model. A crash is offered to Fix.

```mermaid
flowchart TD
    R1["1. Find how it starts, code<br/>several: you pick once; none: you tell it, it remembers"] --> R2["2. Ready check, code<br/>the project's .venv; a missing library: install it? y/n"]
    R2 --> R3["3. Start it in its own process<br/>all output goes to the run log"]
    R3 --> R4["4. Watch, code<br/>a web page is checked in a hidden browser"]
    R4 --> Q{"What happened?"}
    Q --> E["Ended<br/>exit code and last output"]
    Q --> S["Still running<br/>web page: check result; window: does it look right?"]
    Q --> C["Crashed<br/>traceback; Fix this? Enter = go"]
    C -- Enter --> FX["Workflow 3: Fix<br/>the crash is the bug report"]
    E --> B["Back in Chat<br/>command, result, log file"]
    S --> B
    FX -- fixed or stopped --> B
```

**Same as today's `/try`:** finding the start, its own process, watching, the headless page check, offering a crash to
Fix. **New:** ask for the start command and remember it (today it says to use `!`); "does it look right?" for window
apps; offer to install a missing library.

**Decisions**

- Scripts are watched for 8 seconds; servers until they say they are ready, up to 30 seconds.
- An app Run started is asked about when you leave: `game.py is still running. Stop it? y/n`
- Extra arguments work: `run it with data.csv`; the command is remembered as the last run.
- Every "does it look right?" answer is logged; a "no" and your words go to Fix.

---

## Workflow 5: Commands

The fixed jobs that need no thinking. Code does them without the model (only `/review` and a generated commit message
use it), so they are fast and always behave the same.

```mermaid
flowchart TD
    C1["1. Recognized, code, no model<br/>/push, or plain words: push it, undo that"] --> C2["2. Preview, code<br/>what will happen, where, as which account"]
    C2 --> C3{"3. How risky?"}
    C3 --> RO["Read only: runs at once<br/>diff, status, test, logs"]
    C3 --> LC["Local change: Enter = go<br/>undo, commit, /new"]
    C3 --> OUT["Push, install, delete: y/n, default no<br/>push, /add"]
    RO --> C4
    LC --> C4
    OUT --> C4["4. Run it, code<br/>never forced; files backed up first"]
    C4 --> C5{"5. Worked?"}
    C5 -- no --> ST["Stop with the reason and one next step"]
    C5 -- yes --> C6["6. Back in Chat, saved in the run log"]
    ST --> C6
```

**The commands:** git (`/diff`, `/undo`, `/undo all`, `/commit`, `/push`, `/pull`, `/github use <account>`); checks
(`/test`, `/review`); workflow shortcuts (`/plan <task>` → Change, `/fix <command>` → Fix, `/try` → Run); your own
command (`! <command>`); session (`/help`, `/status`, `/doctor`, `/model`, `/clear`, `exit`). **New:** `/new` and
`/add <library>`.

**`/new expense-tracker`:** asks the kind (Python script, Streamlit app, Python package) and where → shows the plan
(folder, git repo, `.venv` with uv, `.gitignore`, README, starter file, one test) → Enter → checks the test passes →
first commit → Chat moves into the project.

**Decisions**

- `/help` shows the 12 most used commands; `/help all` the rest (there are about 36). *Why: fewer to learn first.*
- `/new` offers 3 kinds of project. *Why: they cover today's projects; more only when needed.*
- `/new` stays local; the first `/push` creates the GitHub repo. *Why: leaving your computer is a separate step.*
- Undo takes back only CodeMitra's changes. *Why: undoing your own edits by surprise would lose work.*
- `! <command>` runs as typed, and is logged. *Why: you typed it yourself.*

---

## Shared part 1: The handoff note

Every workflow ends with one note, written by code from what really happened. It is shown in Chat (5 lines), saved in
the project, and given to the next workflow as its starting facts (Run's crash becomes Fix's bug report).

```
[fix] done: KeyError 'quantity' in load_rows
Changed: inventory.py, 1 commit on the fix branch
Checked: 15 of 15 tests pass, new guard test test_load_rows_reads_qty
Not checked: sheets with other header names
Next: keep, squash or drop the commit
```

**Decisions:** code writes every fact; the model may add one labelled "why" line. Chat keeps the last 3 notes in mind;
older ones are looked up on request. Saved in `.codemitra/handoffs.jsonl`. The 5-line version shows after every
workflow; `/last` shows the full note.

## Shared part 2: The run log

The full record of every step: your words, the route, the plan, your answers, model calls, commands, checks,
retries, the result. Code writes one line per event, with the same fields in every workflow. Kept in
`.codemitra/runs/` and copied to `~/.codemitra/data/runs`. Read by you (`/logs`, `codemitra trace`), by Fix and the
reports (a slice around the failure), and by the improvement loop (counts across runs).

**Decisions:** full prompts and replies are kept, with passwords, keys and tokens removed (error names are kept;
E-283). Project logs are kept 30 days or up to 500 MB; failed runs and runs marked for learning are always kept. Every
project's log is copied to CodeMitra's folder (one setting turns it off). Field names follow the OpenTelemetry
standard for AI; no server needed.

## Shared part 3: The fix memory

Past errors with their cause and the fix that worked, matched to a new error by code (error type, message and
function), shown to the model as a hint.

```
error:   KeyError 'quantity' in load_rows (inventory.py)
cause:   the sheet's header says Qty, not quantity
fix:     load_rows reads the column by either name
guard:   test_load_rows_reads_qty
```

- **Project fix memory** (`.codemitra/fixes.jsonl`): saved automatically, verified fixes only.
- **CodeMitra lessons** (`~/.codemitra/lessons.jsonl`): mistakes the model makes in any project; each one approved by
  you first (D-098).

**Decisions:** at most 3 past fixes per error, newest first. A hint shown but unused 3 times in a row is marked stale.
Lessons are reviewed when you choose (`codemitra improve`), with a reminder at 5 waiting. Failed fixes are remembered
as "tried, did not work".

## Shared part 4: The improvement loop

How CodeMitra gets better over time, with proof: code counts the top problems in the run logs, you pick one, one
change is proposed and tested before and after on the same tasks, and it is kept only if it beats the run-to-run
noise (in G1 the same version scored 0.49 and 0.51). Every round is recorded with its numbers.

```mermaid
flowchart TD
    I1["1. Collect, code: run logs, your answers, fix memory"] --> I2["2. Summary of top problems, code: counted"]
    I2 --> I3["3. You pick one problem, or skip"]
    I3 --> I4["4. Propose one change: a rule, a prompt line or a step"]
    I4 --> I5["5. Test before and after: same tasks, same model, 3 repeats"]
    I5 --> I6{"6. Beats the noise?"}
    I6 -- yes --> K["7. Keep it, recorded with its numbers"]
    I6 -- no --> D["Drop it, recorded, not tried again"]
    K -- next round --> I1
    D -- next round --> I1
```

**Decisions:** a summary every 20 runs or once a week; anyone may propose a change, every proposal takes the same
test; quick checks on your PC, the full 23-task benchmark on Kaggle; a public README chart of the score after each
kept change, with the dropped changes listed.

---

## How it fits today's CodeMitra (agreed 2026-12-18)

1. **Unattended runs** (`codemitra solve`, `/run`, `codemitra night`, the benchmark): plans approved automatically,
   every y/n answered no (never pushes or installs), "does it look right?" recorded as "not checked", all logged.
2. **Change is built on today's step runner** (`plan_lc`: checkpoints, resume, the low-RAM pause, spec criteria
   re-checked, "you check" criteria), with the new parts added.
3. **Every model step keeps today's guards:** finish gate, argument type fixes, anti-loop ladder, stream guard,
   refused broken edits, output cap, compaction, project rules, the "blocked" rule, fail-first.
4. **Tools per step:** Chat: read, search, web, `package_info`, skills, no writes. Change: Chat's + write, edit,
   `check_code`, `run_tests`, `run_command` (the "run a script" tool). Fix: read + whole-function rewrites. Run and
   Commands: no model tools.
5. **`/do`** = Change with the plan approved automatically (logged). **Roles** stay only as the model and tool choice
   inside a step. The `router` / `one` architectures are removed. The one-file build flow is Change's path for a
   one-file task.
6. **Modes:** ask = this design; auto = plans approved automatically, push / install / delete still ask; plan = read
   only.
7. **Undo:** on a work branch `/undo` drops the last task's commit and `/undo all` the branch (after asking);
   outside one, as today.
8. **No git:** offer `git init` once; if no, work without branches on today's snapshots.
9. **MCP:** the model still calls none (D-101). Code may use Context7 docs in Change's context step and Semgrep in
   `/review`; `/doctor` checks `npx` and `uvx`.
10. **Skills:** Change's context step adds a matching skill; Chat keeps `use_skill`.
11. **Kaggle:** every workflow runs the same on the laptop and on Kaggle; the run log records the backend.
12. **Docs and tests:** each workflow updates FLOWS_AND_TOOLS.md in the same commit, has its own tests, and keeps
    the prompt budget test green.

## Build plan

One item at a time, in ROADMAP order (W1-W9). For each: read the code it replaces, build, test (the item's tests
fail on the old code), run the suite, update FLOWS_AND_TOOLS and STATUS, commit. Run (W6) and Commands (W7) touch
the least shared code, so a helper builds them in parallel on its own branch.

## Ideas for later (after v1.0, not part of D-111)

- **CodeMitra as a data analyst:** give it a file and a question; it writes and runs analysis code and answers with
  numbers and charts. Would reuse Run and the "run a script" tool. Open: CodeMitra or Aryabhatta.
