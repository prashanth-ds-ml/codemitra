# How CodeMitra works today: flows, loops, tools, MCP servers

Written from the code on 2026-12-06 (commit 1084ff2). This is the reference for what exists **now**; the design docs
([BEHAVIOUR.md](archive/BEHAVIOUR.md), [PHASES_AND_ROLES.md](archive/PHASES_AND_ROLES.md), [PIPELINES.md](archive/PIPELINES.md),
[ONE_AGENT.md](archive/ONE_AGENT.md)) describe plans, some built, some not. When code changes a flow, a tool or a server,
update this page in the same commit.

Two kinds of work:
- **Fixed flow:** code decides every step and when it is done; the model only writes code or text inside a step.
- **Loop:** the model decides the next tool call; code guards it (budgets, finish gate, loop guards).

The research behind the split (D-096): fixed steps beat a free loop for 4-9B models (Agentless 48% vs 28-34% on the
same Qwen3-32B). Which one wins on **your** tasks is not measured yet: that is the D-095 run.

## 1. From your message to an answer (the chat, in this order)

| # | What you type | Where it goes | Model call? |
|---|---|---|---|
| 1 | `! <command>` | runs in your shell, in the project | no |
| 2 | a plain one-command request: "push it to github", "pull the latest", "undo that", "undo everything", "run the tests", "run it", "open the app" (`intent.quick_command`; only the verb plus filler words); "run it with data.csv" (`try_app.args_request`, W6) | `/push`, `/pull`, `/undo`, `/undo all`, `/test`, `/try`, `/try data.csv` | no |
| 3 | a `/command` | the command (section 5) | only `/review`, `/commit --generate`, `/fix`, `/compact` |
| 4 | `codemitra <cmd>` typed in the chat | a hint: run it in another terminal | no |
| 5 | "where did we stop?" | **resume brief** from the records | no |
| 6 | a bigger request given as an instruction ("build a … app", "can you add …", "i need a …"), a pasted spec, `/plan <task>`, or a yes to the build offer after an idea that was talked through | **plan first** (flow C) | yes |
| 7 | a change request that reports a bug (a pasted traceback or error; fails, crash, wrong result, …) | **debug flow** (flow D); if it does not fit, row 8 | yes |
| 8 | everything else, in the default "phased" architecture (role chat) | **phased chat loop** (loop 1): small talk and mails are answered by its decide call without a phase; questions take the read-only look phase | yes |
| 9 | small talk, a mail, a summary, a general question, with `architecture = "router"` | **one reply**: one call, no tools, thinking off | 1 call |
| 10 | a question about the code, with `architecture = "router"` | **explain**: read-only tools, 6 steps, then answer | ≤ 6 |
| 11 | anything else with the router architecture, or another role (`/role`) | **router chat loop** (loop 2) | yes |

The request kind (rows 5-11) comes from rules in `app/core/intent.py` (`classify`), not from the model: instant and
predictable. A bigger request that is not an instruction ("i am thinking …", "what if we …", "i want to build …") is talked through first and ends with an offer (D-108, `intent.instructs`). `/do <task>` skips planning (row 11's loop, with tools).

**Notes sent with the message (D-104 C):** the phased chat's system prompt no longer carries "About you" or the
mail-drafting rules (~1,650 characters, ~410 tokens off every call, measured). `app/core/knowledge.py` puts them next to a message that
asks for them, by words only: "what can you do", "tell me about yourself", "what is CodeMitra" (not a bare "hi
mitra" or "what about you"); "draft a mail", "whatsapp", "reply to". They go into the decide call and the phase
after it, each recorded as a `knowledge` row. The `one` architecture keeps both blocks in its prompt.

## 2. Fixed flows

| Flow | Starts on | Steps (code decides each) | Done when | Code | Decision |
|---|---|---|---|---|---|
| **A. Quick commands** | rows 1-3 above | push: fetch → preview (what, where, as whom) → you say yes → `git push` (never forced); pull: fetch → fast-forward only, else stop with the reason; undo: CodeMitra's last change set back; test: the focused project's tests; `/new <name>` (W7): kind (Python script / Streamlit app / Python package) → folder (Enter = a sibling of the current project; inside a folder of projects) → the plan shown (folder, `git init`, `.venv` with `uv venv` + pytest installed with uv, `.gitignore`, README, pyproject.toml, a starter file, one test, first commit) → Enter = go → the test must pass → first commit (local; no GitHub repo) → the chat's focus moves into it when it is inside the chat's folder, else it says to start CodeMitra there; `/add <library>` (W7): preview (the project's .venv and pyproject.toml or requirements.txt; a missing .venv is made with `uv venv`) → y/n, default no → `uv pip install --python <.venv>` → listed in the file, its encoding and line endings kept; pyproject.toml is written only when the result reads back as the old file plus this one entry, else it stays as it was and the answer says "installed, but not listed" (E-300, E-301); unattended nothing is asked, so `/add` adds nothing and `/new` stops after the files and `git init`, before any install (E-304) | the command's own result | `core/github.py`, `main._cmd_github`, `/undo`, `/test`, `commands/run_new.py` (`cmd_new`, `cmd_add`), `core/libs.py` | D-099, D-100, D-111 |
| **B. `/try`** ("run it") | row 2 | find how the project starts (a Streamlit file; main / app / run / gui / `__main__.py`; a script named after the folder or with a `__main__` block; a package's `__main__`; package.json dev / start; such a script one folder down, e.g. `gui/`; index.html; several → you pick once; none → you are asked how it starts and it is remembered in `.codemitra/project.json`, W6); extra arguments (`/try data.csv`, "run it with data.csv"; `/try -` = none) and the start used are remembered there as the last run, which a bare `/try` repeats (saved after the run, only when the command started and holds no secret; a saved start that no longer starts is forgotten, E-308, E-313); "run it with ..." counts only when every word looks like an argument (E-307); an app from an earlier `/try` that still runs is asked about first (E-306); Ctrl+C while watching ends the app (E-305); a web page is then loaded in a headless browser (E-220) → start it in its own Python → watch: a script 8 s, a server (Streamlit, uvicorn / flask / an http server, npm dev / start) until it prints a ready line or its URL answers, up to 30 s → a library the project's .venv lacks (a crash, an error printed while it runs or while its page loads, Streamlit itself; E-309): "Install <lib>? y/n" (default no), yes = uv into the .venv and one rerun → report: ended (exit + output) / still running (a window or server stays open, log path) / crashed; a traceback is offered to the debug flow; a window app (Tkinter, pygame, Qt, ...) still running: "Does it look right? y/n", a no + your words offered to the debug flow; every answer is a record row (`looks_right`, `try_install_offer`, `try_stop`); at exit an app it left running: "<name> is still running. Stop it? y/n" (default no). Unattended (no terminal): nothing is asked, every y/n is no, "looks right" is recorded as "not checked" | the report | `core/try_app.py`, `commands/run_new.py` (`cmd_try`, `stop_at_exit`) | D-100, D-111 |
| **C. Plan first** | row 6 | spec written by the planner (criteria + their checks; files kept in one project folder) → **you approve** (Go / Change / Save / Cancel) → missing libraries offered for install → step runner (below) → every criterion re-checked → "you check" criteria asked → evidence report | all tasks' checks pass, criteria re-checked | `core/planner.py`, `core/specs.py`, `main._plan_first` | Stage 2, D-086 |
| **C1. Step runner** | inside C, `/run`, `solve --plan` | LangGraph graph with SQLite checkpoints; per task: its check must fail first (else it tests nothing) → the tool loop builds it → its check → earlier tasks' checks; a failed task re-planned once, smaller; below 3 GB free RAM it pauses before the next task: in the chat you choose go on anyway / make room (`/free`) / stop; unattended it stops for `--resume` | each task's check + the full tests | `core/plan_lc.py`, `core/loop.run_plan` | D-086, E-214 |
| **D. Debug flow** | row 7, or a crash in `/try` | the project's tests run → **a test already fails** that leads to project code → flow E; **all pass** → the model writes ONE reproduction test from your report (it sees your report, the functions your traceback went through, the project's functions, how its tests import it) → code runs it: accepted only if it fails for the reported reason (your error's name; an assert for a wrong result), 2 tries, else nothing is left and the normal chat takes over → flow E from that test → the test stays as a regression test | a fresh full test run passes | `core/debug_flow.py`, `main._debug_first` | D-100 |
| **E. Fix flow** | inside D; `solve` on a fix task (fix/bug/fails/...) with a failing test, by default since D-103 (`--loop` skips it); `solve --flow` when a test fails | tests (code) → locate: the traceback and the names the failing test calls lead to ≤ 4 functions (code) → the model writes the fixed function(s) whole → code puts them back; refuses no change, a repeat, a broken file or a test edit → tests; an attempt that does not make fewer tests fail is taken back → up to 4 fixes → done or stuck with a report. Each reply starts with `Cause: …`; from the first failed attempt the debug journal (`.codemitra/debug.md`: hypothesis / change / result) is in every next prompt, and after 3 failed attempts the next one must step back (D-109 C2, `core/debug_journal.py`) | a fresh full run passes; the model never decides | `core/fix_flow.py` | D-096 |
| **F. Build flow** | `solve --flow`, a one-file task with no failing test | interface read from the starter file (names, arguments) → the model writes the whole file → interface check → tests (anchors quoted in the task are the trusted ones) → repair ≤ 3 | tests pass, fresh run | `core/solve_flow.py` | D-094 step 3 |
| **G. Learning round** | only `codemitra improve` / `codemitra improve --chat` (you start it) | lessons first (W8): each CodeMitra lesson waiting (`fix_memory.pending_lessons`) shown with its evidence, you approve / reject / skip; approved ones go into the prompt next to the kept rules (`harness.apply_prompt`, the newest 2, 200 characters each, in the budget test) → the summary of top problems when one is due (20 new runs or 7 days since the last, `~/.codemitra/improve_state.json`): counted by code from the project's and the central run logs (runs by workflow and outcome; failed / stopped runs, `no_progress_stop`, `fix_refused`, `tried`, failed test runs, questions answered no, "looks right?" no), ranked, with example run ids (`codemitra improve summary` any time) → with `--chat`: review: each new signal shown with the failures around it, you mark learn / bug / skip → you pick one problem from the summary (or none) → propose one rule from the "learn" ones and the problem → `codemitra score` judges it on held-out cases, 3 repeats of the cases that changed → kept only if the case gate passes AND after - before (mean pass rate) is above the noise band (the larger spread of the two arms over 3 repeats, at least 0.03, E-315) → every round, kept or dropped, is a row of `~/.codemitra/rounds.jsonl` (problem, change, by model / user / claude, before, after, repeats, noise, kept, reason; the benchmark `codemitra improve` too, one run, noise 0.03); `codemitra improve rounds` lists them and writes `results/improvement.csv` (round, date, change, before, after, kept) for the README chart; a kept rule marks its signals used; `harness revert` reopens them. At chat start: a line when 5 lessons wait or a summary is due | the score gate + the noise band | `core/signal_review.py`, `core/improve_chat.py`, `core/improve_summary.py`, `core/improve_rounds.py`, `commands/learn.py` | D-098, D-111 W8 |
| **H. Night run** | `/run plan.md 4`, `codemitra night` | flow C1 in the background, up to the hours given; a report at the end | the plan's checks | `core/night.py` | I-16 |

## 3. Loops (the model picks the tools) and their guards

| Loop | Where | Tools | Budget |
|---|---|---|---|
| **1. Phased chat** (default) | row 8 | a decide call picks one phase: `look_at_code` (list/read/search/run_tests/package_info/use_skill, change nothing), `look_up` (web_search, fetch_url; entering it runs the first web_search in code, D-108), `make_change` (all chat tools), `propose_plan` (no tools: hands the request to flow C) | 40 steps (`chat_max_steps`); explain 6 |
| **2. Router chat** (`architecture = "router"`, another role, `/do`) | row 11 | all chat tools of the mode (section 4) | 40 steps |
| **3. Solve loop** | `codemitra solve "<task>"`, each task of C1 | the solve tools (section 4), `finish` to end | 20 model calls (`solve_max_steps`) |
| **4. `/fix <cmd>`** | `/fix pytest -q` | runs the command: passes → nothing to do; failing pytest tests that reach project code → the fix flow (E); any other failure → the solve loop with your command as the test (E-217) | fix flow: ≤ 4 fixes; loop: bounded rounds |

Guards on the loops (code, not prompts):
- **Finish gate:** "done" is accepted only when the tests CodeMitra ran pass, the files the answer names exist and
  the JSON it wrote parses, in the chat and in `solve` (D-102 P1); a "tests pass" claim needs a run after the last
  change (D-102 P2, chat); a long request is shown again once (chat; in `solve` outside a plan, behind `CODEMITRA_LOOP_EXTRAS`); a missing library
  is the environment, not a failure (Stage 2.4). Files the task or a plan task's `- Files:` line names must exist,
  and a file the answer says it changed or created must show a change since the task or turn began (D-104 B1,
  `task_files`, `named_unchanged`; each sent back once). `solve`'s result carries `verified` (what a test run after
  the last change showed) and `not_verified` (files changed after it), printed under the Done line (D-104 B2; the
  fix and build flows too, from their final test run, 2026-12-09).
- **Wrong-type arguments:** before any tool call runs (solve and chat, native or text calls), `app/core/argfix.py`
  fixes the types from the tool's schema ("5" -> 5, "true" -> True, a JSON string -> list or dict, a number -> a
  string, one string -> [string]); each fix is an `arg_fix` row; anything unclear is left to the tool's error (D-104 B3).
- **Anti-loop ladder:** 3 failures of a tool → change strategy, and edit_file is turned off for the round (write the
  whole file, D-102 P5); the same error 3 times, even with other calls between → "stop retrying this approach"
  (P6); the same web search in other words 3 times → web_search off until a file is written (P7; a write resets the counts but does not turn search back on: it stays off until the turn or round ends); 5 calls in a row
  → nudge; 8 with 4 identical → disable; repeated reads blocked; 4 edits of one file without progress → "find the
  root cause" (Stage 2.5). A turned-off tool's message says where the task stands (files changed, last tests, P9).
- **Empty replies (solve):** a reminder, then a fresh round with the facts, then stop; an unclosed `<think>` counts
  as empty (D-102 P8).
- **Cut-off tool calls (solve):** a call Ollama cannot read, or one cut at the output cap, gets its cause ("write it
  in parts" or "the same call fails again") instead of a blind retry, up to 3 per run (D-102 P3). The chat had this.
- **Text tool calls:** JSON, `<tool_call>`, the Qwen XML form (not inside a ``` fence; HTML entities decoded when the
  value has no raw tags) and `read_file(path="a.py")` when it is the whole reply (D-102 P10, P11).
- **Long output:** run_tests and run_command keep the first 1/5 and the last 4/5; the full output goes to a file in
  `.codemitra/output/` the model can read (D-102 P13).
- **Stream guard:** a repeated paragraph in the thinking or the answer stops the call; re-asked with thinking off
  (D-094 B1-B3, D-097).
- **Stuck guard (solve):** repeated calls or cycles, no new passing test, two strikes, a "stuck at X" report (D-094 C).
- **Edits:** a no-op edit is an error; an edit that breaks Python / JSON / TOML / YAML is refused and the file kept; a
  missed edit shows the closest real lines, or says the difference is only spaces inside the lines (D-095, D-097,
  D-102 P12).
- **Output cap** fitted to the room left in the context; the model sees its calls left (D-095; the chat only in its
  last 5 calls, D-102 P4).
- **Evidence report** after every change: what changed (path:line), what ran, what is not checked (Stage 2.6).
- **Unverified claims** ("all tests pass" with no run behind it) are flagged (E-110).
- **Project rules** (D-109 C1, `core/rules.py`): `.codemitra/rules/*.md`, a first line `paths: <globs>`; a read/write/
  edit/append of a matching file carries the rule's text in its result, once per turn (chat) or per run (solve).
- **A yes to an offer** (E-332): the planner's task is the offer, with the discussion and the project folder
- **The end of a build** (E-333, E-334): the tests of the spec's own project folder(s), then every criterion; "done" needs
  the steps, those tests and the criteria. A spec with a known problem is repaired first (E-335)
- **A stuck turn, chat** (E-324): 3 failing rounds without fewer failing tests, or 6 in all, end the turn by code
  (`loop_guard`, check `no_progress`). A hanging run names the test and the line (E-323)
- **"Tests pass" without a run, chat** (E-327): the tests run once (45 s at most) before the answer is judged
- **Tests after a change, chat** (D-109): a failed round is written to the debug journal and the next note carries it
  and asks for a `Cause:` line (C2); the first passing run checks once that the turn's new test files fail on the code
  before its source changes, in a temporary copy; a test that passes there is named to the model (C4,
  `core/fail_first.py`).
- **"I am blocked"** (D-109 C5): the change phase's finish gate accepts it only for a user decision, a tool failure
  outside the code (network, permission, credentials, quota, disk) or the same failure three turns running; otherwise
  the reason goes back and the turn goes on (`blocked` rows).
- **Record rows** carry `source`: user / tool / model / harness, from the row kind (D-109 C5, `loop.source_of`).
- **Compaction** when the context fills; the plan is put back word for word (Stage 2.7). Before it, if a bigger context fits free memory comfortably (laptop only, no num_ctx in codemitra.toml), a menu asks to grow for the session instead (D-107, `status_model._offer_bigger_context`).
- Always on since D-103 (published evidence, ROADMAP D-103), in `solve` only (the chat has none of the three): only the last 5 tool outputs stay, a repeat read of an
  unchanged file gets a note, a failing test run starts with the failure capsule (D-097).
- Behind `CODEMITRA_LOOP_EXTRAS=1`, off (D-103): the diff review before done (D-097), the long request re-read in
  `solve` (D-102 P1).

## 4. The model's tools

| Tool | Chat (ask / auto-edit) | Chat (plan mode) | Solve | What it does |
|---|---|---|---|---|
| `list_files`, `read_file`, `search`, `package_info` | ✓ | ✓ | ✓ | read the project (big files as an outline); which version of a library the project's Python has |
| `make_dir`, `write_file`, `edit_file`, `append_file` | ✓ | | ✓ | change files (ask mode asks first; `/undo` takes them back) |
| `delete_file` | ✓ | | ✓ | delete a file or a whole folder: always asks (also in auto mode), a move into `.codemitra/trash/`, checked on the disk, `/undo` moves it back; nobody to ask = nothing deleted (D-121) |
| `check_code` | ✓ | | ✓ | lint before running (undefined names, syntax) |
| `run_tests` | ✓ | | ✓ | the project's tests, structured result |
| `run_command` | ✓ | | | one command in the project folder (no pipes); risky ones ask; a command that may write is backed up first, so `/undo` takes it back (D-104 B4: git snapshot + copies of untracked files; over 2,000 files or 20 MB no backup, and the result says so; read-only commands skip it) |
| `web_search`, `fetch_url` | ✓ | ✓ | | search and read pages (laptop: Wikipedia, GitHub, arXiv, Hugging Face, Ollama; Kaggle: the whole web) |
| `use_skill` | ✓ | ✓ | | open a skill's SKILL.md |
| `run_plan` | ✓ | | | run a plan file through the step runner |
| `finish` | | | ✓ | end a solve run (goes through the finish gate) |
| phase tools `look_at_code`, `look_up`, `make_change`, `propose_plan` | decide call only | | | pick the phase (loop 1) |

The chat's fixed prompt plus these tool specs: ~2,506 tokens (phased), budget 3,000 (`docs/MODEL_VIEW.md`,
`tests/test_prompt_budget.py`). **No MCP tool is given to the model** (D-101: `mcp_find` / `mcp_call` were sent on
every call and never called in 432 session files).

Roles (`/role <name>`, `core/roles.py`) narrow the tools: planner (read + web), tester (read + write + run_tests),
builder (+ check_code, run_command), debugger (edit, check, tests, command), reviewer (read + check_code), deployer
(read, check, command, tests), reporter (read + write). `chat` has everything.

## 5. Your commands (in the chat)

Questions and work: `/plan <task>` · `/do <task>` · `/run [plan] [h]` · `/night` · `/spec [F-nnn]` · `/review [staged]` (three passes: line by line, removed behaviour, Python pitfalls; each finding with a failure scenario; D-109 C3) ·
`/fix <cmd>` · `/test [cmd]` · `/try [args]` · `! <command>`.
Projects (W7): `/new <name>` · `/add <library>`.
Changes and git: `/diff` · `/undo [all]` · `/rewind` (D-113, `core/rewind.py`) · `/commit [msg] [--generate]` · `/push` · `/pull` · `/github [use <account>]`.
Feedback: `/good [note]` · `/bad [why]` · `/rate <1-5>` · `+` / `-` on the empty prompt.
Session: `/help` (the 12 most used; `/help all` every command, W7) · `/status` · `/doctor` · `/free` · `/model` · `/model use <m>` · `/context [128k|256k|auto]` ·
`/think on|off` · `/mode` · `/project [name|off]` (D-115: the project worked on, in a folder of several) · `/role` · `/compact` · `/clear` · `/resume` · `/copy` · `/logs` · `/report` · `/theme [name]` · `?` (keys) · `exit`.
Starting and updating (D-117, `app/install.py`): the `codemitra` command first compares pyproject.toml with what is installed
and adds what is missing (`uv pip install`, nothing deleted); an install with an older Python is made again by the setup
script. `codemitra update` pulls, then does the same. The chat begins right under your command (D-120).
Leaving (D-113, `core/after_exit.py`): in a terminal, `exit` starts a small background process and closes; it labels how
the answers went, saves the conversation's threads, rebuilds the dashboard and counts the signals to review. With no
terminal the same work runs before leaving. If it cannot run, the next start catches the threads up.
From Enter to the end of a turn one live line is on (E-320). While it works (D-113, `ui/work.py`, `ui/keys.py`): one live part (steps, what runs now), with the input box and the
status line under it (D-114, `ui/box.py`), on the window's last rows (D-116, `ui/bottom.py`); `run_plan` sends
`task_end` when a step ends. Every question first moves the keys typed before it to the next message.
Add-ons: `/mcp …` · `/skills …` · `/kaggle …` · `/rules` (project rules and their files, D-109 C1).
Logged (W9, `commands/run_new.py`): `/try` is one `run` and `/new`, `/add`, `/undo`, `/commit`, `/pull`, `/push` and
`! <command>` are each one `command` in the run log (7b); `/try`, `/new`, `/add` and `/push` end with a handoff note
(7c). `! <command>` runs as typed, never asked, with a `command` row (the command, its exit code). Read-only commands
(`/diff`, `/status`, `/test`, `/logs`, `/help`) write no run and no note. `/doctor` also checks `npx` and `uvx` are
on PATH (fit rule 9): missing is a warning with the install hint, never a failed doctor.
Terminal: `codemitra` + `solve`, `night`, `improve`, `coach`, `score`, `harness`, `trace`, `status`, `report`,
`dashboard`, `share`, `cases`, `practice`, `kaggle`, `remote`, `mcp`, `skills`, `models`, `config`, `logs`, `test`,
`init`, `setup`, `update` (`codemitra --help`).

## 6. MCP servers

MCP servers are **yours and CodeMitra's code's**, not the model's (D-101). You call them with `/mcp call <server>
<tool> {json}`; CodeMitra's own commands use GitHub's server (`/github`, a new repo from `/push`).

| Server | Built in | State | Runs as | Free tools (others ask) | Used by |
|---|---|---|---|---|---|
| github (GitHub's official, remote) | yes | on | `https://api.githubcopilot.com/mcp/`, token from `gh auth token -u <account>` | `get_*`, `list_*`, `search_*` | `/github` (`get_me`), `/push` with no remote (`create_repository`), `/mcp call` |
| git (reference server) | yes | on | `uvx mcp-server-git` | status, diff, log, show, branch | `/mcp call` |
| context7 (Upstash) | yes | on | `npx @upstash/context7-mcp` | all | `/mcp call` |
| semgrep (official) | yes | on | semgrep's server | all | `/mcp call` (Windows not checked) |
| filesystem, fetch (reference) | yes | off | | | duplicate CodeMitra's own tools (D-049) |
| serena | yes | off | `uvx … serena start-mcp-server` | find/get/list/search/read | later, for bigger codebases |
| aws-docs | yes | off | | | stays off |

Config: built-in defaults (`app/mcp.py` `DEFAULT_SERVERS`) → `~/.codemitra/mcp.json` (yours) → the project's
`.codemitra/mcp.json` (used only after `/mcp trust`). Every call has a timeout and is logged with secrets masked
(`.codemitra/logs/mcp_calls.jsonl`). One GitHub account for the MCP server and git: `/github use <account>`.

## 7. Skills
A skill is a folder with a `SKILL.md` (Claude Code's format): `~/.codemitra/skills/`, the project's `skills/` or
`.codemitra/skills/`. The model sees one line per skill (~230 tokens for the list) and opens one with `use_skill`;
a skill is text only, nothing in it runs.

## 7b. The run log (D-111 W1)

Every flow writes through one recorder (`core/loop.Recorder`): one JSON line per event in `.codemitra/runs/`, with
`source` (user / tool / model / harness), the schema version, secrets scrubbed (exception names and values kept,
E-283) and a copy in `~/.codemitra/data/runs` (`CODEMITRA_COPY_LOGS=0` turns the copy off, the dashboard's import too, E-314). `core/runlog.py` adds
the shared fields: `runlog.begin` puts `run_id`, `workflow` (chat / change / fix / run / command / improve) and
`backend` (laptop / the remote's name) on every row and writes `run_start`; `runlog.answer` records each question
and your answer (`answer` rows; unattended answers marked); `runlog.end` writes `run_end` with the outcome. Model
calls in the traces carry OpenTelemetry GenAI names (`gen_ai.request.model`, `gen_ai.usage.*`). At chat start the
project's own logs are pruned: older than 30 days, then oldest first above 500 MB; a run goes or stays
whole (record, trace, app logs): failed runs, runs with a signal you marked learn, `criteria.jsonl` and the step
runner's records (`plan*/`, `T1.jsonl`) are kept (E-311); the central copy is never pruned. The scrub also masks
secrets as typed in a command (`--password x`, `curl -u a:b`, `DB_PASS=x`, `postgres://u:p@h`; E-313). A
`.codemitra/.gitignore`, written when there is none, keeps the logs and local state out of git; `rules/`, `skills/`
and `memory.md` stay yours to commit.
W9: Run and Commands write on the chat's recorder through `run_new.begin` / `end` / `logged_command` /
`shell_logged`; their questions (start command, install a library, fix this crash, does it look right, stop it,
make it, add it, push now) are `answer` rows next to the older row kinds (`try_start_asked`, `try_install_offer`,
`looks_right`, `try_stop`, `add_library`, `new_project`), with `about` naming the question.

## 7c. The handoff note (D-111 W2)

`core/handoff_note.py`: a workflow ends with a `Note` written by code (workflow, status done / stopped / failed /
not_checked, title, changed, checked, not checked, next; the model's one "why" line labelled as its view). Saved in
`.codemitra/handoffs.jsonl` (secrets masked, a damaged line skipped) plus a `handoff` row in the run log; shown as a card in plain words, empty lines left out (D-115); the chat keeps the exact 5 lines; `/last` shows the full note. The
chat keeps the last 3 notes of the last 12 hours in mind: they go next to your message with the knowledge notes
(recorded as `knowledge` names `handoff`), never in the fixed prompt.
W9: `/try` ends with a `run` note (ended / still running / crashed / could not start, the command and log file in
`facts`, "Next"); a crash's note carries the traceback and is Fix's bug report (`run_new.crash_report`); a window
app nobody saw is `not_checked`. `/new`, `/add` and `/push` end with a `command` note; the note is shown after the
command's reply.

## 7d. Workflow 3: Fix (D-111 W3)

`core/fix_workflow.py` wraps flows D and E so every fix starts, is recorded and ends the same way. A bug in the chat
(row 7), a crash from `/try` and `/fix <command>` (the command is run once; a failure is the bug report, a pass says
nothing to fix; anything the flow cannot take still goes to loop 4) all go through it:
1. facts: the error signature (`core/fix_memory.signature`: error, normalised message, function) and up to 3 past
   fixes of it from `.codemitra/fixes.jsonl`, newest first; 2. the one-line plan, Enter = go (auto mode and
   unattended runs go on, recorded); 3. a fix branch (`core/workbranch.py`; no git: `git init` offered once, the
   answer kept in `.codemitra/git_offer.json`); 4-7. flows D and E with the past fixes as hints. Flow E now tries up
   to 5 fixes and stops after 2 in a row that do not make fewer tests fail (`no_progress_stop` row); after the first
   such try it runs the failing tests with `pytest -l` and gives the model up to 40 lines of runtime values (the
   evidence step, `evidence` row); 8. `# codemitra-debug` lines removed; 9. a passed fix is saved to the fix memory,
   the last 2 failed tries as "tried, did not work"; hints shown and unused 3 times in a row go stale; 10. the fix is
   committed on the branch, the handoff note saved, and you choose keep (merge, the default) / squash / drop. The
   question names files that also hold your own unsaved edits; drop puts those back as they were. A failed, stopped or
   crashed fix, or one git would not commit, ends on your branch with the changes on disk for `/undo`. The first commit
   of `git init` leaves out secrets, environments and CodeMitra's records (`workbranch.IGNORE`). Plan and read-only
   mode do not start the workflow.
CodeMitra lessons (`~/.codemitra/lessons.jsonl`) are only proposed (`pending`); they count only after your review,
with a reminder at 5 waiting (D-098).

## 7e. Workflow 2: Change (D-111 W4)

Flow C / C1 with the Change rules (`core/change.py`, used by `plan_lc`): every plan task has `- Kind: behaviour`
(its check is written first and must fail; fail-first as before) or `cosmetic` (the project's whole test command is
the check; no fail-first). Each task gets up to 5 tries of the solve loop (now without its own rollback): a try that
passes more of the check is kept and the next one builds on it; a worse one is undone (`T.rollback` of that try);
2 tries in a row without progress stop the task. Done check: files changed outside the task's `- Files:` are put
back and the check runs again; a cosmetic task that changed the logic of a non-test `.py` file (AST compared with
text blanked) is not done. A task that still fails is undone as before and leaves
`.codemitra/reports/change-<task>-<time>.md`: the tries (facts), the best try's diff, the test under "Is this test
right?", and 4 choices (fix plan through Change, fix the test, a one-line hint, drop). Solve has a new tool
`run_script` (a project `.py` file, the project's Python, 120 s, its file changes backed up into the journal;
E-284). The planner asks for the Kind line and a Files line that lists every file.

## 7f. Workflow 1: Chat and the router (D-111 W5)

The tiers in section 1 stay (tier 1 commands, tier 2 rules in `intent.py`, tier 3 the decide call). New in
`core/router.py`:
- **Deletes (D-121, `core/deletes.py`):** "delete X" skips the decide call and the plan. One name fits: code runs
  `delete_file`, the model only tells the result. Several fit: the model asks which one, and code reads your answer.
  `rm`/`del` commands point to the tool; a Python script that deletes runs only after your yes (found by reading it, so
  an unusual one can be missed). "X was deleted" with X on the disk is sent back once, then marked Unverified.
- **Questions (E-355, E-361):** "check which ...", "first tell me ..." stay in the look step.
- **Documents (E-338, E-339):** a request that names a document and no code goes straight to the chat's change step, with
  no plan and outside the trial. In a plan, a step whose files are all documents is built even when its check passes
  already, and is done only when one of them changed. A write called in the look step runs at once in the change step
  when you asked for a change, said yes, or are asked about each write; never after a question.
- **Chat does not edit, except in the small-edit trial.** At every way into the change phase (the decide call, a rule,
  a tool called by name, a look that turns into a change; `chat._edit_route`, once per turn)
  `router.edit_arm` alternates "direct" (the change phase, as before: each edit approved in ask mode) and "change"
  (handed to the planner, flow C, plan first). Each edit is an `edit_trial` row and a line in
  `.codemitra/edit_trial.jsonl`; its outcome comes from code at the turn's end (direct) or from the plan run
  (change). After 30 the better arm is kept, or "change" when the success rates are within 0.10.
- **Two jobs in one message** ("add a CSV export and fix the crash"): split by `router.jobs`, shown in order, the fix
  first through the Fix workflow, then the change through plan first (`jobs` row). A pasted traceback is never split.
- **`/do <task>`** is Change with the plan approved automatically (an `answer` row marks it), no longer the old
  "skip planning" path.
- A plan runs on its own branch (`codemitra/change-…`, one commit per passed task; no git: on your files, `/undo`).
  After it you choose keep / squash / leave it on its branch / drop; unfinished work defaults to leave (auto mode
  too). Keep and squash move your branch in git and touch no file; a branch that moved on is never merged. A paused
  plan stays on its branch. A Change handoff note is saved. Plan and read-only mode offer no build.

## 8. Gaps found while writing this (2026-12-06)

| # | Gap | Why it matters | Next |
|---|---|---|---|
| 1 | **Role → MCP server lists are dead config.** `roles.MCP` and `chat.allowed_mcp` still exist and `/role` still says it switches MCP servers, but since D-101 the model gets no MCP tool | `/role` promises something that does nothing | **Fixed (E-216/F-211):** removed; `/role` switches model, tools and thinking. MCP by trigger stays I-44 |
| 2 | **Two fix paths:** `/fix <cmd>` (the older free loop from a failing command) and the debug flow | which one a user gets depends on how they ask | **Fixed (E-217/F-212):** `/fix` takes the fix flow for failing pytest tests, the loop only for other failures |
| 3 | **Loop vs flow never measured on your tasks** | the default is set from others' results, not ours | **Decided 2026-12-08 (D-103) from published evidence:** the fix flow is the default for a fix task with a failing test; the last 5 outputs, repeat-read note and capsule always on; the diff review, re-read and checklist off. The 16 tasks (Trip 3, Neon 3, Brick 10, EVALS I-39) stay ready for when daily use shows the flow failing (~3 h GPU); reasons and revisit triggers in ROADMAP D-103 |
| 4 | **Debug and fix flows: Python + pytest only;** `/try`: Python, npm, static HTML only | JS / other projects fall back to the loop | **Checked 2026-12-06 (E-218):** `/try` missed 4 of the 6 mitra-try apps; fixed, all start now. Every project you use CodeMitra on is Python + pytest, so the flows stay Python-only until one is not |
| 5 | **No UI check:** `/try` sees crashes and tracebacks, not a wrong screen (BEHAVIOUR's "deploy" path) | GUI bugs that print nothing are missed | **Fixed for web pages (E-220/F-215):** a headless browser loads the page `/try` started and reports page errors, failed requests and a blank page, with a screenshot (needs the `ui` extra). Desktop windows (Tkinter, pygame) are still judged by their output only |
| 6 | **A GUI's later errors** (a Tkinter callback error after a click) go to the app log, not back to CodeMitra | you still paste them | **Fixed (E-219/F-214):** on your next message, a new traceback in the running app's log is shown and the debug flow offered, your message as the bug report |
| 7 | **Context size is not fitted to free memory**; the 192K estimate is above the 256K measurement | slow turns when the model spills to CPU | **Fixed (E-221/F-216):** estimates follow the measured points; with no context chosen, the start takes the largest that fits free memory comfortably (else the largest that fits) and says so; `/context` still wins |
| 8 | **Kaggle start re-downloads everything** (Ollama, the model, SearXNG, cloudflared) and keeps no stage timings | slow, and no numbers to fix it with | **Timings built (E-222/F-217):** each start shows and keeps its stage times (`kaggle-starts.jsonl`). The cache (Ollama + the model in a private Kaggle Dataset) needs live runs on your account: on your go, after a few starts show the slow stage |
| 9 | **Design docs still describe `mcp_find` / `mcp_call` and roles with MCP tools** (BEHAVIOUR, ONE_AGENT, PIPELINES) | readers take plans for the current state | each now points here |
