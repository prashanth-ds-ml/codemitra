# Changelog

All notable changes, newest first. Versions follow the plan in [docs/ROADMAP.md](docs/ROADMAP.md).

## Unreleased

- **Deleting works, and is safe:** "delete X" asks first, always, and shows how many files go, whether the folder has its own Git history and what still uses it. The whole folder goes or nothing does, and `/undo` brings it back. If two names fit, CodeMitra asks which one.
- A script that deletes files no longer runs without your yes.
- "Deleted" is checked on the disk before you see it; the report says "deleted", not "made by a command".
- No more test files for documents, folders and deletions.
- "Check which one ..." and "first tell me ..." are answered, not turned into work.
- "Tests passed" is not said while another test run of the same turn failed.
- `/context` above 128K says when builds may pause for memory.

## [1.0.1] - 2026-12-24 · Starts right under your command

- **No empty space between your command and CodeMitra:** it starts right under it and the chat fills the window downwards; the input line stays at the bottom. The terminal is no longer cleared at the start.
- Fixed: the grey block behind the choices of a question.
- The start box shows the version (1.0.1), not a commit.

## [1.0.0] - 2026-12-24 · Five workflows, a calmer terminal, an update that does it all

**Updating? Just start `codemitra` now.** It installs what is missing by itself; ignore a reinstall command printed above.

Everything since v0.8.9, the last published release. Version 0.9.0 (below) was never published as a release, so it is part of this one too (D-112). The README's benchmark numbers are from the code of 2026-12-16/17; 1.0.0 itself was not benchmarked again.

### Upgrading from 0.8.x
- Run `codemitra update`. The dependencies changed; the next `codemitra` you start installs the new ones by itself, so ignore the reinstall command the old version prints. If it says it cannot, run the setup script again.
- Python 3.12 is now required (0.8.x ran on 3.11).
- Your settings, notes and sessions in `~/.codemitra` stay as they are. Nothing to move.
- `CODEMITRA_LOOP_EXTRAS=1` now turns on only the diff review and the request re-read. It is off by default.
- The model no longer calls MCP servers itself (`mcp_find` / `mcp_call` are gone). `/mcp` still lists and tests them.

### Changed in the terminal (D-113)
- **✓ and ✗ say how each action went (D-118),** without needing the colour. "Done" is only for a tested change; otherwise it says "Changed 2 files · not tested".
- **A build step is one line:** "✓ Step 1 · 3 tests passed · 38s". The spec question shows the everyday choices, the rest under "More". Shorter Kaggle and error messages.
- **`codemitra update` installs new packages itself (D-117),** also while a chat is open, and an install with an older Python is made again. The setup script offers to close an open CodeMitra first.
- Fixed: the text moves down with the input line when you make the window taller. Fixed: Kaggle's "outdated version" line.
- **Your input line stays at the bottom of the window (D-116),** between its two lines, while you type, while CodeMitra works, under every question and during `/` and `!` commands. The chat scrolls above it. Answers you type go in the same place.
- Esc is shown as the stop key everywhere, except for a `!` command, which has the keyboard (ctrl+c).
- Fixed: `/undo` takes back what a stopped `/fix` changed. Fixed: a second input line after making the window narrower.
- **`exit` closes at once.** The conversation notes and the dashboard are finished by a small background process; no rating question any more.
- The closing line says "Done" only for a change that was not stopped and whose tests did not fail, and says so when tests did not run or do not cover the change.
- Fixed: in a folder with many thousands of files, every message waited while CodeMitra read all of them; code search there now stops after 15 s and says so.
- **Documents are written in the chat, without a plan:** "complete the PRD" writes the text, and a step that writes a document is never skipped.
- **A yes to any offer starts the work,** whatever words CodeMitra used, and text it has written is saved, not refused and written again.
- "What I added" with nothing saved is marked as not true.
- **A build ends with one short card** in plain words: how it ended, what changed, what was checked, what is still open, what is next.
- **A spec is shown as a short card** with any problem in it; "Show the whole spec" opens the full text.
- **The status line shows the project you work on** in a folder of projects, and `/project <name>` switches.
- The start screen is shorter; memory, Kaggle and review notes appear only when they need you. `/status` has the rest.
- Fixed: long lines and your own messages break between words and keep their indent.
- Fixed: "Here's what I found:" is no longer marked Unverified.
- **"Yes" builds what CodeMitra just offered,** in the project you were talking about.
- **"Done" is said only when the project's tests pass and every criterion holds.** Tests that failed before the build too are named as such.
- **After a build only that project's tests run,** never those of the other projects in the folder.
- A spec with a known problem offers "Let CodeMitra fix that first" before building.
- **`/kaggle start` runs in the background:** you keep working, and the status line shows the step and how many minutes it takes. "Ready" now means the address answers. `/kaggle stop` also ends the waiting.
- **A stuck fix stops by itself:** after 3 tries that leave as many failing tests (6 tries at most), it says what fails and asks you.
- **A hanging test is named,** with the line it hangs on, instead of only "timed out".
- An answer that says the tests pass without having run them is checked by running them.
- "Continue" goes on with the work before it, in the same folder.
- While a command runs you see how long it takes, the box stays, and esc stops it. The command gets no keys: use `! <command>` for one that asks you something.
- Fixed: keys typed before a question no longer answer it; a stopped build no longer says "all tasks passed"; ctrl+c at the end of a build no longer closes CodeMitra.

### Added
- **Type while CodeMitra works (D-113):** what you type is shown; Enter lines it up as your next message, ↑ takes it back, esc stops the work. A pasted error message stays one message. (Windows; elsewhere ctrl+c stops, as before.)
- **The box at the bottom stays (D-114):** your input line and the status line (model, mode, context, folder, this machine) keep their place while CodeMitra works, not only while it waits.
- **See what it does (D-113):** one live line ("Editing settings.py · 41s") and, for a plan, its steps ticking off. Files read one after another take one line.
- **A start that knows you (D-113):** what you did last, how it ended and what is next; a suggested next message in grey (Tab takes it); one tip.
- **`/rewind`, or esc twice on the empty line (D-113):** back to an earlier message: its files, the conversation, or both. It says so first when your own later edits would be lost.
- **`/theme` (D-113):** phosphor, light (for a white terminal) or contrast (easier with colour-blind eyes).
- **An easier `/` menu (D-113):** everyday commands first, any part of a name matches, a mistyped command is offered back; `?` shows the keys; `/help all` is in groups; `/rate 1-5`.
- **Five workflows around one chat (D-111, [WORKFLOWS](docs/WORKFLOWS.md)):** Chat (reads and answers), Change (a plan you approve, each task checked), Fix (a bug is reproduced as a test, then fixed), Run (`/try`) and Commands. Each one ends in the chat with a short note: what changed, what was checked, what was not; `/last` shows it in full.
- **Changes and fixes on their own branch (D-111):** in a git project a plan commits each passed task on a `codemitra/...` branch, a fix does the same, and you choose to keep, squash or drop it (a plan can also be left on its branch). Your unsaved and staged edits stay yours.
- **A stuck task stops with a report (D-111):** tries go on only while they help (5 at most); then `.codemitra/reports/` has the facts, the best try and your choices.
- **Fix remembers (D-111):** past fixes of a similar error in the project are shown to the model as hints.
- **`/new <name>` and `/add <library>` (D-111):** a new project (script, Streamlit app or package) with git, a `.venv` and a passing test; a library installed into the project and listed.
- **`/try` asks how your app starts and remembers it, takes arguments, and offers to install a missing library (D-111).**
- **`/help` shows the 12 most used commands**, `/help all` the rest.
- **Unattended builds can run a project script (E-284)**, for example one that edits a spreadsheet.
- **Project rules by path (D-109):** put a rule in `.codemitra/rules/<name>.md` with a first line `paths: app/**/*.py`; CodeMitra gives it to the model when it reads or edits a matching file. `/rules` lists them.
- **A repair remembers what it tried (D-109):** after a failed fix, each attempt's cause, change and result go to `.codemitra/debug.md` and into the next attempt; after three, the next one must step back and look for another cause.
- **`/review` looks three ways (D-109):** line by line, what the change removed, and Python pitfalls, one pass each; every finding names how it fails, and the review says which passes it made.
- **Grow the context instead of summarising (D-107):** when a chat fills its 128K and a bigger context fits the free memory comfortably, CodeMitra asks: grow for this session, or summarise as usual. Never on Kaggle, at most once a session; the next start is back at 128K.
- **`/undo` takes back a shell command (D-104 B4):** before a command that may write, CodeMitra snapshots the project; files the command changed, created or deleted go into the undo journal with their exact old bytes. A project over 2,000 files or 20 MB gets no backup, and the result says so.
- **`/try` starts your real apps (E-218):** a script named after the folder, scripts with a `__main__` block, and apps one folder down (`gui/`, `html/`); asks once when an app starts more than one way.
- **Web pages are checked in a headless browser (E-220):** page errors, failed requests, a blank page, a screenshot. Optional: the `ui` extra (Playwright).
- **A running app's later errors come back (E-219):** shown with your next message, with the debug flow offered.
- **`/fix <cmd>` uses the fix flow for failing tests (E-217).**
- **Kaggle starts show their stage timings (E-222)** and keep them in `kaggle-starts.jsonl`.
- **GitHub, debug flow, quick commands (D-099, D-100):** `/github`, `/push`, `/pull` as your GitHub account; a reported bug is reproduced as a test, then fixed; "undo that", "run the tests", "run it" run at once.
- **`codemitra solve --flow` fixes a failing test in a real project (D-096):** the traceback and the failing test lead to the functions to change; the model writes them whole; CodeMitra puts them back, runs the tests, and tries up to 4 fixes. A one-file task still gets the build flow. The tool loop stays the default.
- **Failing test output in a few lines (D-096):** each failing test's id, the line it failed on, the error lines and the frames it went through.

### Changed
- **The chat no longer edits on its own (D-111):** a change goes through a plan you approve. Small edits alternate between that and direct edits, logged on your machine, until 30 show which works better. `/do <task>` is a plan approved for you.
- **Plan and read-only mode build nothing (E-293).**
- **New tests must test the change (D-109):** when a chat turn changes code and adds a test that also passes on the old code, the model is told that test checks nothing new.
- **"I'm blocked" needs a reason (D-109):** accepted when you must decide something, a cause outside the code stops it (network, permission, keys, quota), or the same failure repeats three turns; otherwise CodeMitra sends it back to keep going. Record rows now say whether they came from you, a tool or the model.
- **Thinking out loud is not a build order (D-108):** "i am just thinking if you can …" or a question about CodeMitra is talked through, ending with an offer; only an instruction ("build …", "can you add …") or your yes to the offer starts the planner.
- **A look-up always searches (D-108):** asking CodeMitra to look something up runs the web search itself before the answer, so it can no longer answer from memory as if it had searched.
- **A faster, calmer start (E-241, E-242):** the model list comes from Ollama's API (no `ollama list` subprocess, the likely cause of a blank start); the Kaggle check waits 8 s at most; the header keeps the folder's name, shows roles only when they differ and the dashboard only when it runs; the tips line is last; migration notes show after the header.
- **The build flow's end line says what was verified (D-104 B2):** like `solve` and the fix flow, from its final test run.
- **The prompts ask to tell checked from assumed (D-105, Qwen Code Q6).**
- **A smaller chat prompt (D-104 C):** "About you" and the mail-drafting rules are sent only with a message that asks for them ("what can you do", "draft a mail"), not on every call.
- **The fix flow's end line says what was verified (D-104 B2):** the final test run, and the files it kept when it got stuck.
- **No "done" about files that did not change (D-104 B1):** a file the task names must exist, and a file the answer says it changed or created must show a change; otherwise the answer goes back once.
- **An honest end line in `solve` (D-104 B2):** under Done, what a test run after the last change verified, and which files changed after it. The prompts ask the model to say plainly what failed or was not run.
- **Wrong-type tool arguments fixed in code (D-104 B3):** "5" for a number, "true" for a yes/no, a list written as a string: converted by the tool's schema before the call, and recorded.
- **`solve` fixes a failing test with the fix flow by default (D-103):** a task that asks for a fix, with a failing test, goes to the fixed steps (locate, rewrite the function, re-run the tests); `--loop` keeps the tool loop. Set from published results (Agentless, Mingbird, little-coder), not a run of ours; reasons in ROADMAP D-103.
- **Leaner tool loop (D-103):** only the last 5 tool outputs stay in full, a repeat read of an unchanged file gets a short note, and a failing test run starts with a short summary of the failures. These no longer need `CODEMITRA_LOOP_EXTRAS`, which now turns on only the diff review and the request re-read.
- **Fewer false "done" in `solve` (D-102):** a file the answer names must exist and a JSON file it wrote must parse, as the chat already did (the long-request re-read is behind `CODEMITRA_LOOP_EXTRAS=1` until measured); in the chat, "all tests pass" from a run made before the last change is sent back.
- **Fewer loops (D-102):** edit_file that failed 3 times in a row is turned off for the round (write the whole file instead); the same error 3 times gets "stop retrying this approach"; the same web search in other words 3 times turns search off; a turned-off tool says where the task stands; two empty replies in `solve` start a fresh round.
- **Cut-off tool calls in `solve` (D-102):** a call cut at the output limit is told to write in parts; an unreadable one is told the same call will fail again; no blind retry.
- **Tool calls written as text (D-102):** `read_file(path="a.py")` as the whole reply runs; XML calls inside a code fence are examples, not calls; `&lt;` in a value is decoded.
- **Long command output (D-102):** the model sees the first 1/5 and the last 4/5, and the full output is saved in `.codemitra/output/` for it to read.
- **Context from free memory (E-221):** estimates follow the measured points; with no context chosen, the start takes the largest that fits.
- **The chat stops a looping or over-long answer (D-097):** the same stream guard as `solve`, and an answer cap that fits the room left in the context.
- **Edits never break JSON, TOML or YAML files (D-097):** refused like a broken Python edit; so is a whole-file write over a file that parses.
- **Tool-loop extras to measure (D-097):** with `CODEMITRA_LOOP_EXTRAS=1`, only the last 5 tool outputs stay, a repeat read of an unchanged file gets a note, the model reviews its diff before done, and a failing run starts with a short summary.
- **Edits that fail say why and never break a file (D-095):** an edit that changes nothing is an error instead of "Edited"; an edit that would make a Python file stop parsing is refused, the file kept, with how it would have looked; an edit whose `old` text is not found shows the closest real lines with line numbers.
- **Thinking that runs long is not lost (D-095):** the thinking cap is 2048 tokens (was 4000) and what was thought so far goes into the re-ask with thinking off.
- **The model sees its budget (D-095):** after each tool result in `solve`: "N model calls left".
- **No silent context overflow (D-095):** each solve call's answer cap is lowered when the prompt leaves less room in the context, and the record says so.
- **Harness fixes against loops and false done (D-094):** Qwen's coding sampling, a stream guard that stops repeating or over-long thinking, a stuck guard with a report, a 20-call budget per solve, `codemitra solve --flow` (opt-in fixed flow), and new numbers per Polyglot run.

### Fixed
- **Found by the v1.0 review (E-286..E-296):** dropping work puts your own unsaved edits back; ctrl+c in a fix or plan returns you to your branch, with `/undo` working; `/do` approves one plan only; the first commit CodeMitra makes for you leaves out `.env` and `.venv`; squash never takes other staged files; tasks may change dotfiles.
- **Run, Commands and logs, same review (E-300..E-316):** `/add` never leaves a broken `pyproject.toml` and takes `"pandas>=2"`; an app no longer keeps running unseen after ctrl+c or a second `/try`; `/try` forgets a start command that does not start; keys and passwords are masked in notes, fix memory and typed commands; CodeMitra's logs stay out of your git; logs of failed runs are kept whole; unattended `/new` installs nothing.
- **`kaggle start` waits for a new address (E-276):** a ready notebook's tunnel name can take minutes to reach your computer's DNS; start now waits up to 5 minutes for it instead of 30 seconds, so it no longer gives up on a notebook that is running and using GPU hours.
- **Secrets stay secret (E-228..E-232, E-251, E-252):** doctor, `/status` and the config view never print the Kaggle token; `cat` refuses `.env` and key files; `python -m X` asks when X was written this turn; MCP servers imported from a project's own files stay untrusted; the scrubber knows Kaggle, Slack, Hugging Face, Google and more GitHub key formats; a token in OLLAMA_HOST never reaches child processes; the automatic Kaggle notebook no longer prints its token into the Kaggle log.
- **Kaggle in the chat (E-236..E-238):** ctrl+c during `/kaggle start` keeps following the run in the background and switches when it is ready; hints say `/kaggle …`; an unknown subcommand shows usage; a hung API call never keeps the command open; step 5 of the checklist remembers the first run that got ready; a re-followed queued run counts the time it already waited.
- **Keys and menus (E-235, E-239, E-240, E-243..E-247):** ctrl+c stops a slash command, not CodeMitra; `+`/`-` rates only as the whole message; the `/` menu inserts just the command; Esc on an edit approval is a plain no; `/commit` flags are whole words; `/clear` resets the context counters; `kaggle status` typed without a slash goes into the input box as `/kaggle status`; ctrl+c at the exit questions leaves cleanly, each waits 10 s; `/quit` exits.
- **What the records say (E-226, E-248..E-250, E-253..E-267):** the screen's "Unverified" and the claim record use one rule set; a claim recalled from an earlier session shows as a faint ↺ line, not false; an empty decide or reviewer reply is an error, never a pass; phased turns count every call's tokens; bug reports without a change verb reach the debug flow; a refused run_tests is no test run; the fix flow's Changed line leaves out attempts taken back; `/undo` keeps line endings and undoes flow writes; judge runs are not stored as sessions; offline model calls have a wall-clock timeout; the engine names its own bugs instead of blaming Ollama.
- **Smaller fixes:** a broken `codemitra.toml` is named and skipped; policy files read as UTF-8; the update's git pull never waits for a password and says when it pulled commits; commit drafting states when it cut a big diff; `/mcp call` with non-object JSON is an error message; fit and `/think` wording; theme colours everywhere.
- **A Kaggle run stuck in the queue no longer blocks Kaggle (E-225):** `kaggle start` (and the background start) replaces a run queued for more than 2 hours instead of waiting on it; `kaggle stop` and `kaggle status` say plainly that a queued run cannot be cancelled from CodeMitra and name its page.
- **A number in an XML tool call keeps its written form (E-223):** "1.50" passed to a text parameter stays "1.50".
- **A missed edit says when only the spaces differ (D-102).**
- **Fixes from the review before daily use (E-206, E-207):** a fix-flow attempt that does not help is taken back, so a stuck run never leaves your code worse; `solve --flow` fixes a failing test only when the task asks for a fix; a fix that needs a new import keeps it; tsconfig/.vscode JSON with comments and YAML with tags (`!Ref`) can be edited; long chat reasoning is no longer cut; a crash says whether it is Ollama or a CodeMitra bug.
- **Double indentation fixed (E-203):** `old` without its indentation and `new` with it no longer doubles the line's indentation.

### Removed
- **Removed (Batch 5):** `test/`, `misc/` (and the numpy dependency), `templates/`, `app/events.py`, the old SYSTEM_PROMPT, filesystem.py's test-only tools and their approval previews, the shell's never-used background tasks. `httpx` is declared; `requires-python` is 3.12, as CI tests.
- **Removed (E-216, D-101):** the model's `mcp_find` / `mcp_call` and the per-role MCP server lists.
- **Removed unused code (D-096):** `app/agents/response.py` and 15 functions and properties nothing called.

### For developers (benchmark, CI, docs)
- **The G2 tuning loop can use Kaggle (D-109):** `bench.h2lite` copies `<home-base>/proposer/remote.json` (written by `kaggle start` with that home) into every arm's home and sends the proposer there too; it waits for a remote that stops answering and stops if it stays gone, and a build broken by the network is built again and never scored (as the spec bench does, E-275).
- **The G2 tuning loop can pause and resume (D-109):** create `<home-base>/PAUSE` and it stops cleanly before its next build; `--resume <results file>` keeps every finished build and each round's recorded proposal (the model is not asked again) and goes on from there. A build stopped by low memory or the network is built again.
- **Benchmark milestones count criteria and process (D-109):** specbench's milestone score is the mean of tasks passed, criteria passed and the process share.
- **The audit of 2026-12-10, five batches (E-226..E-270):** every file was read against the code; the findings and their fixes are in `docs/archive/AUDIT_2026-12-10.md`.
- **CI is green again (E-227):** `bench/bench.py` shadowed the `bench` package; it is `bench/benchlib.py` now.
- **Docs:** STATUS holds only the current state (its history is in PROGRESS_LOG); done and parked plans moved to `docs/archive/` with an index; the release list is `docs/RELEASE.md`; CLAUDE.md reads ROADMAP and pushes with GH_TOKEN.
- **`main.py` split (D-104 D2):** the CLI commands, git, status/model, and approval code now live in `app/commands/`; no behaviour change.
- **Benchmark numbers (D-102):** `bench.specbench` reports milestones (tasks passed), a weighted score (4/7 milestones + 3/7 final), pass@k and pass^k. A fault-injection model tests `solve` against errors, timeouts, empty and cut-off replies.
- **`bench.personal run --tests visible --engine flow` (D-096):** the failing test stays in the folder, read-only; the fixed flows instead of the tool loop.
- **`bench.polyglot run --tests visible` (D-095):** the real tests stay in the workspace, read-only, and decide done; results go to a separate `-visible` file.
- **v1.0 prep (D-110):** SECURITY.md and CONTRIBUTING.md; README results and limitations from `bench/report_g1.py`; no personal paths in tracked files; a benchmark check of every task (EVALS).

## [0.9.0] - 2026-12-02 · LangGraph engine, project memory, safer auto mode
- **Project memory (I-41, E-188, E-196):** `.codemitra/memory.md` is read at every chat start, so "let's continue" works on the first turn. It holds where the work stands (task, next, decisions, and what the last turn really did, from the records), each changed file with its own test verdict, and facts you asked it to remember. Your own sections in it are kept. Notes from the old `context.md` move in once.
- **"Done" in solve needs real work (E-195):** a passing test selection is checked with the task's full test command, and tests that already passed before any change are sent back once.
- **Auto mode asks before risky commands (E-190):** `git push` and other history or network git commands, `npx`, build scripts after their file changed, and running a file written in this turn.
- **Your tokens stay yours (E-191, E-194):** commands and tests the model runs get an environment without keys and tokens, and every message to a remote GPU has keys and tokens redacted (the system prompt and side calls too, not only the solve loop).
- **Timeouts clean up (E-192, E-193):** a timed-out command ends with its whole process tree, and a timed-out model call stops generating instead of running on the GPU.
- **Several items now run in one turn (E-187):** when CodeMitra finishes one item and says it is moving on to the next ("Now moving to Problem 7..."), it goes on instead of ending the turn, until all are done, a test fails or nothing changes. In a live chat the user had to say "go on" after every practice problem.
- **"Passed" now needs a test of the changed file (E-186):** a passing run where no test names a changed code file is reported as untested (to the model, in the evidence block and as the turn's outcome). In a live chat, four practice problems were "solved, all tests passed" by another problem's single test.
- **The chat is a coding partner (D-092):** short and plain, no emojis; work asked for or agreed to is done, not described; several items are done in order, each with its own test, without waiting for a yes; it asks back only while you are deciding.
- **`bench/chatscenario.py`:** a fixed chat scenario (a 12-problem practice file) run through the real chat loop and graded from the files and records: tested, passing, false claims, talk after a yes.
- **One baseline (D-091):** the LangChain / LangGraph engine with qwen3.5:latest for every role is the baseline every result is measured from (git tag `baseline-2026-11-30`); results from before 2026-11-30 are history.
- **The spec benchmark's hidden checks no longer look tampered on a fresh Linux clone (E-183):** their hashes ignore line endings.
- **The personal benchmark no longer drops real bugs (E-184):** a same-size one-token bug planted within a second of the last test run ran Python's cached bytecode, so it looked "not caught"; tests now run without the cache. The first Trip round is to be made again.
- **CI's secret scan:** the made-up tokens in the redaction tests are listed in `.gitleaksignore`.
- **A stopped plan resumes (LangGraph checkpoints):** `codemitra solve --plan <file> --resume` continues from the next unfinished task; done tasks and their commits are not redone.
- **Kaggle stops answering mid-run:** the laptop model takes over (LangChain's ModelFallbackMiddleware), only when the history fits its context and 11 GB of RAM is free.
- **No key or token is sent to a remote GPU:** before a Kaggle call, secrets in your message or in a file CodeMitra read become `[REDACTED_SECRET]` (LangChain's PIIMiddleware with CodeMitra's patterns).
- **A tricky-inputs checklist before a spec task is done** (off until measured: `CODEMITRA_CHECKLIST=1`).
- **The classic loops are removed (D-090):** LangChain / LangGraph is the only engine; `CODEMITRA_ENGINE` and `--engine` are gone. Without langchain installed CodeMitra stops with the reinstall command. This version is the baseline every result is measured from (D-091).
- **One model for every role (D-089):** qwen3.5:latest plans and reviews too (deepseek-r1:8b dropped).
- **CodeMitra now runs on LangChain / LangGraph (D-086, D-087):** the solve loop (solve, plans, night, /run, the benchmark) runs on `create_agent` with LangChain's middleware for the step limit, retries, clearing old tool output and summarizing a full context; the chat turn runs on a LangGraph graph. What no component does stays CodeMitra's own, as custom middleware: the finish gate, earlier checks, the scope check, the edge-case round, the loop guard, tool calls written as text, and the records. The old loops are kept as a fallback (`CODEMITRA_ENGINE=classic` or `--engine classic`) until the side-by-side benchmark; every record says which engine ran it. After `codemitra update`, run the reinstall it names to get the new packages (without them the old loop runs, with a note).
- The spec benchmark: the marks check takes any correct average formula (E-171); a resumed run no longer fails on a work folder it cannot delete (E-172).
- **Logs that answer every question (Stage 1):** `codemitra trace check` audits recorded turns against 8 questions (request and spec IDs, model calls, tool calls, file changes, claims, what was used, time split and machine, mistake tags and replay); `codemitra trace last` shows them for the latest turn; `codemitra trace replay` checks a folder against a turn's start files and sends its first model call again. New turns record a session ID, file hashes at turn start, a diff per change (also files made by a command), each claim with its evidence and a true / false / unchecked / earlier verdict, tool and model seconds, your time between turns, skills / MCP / lessons used, 10 fixed mistake tags, and the machine (OS, GPU, RAM, Ollama version).
- **Bigger builds are planned (Stage 2.1):** a request sorted as big goes to the planner (Go / Change / Save) and Go builds it one checked task at a time, instead of one long free-form turn (E-150). Planned steps record their plan and task IDs.
- Benchmark and practice runs record the request kind and keep traces (E-148).
- **Specs before code (Stage 2.2):** a bigger request gets a feature spec in `specs/F-nnn-<name>.md`: the goal, what is out of scope, acceptance criteria each checked by its own new test (or "you check"), the libraries it needs, and the tasks. You approve it before any code; `/spec` lists and shows specs. Missing libraries are offered for install. Each task's check must fail before the task runs, so a check that tests nothing is caught (E-151); "you check" criteria are listed at the end, never counted as verified.
- **One finish gate (Stage 2.4, from Mingbird):** before a change turn ends, it checks in order: work was done, a script written for a file was run, no library is missing, a "done" does not follow failing tests, the files the answer names exist, JSON it wrote parses, and (once, for a long request) every requirement. Each refusal says what to do next. A planned step stops at once on a missing library (keeping its work), CodeMitra offers to install it and runs the step again. Installs always ask, also in auto mode; a spec is not built while a library it needs is missing.
- **A loop guard (Stage 2.5, from Mingbird):** three failures of a tool get a hint to change approach; a tool called over and over is nudged, then turned off for the task (never the tests); re-reading the same lines is blocked; a file changed 4 times without the tests passing gets "find the root cause" (for a test file: "don't change what it checks").
- `package_info` names the module a package really installs (fpdf2 -> `import fpdf`); a missing test file says "write it first" (E-158, E-159).
- **An evidence report after every change (Stage 2.6):** CodeMitra prints, from its own records (not the model's words), what changed (file:lines), what ran and its result, and what nothing checked (a failing test named, a file no test covers, a claim with no run behind it).

- **`codemitra status` shows where your features stand (Stage 2.7):** with a `specs/` folder it lists features (done / in progress / not started), criteria (passing / failing / you check), tasks (first try, re-planned, needs help, waiting for an install), drift (a criterion that passed before and fails now), code changed outside its task, chat changes outside any feature, and tokens and time; `--check` runs every criterion's check now (no model). The workspace / Ollama table still follows.
- **The plan survives compaction:** after the chat compacts, the active feature spec and the resume note come back word for word, not through the model's summary.
- **Unattended spec builds work:** `codemitra solve --plan specs/F-nnn-...md` may write the spec's own tests (E-162), tags its records with the feature and updates the spec's Status line.
- **A task that changes code it was not asked to change is stopped once (E-164):** before "done", a planned task that rewrote an existing function its task does not name (with its file) is asked to undo it or say why; what stays is listed in the result and in `codemitra status`.
- Two hints for the 9B from live runs: a missing module that is the project's own src/ package says how the project's tests import it (E-163); a bare `assert result.exit_code == 0` says to show the output, and exit 2 from a Click/Typer runner is named a usage error (E-165).

## [0.8.9] - 2026-11-17 · Long files no longer stop the turn
- **A long file no longer looks like a stuck model (E-141):** asked to save a long analysis as a markdown file, the
  model writes the whole file as one tool call, and Ollama sends a tool call only when it is complete. On a slow
  laptop that was silent for over 5 minutes and CodeMitra stopped with "Ollama may be stuck"; on Kaggle the tunnel
  cut it after about 100 s. Both are fixed:
  - **Kaggle:** the notebook's proxy answers at once and sends an empty chunk every 30 s while the model writes, so
    the tunnel stays open (checked live: a 297-line file in one 82 s call, through the proxy, with a 60 s timeout).
  - **Laptop:** how long a call may stay silent now follows this machine's measured speed (time for the longest
    reply, 5 to 20 minutes) instead of a flat 5 minutes.
  - A call that is still silent after that gets one retry asking for the file in parts; a second one stops with the
    likely cause first ("one step was too long for this machine").
- **Long files in parts:** the change phase and the tools say to write a long file ~60 lines at a time
  (`write_file`, then `append_file`); the old advice (~150 lines) was itself too long for a slow laptop.

## [0.8.8] - 2026-11-17 · Kaggle setup checklist: what is done, what is left
- **One checklist for Kaggle, checked live (I-34, issue #13):** account, API key, phone verified (notebook internet),
  GPU hours, first GPU run. Steps already done show as done (✓ and what was found), the first open one says what to
  do. Shown by `codemitra setup`, `codemitra kaggle setup`, `codemitra kaggle status` and `/kaggle`.
- **`codemitra kaggle check` / `/kaggle check`:** checks the phone step with a small CPU-only notebook (about 30 s,
  no GPU hours) and walks you through it: offers to open Kaggle's settings page, waits for "done", checks again.
- **No GPU run without internet:** `kaggle start` runs that check first (once; remembered after it passes), so an
  account without a verified phone never starts a GPU notebook that can only time out. `/kaggle start` that finds no
  internet walks you through the fix and starts again.
- **Setup with a key already on the machine checks the phone too** (it said "signed in" and stopped: issue #13).

## [0.8.7] - 2026-11-16 · Kaggle: which account, and does it have internet
- **No internet on Kaggle is found in seconds and named (E-137, issue #13):** the notebook checks its internet before
  installing anything; without it the run ends at once with "Kaggle account <name>: its notebooks get no internet ...
  verify your phone" (Kaggle gives notebooks internet only after the phone is verified, but shows the GPU hours
  before). CodeMitra also reads back the settings Kaggle saved for the notebook and says so straight away if
  internet is off.
- **CodeMitra says which Kaggle account it uses:** `kaggle start`, `kaggle status` and `kaggle setup` show
  `Kaggle account: <name> (key: <where the key is>)` and whether that account's notebooks have internet. A key for
  a different account than the one set up (an old token, environment variables) stops the start and says how to
  switch on purpose (`codemitra kaggle setup`).
- **The prompt fits its 3K budget on every machine again (E-138):** v0.8.6's CI measured 3,005-3,015 tokens; the
  machine note and four tool texts say the same in fewer words (worst case now 2,974).

## [0.8.6] - 2026-11-16 · Kaggle start that cannot get stuck, skills and MCP servers
- **Kaggle start no longer looks stuck or burns your hours (E-136, issue #13):** "installing Ollama" is a 1.5 GB
  download; CodeMitra now says so and shows `still installing Ollama · 3 min` every minute. The download has a time
  limit and is tried twice; if it fails, the run ends and tells you why. A notebook that is not ready 45 minutes after
  it starts stops itself, so a stuck run can no longer use your GPU hours until Kaggle's 11.5 h limit.
- **A long Kaggle queue no longer wastes a run (E-135):** `kaggle start` waits up to 2 hours in Kaggle's queue
  (no hours used) and then 20 minutes from when it runs; `kaggle status` says how to connect to a run nobody follows.
- **Add skills and MCP servers (E-134):** `codemitra skills add <folder or git URL>` / `remove` / `import claude`;
  `codemitra mcp add <name> -- <command>` or `--url <address>` / `remove` / `import cursor|vscode`. Skills in
  `~/.codemitra/skills` work in every project. A new server starts once to show it works, and every tool of it asks
  you first.
- **Skills cost less and are opened on demand:** the instructions carry a short list (about 230 tokens, was about
  1,440 with the 23 skills in this repo, over the 3K budget); the model opens one with the new `use_skill` tool.
  The list no longer claims that skills run by themselves or skip approval (that was never built).
- **A promise is not an answer (E-133):** "I'll create `query.sql` now" with nothing done is sent back once with
  "do it now"; tool calls in Qwen's XML form, or written only in the thinking, are run; old thinking is not sent back.
- **Shorter test output:** a long failing run shows the first failure's end and the FAILED lines, not every line.
- **`codemitra practice --repeats 3`:** pass^3, the tasks that flip, a margin, and a task-by-task comparison with
  the last run.
- **Rules earn their keep:** each kept rule counts how often its own cases pass again; a rule that keeps failing
  them is retired (`codemitra harness` shows the counts).
- **`scripts/coder_parser_tag.py`:** a qwen3.5 tag with Ollama's qwen3-coder parser, to compare (ollama#14493);
  Kaggle makes it too.

## [0.8.5] - 2026-11-15 · codemitra improve works on a friend's machine
- **`codemitra improve` (E-132, issue #12):** errors that come from your machine (a refused program, a missing
  package or interpreter, no network) are named as such and never get a rule like "retry 3 times"; the
  benchmark has its own Python with what it needs (made once with uv, about a minute), so grading works on any
  machine.

## [0.8.4] - 2026-11-15 · every must-have built (D-077)
- **Review fixes (E-130):** labels per session; scoring never reads outside its folder; `package_info` never
  runs the project's code; a yes to read outside covers one folder, not the folders below it.
- **Whole-code review fixes (E-131):** `pip install -r requirements.txt` is no longer refused as inline code;
  `npm` / `npx` work on Windows; long installs get 15 minutes and a cut-off one is not reported as running;
  `ls -la` / `dir /b` work; a failed `git commit` in `share --push` is an error, not "shared"; `.env` and key
  files are never read or searched; a bare `pytest` uses the project's Python; `kaggle setup` picks up a newly
  downloaded key; scoring runs commands with the chat's own rules.
- **The prompt stays small (E-106):** the default chat is now measured too; learned rules are capped at 4 and
  learned tool texts at 1 (the newest are kept, and a drop is said), so the worst case fits the 3K budget.
- **Reads outside the project (must-have 12):** give a full path and CodeMitra asks first, then reads it
  (read-only; once per folder per session). Secret files (.env, keys, ~/.ssh, ~/.kaggle) are never read.
- **Knows its machine (must-have 11):** it knows which Python the project uses, which programs it may run and what
  to do when one is refused; `package_info` checks the installed version of a library before using it.
- **Whole-web search on Kaggle (must-have 10):** the Kaggle notebook now runs SearXNG, so web search finds news,
  blogs and docs while Kaggle is up; on the laptop alone it uses its own sources as before.
- **How each answer went (must-have 9):** at exit, one model call reads your next messages for the answers the
  simple rules could not judge ("none" when unsure).
- **Never waits forever (E-081, must-have 13):** if the model sends nothing for 5 minutes, CodeMitra stops the
  turn and says why and what to do (`/free`, or restart Ollama). Before, a stuck Ollama or tunnel hung the chat.
- **Offline is not "Kaggle ended":** with no internet on your machine, the turn runs on the laptop and Kaggle keeps
  running; it is used again when you are back online. The status line says offline.
- **A fair keep/drop gate (must-have 7):** `codemitra improve --chat` judges at temperature 0, runs every case whose
  result changed 3 times on both the current and the proposed rules, and keeps a rule only if a case it was proposed
  for passes in most runs and nothing that passed fails in every run, your held-out /bad cases included. One lucky or
  unlucky run no longer decides.
- **Threads add, never overwrite (must-have 8):** continuing a discussion keeps its earlier versions in the same file
  (`## Earlier`); a decision stays until a new one replaces it, and earlier decisions come back with the thread.

## [0.8.3] - 2026-11-14 · codemitra update, installs in the project's Python
- **Updates reach you (D-084):** when a new release is out, the chat says so in one line at start (it asks GitHub at
  most once a day, 2 seconds at most, silent offline; nothing about you is sent). `codemitra update` pulls it into
  your `codemitra` folder and shows what changed; the next `codemitra` runs it. It never overwrites files you changed
  there, and says when the install must run again. `codemitra update --check never` turns the check off.
- **Installs land where they are used (E-128, issue #11):** `pip install`, `python -m pip` and `playwright` now run in
  the project's Python; a project with no usable Python gets its own `.venv` (made with uv, with pytest) on the first
  install. `node`, `npx` and `playwright` are allowed by default. A refused command is not retried in other forms:
  CodeMitra tells you the exact `! <command>` to run it yourself.
- A Kaggle key saved during a run is used (E-129).

## [0.8.2] - 2026-11-14 · setup finds a fresh Ollama
- **Setup on a fresh Windows machine (E-127, issue #10):** after winget installs Ollama, the terminal that runs the
  setup does not see the new PATH, so the model download failed, and a second run tried to install Ollama again and
  opened the download page. The setup now finds Ollama in its install folder and uses it from there for the rest of
  the run; it never installs an Ollama that is already on disk, and it tells you to open a new terminal so `ollama`
  works there too.
- In the chat, `/codemitra <command>` fills in the chat's own `/<command>`; the tip line shows `+ / - rate an answer`.
- A Kaggle session's length ends at its last turn and long ones read in hours (it showed "1258 min" after the rename).

## [0.8.1] - 2026-11-14 · one-command setup, share your sessions
- **One command after cloning (D-083):** `setup.ps1` (Windows) / `setup.sh` (macOS, Linux) installs uv and CodeMitra,
  then `codemitra setup` does the rest, asking before each step: Ollama (winget / Homebrew / the official script) and
  its memory saver, the model that fits your machine (4B or 9B, read from your GPU and RAM; a model you chose is
  kept), the free Kaggle GPU (it opens the page, says what to click, takes the token, checks hours and phone), your
  name for mails, sharing. Run it again any time: it only does what is missing.
- **Clean README and guides:** the README is clone + one command + first steps; details in `docs/guide/` (SETUP,
  USING, KAGGLE, SHARING) with a troubleshooting table.
- **`codemitra share` (D-081):** share a session so CodeMitra learns from everyone's. `--setup` once (your name,
  the private logs repo `prashanth-ds-ml/codemitra-logs`, ask at exit: ask / always / never); `--push` shows a preview
  and pushes the light, scrubbed copy (messages, answers, which tools ran and failed, test summaries, labels; never
  file contents, tool outputs, code, notes or paths; tokens, emails, user name and home folder replaced) with your own
  git login. Without GitHub it writes the file to `~/.codemitra/share/out/`. The maintainer's `--pull` brings
  everyone's sessions into the store, where CodeMitra's own learning round reads them (`coach --shared` too).

## [0.8.0] - 2026-11-14 · CodeMitra (renamed from Mitra), trust fixes, feedback on every turn
- **Mitra is now CodeMitra (D-080).** The command is `codemitra`; `~/.mitra`, `~/.config/mitra`, each project's
  `.mitra/`, `mitra.toml` and `MITRA.md` move to the new names once, on the first `codemitra` run, with nothing lost
  (a folder Windows keeps open is moved on a later run; old `MITRA_*` env names still work). Upgrading: see the
  README. The GitHub repo is now `prashanth-ds-ml/codemitra` (the old link redirects).
- **Feedback on every turn, no extra work (D-079):** your next message is read as the verdict on the last answer
  ("why don't you…", "did you do that?", a pasted error → went wrong; "thanks", "works", a yes to its offer → went
  right); `+` / `-` on the empty prompt rates with one key; a rare "worked?" line after changes; a 1-5 key at exit.
  These feed `codemitra improve` and the coach.
- **A yes starts the work (E-125, E-126):** after CodeMitra offers ("**Should I start building now?**") a short yes
  starts it at once, without another "should I?"; a repeated answer is not accepted; a pasted spec or PRD is planned.
- **Change requests stay changes (E-126):** "fix it" that begins by reading a file now gets the tools to change it
  (it no longer says "I can't edit files, apply it manually").
- **The right tests (E-126):** in a folder of several projects, the tests after a change run in the project that
  changed, never another project's.
- **Honest answers (E-126):** "fixed" when nothing changed, or "running successfully" while tests fail, is caught;
  the next answer corrects it. CodeMitra stays on the project you are working on.
- **Kaggle (E-126):** one model call over 120 s (Cloudflare 524) is retried in smaller steps instead of ending the
  Kaggle session.

**Also in 0.8.0 (built since 0.7.0):**
- **`codemitra practice` (D-078 step 5):** `codemitra practice --download` builds 100 Python (MBPP+, HumanEval+) and 50
  SQL (Spider) tasks in ~/.codemitra/practice once (works offline after that); `codemitra practice --n 20 [--kind sql]
  [--split held_out] [--remote]` lets CodeMitra solve each in a fresh folder with its own tests, and a hidden check
  decides. The report counts "misread" tasks (its own tests passed, the hidden check failed). Results in
  results/practice.jsonl (task ids and outcomes only).
- **Your /bad becomes a test case (D-078 step 6):** `codemitra cases` drafts a score case from each new /bad (the coach
  writes it when Claude Code is there, otherwise a template from your note); `codemitra cases review` keeps, edits or
  drops each one. Kept cases form the private "real" category of `codemitra score` (~/.codemitra/score/real.toml, never in
  the repo), held out: `codemitra improve` never learns from them. Fixed: improve and the coach matched a /bad to the
  wrong turn when a day had several sessions (E-120).
- **Phase 1 of D-078 (trust):** after every code change the project's tests run by themselves; on a failure CodeMitra
  gets the failing output and up to 3 rounds to fix it, then stops and says honestly what still fails (a project
  without tests is called untested). A "done" / "fixed" after a change without a passing run gets the ⚠ Unverified
  line. `write_file` refuses to shrink a file of 20+ lines to under half (use `edit_file`). A "deep dive" now
  searches at least 3 times and opens 4-5 pages; CodeMitra no longer opens with "You're absolutely right" and says what
  it cannot do yet. Switches in `harness.toml`: `auto_test_rounds`, `deep_min_searches`, `deep_min_pages` (1 = off).
- **No claim without proof (D-077 #1, E-109, E-110):** a search CodeMitra asks for while deciding now really runs (it
  was dropped, and the model was told "ok"); an answer that says "confirmed", "verified", "I found" or "tests pass"
  without a tool result in the same turn to back it gets a ⚠ Unverified line, a record row, and a flag in the coach's
  digest. Offline, web search and fetch say "Offline: nothing was searched" at once instead of timing out.
- **Four conversation misses fixed (E-101):** small talk no longer brings up the project; "I am thinking" gets a
  question back; ideas about the project's code read the code first (3-5 options tied to file:line); continuing an
  earlier conversation stays on that topic; summaries keep names, numbers and dates as written.
- **Formatted answers, your messages in amber (D-076):** CodeMitra formats every answer (bold, code, steps, tables, short headings); mails stay plain. What you type is amber, so your side of the conversation stands out; code blocks use Phosphor colours.
- **Self-improvement in two layers (D-075):** CodeMitra runs one learning round by itself in the background when you leave with 3+ new signals (/bad, "I said …", rephrasing) and shows what it learned at the next start, with the undo; `codemitra coach` has Claude review your recorded conversations and queues its suggested rules for that round, where `codemitra score` decides. The header reminds you when a review is due.
- **A quiet start after Kaggle ended (E-107):** one line ("Kaggle ended while CodeMitra was closed · last session 111 min, 30 turns, no files changed · report in .codemitra/reports/") instead of the whole last session; a report during a session shows the last 8 turns, one fact per line. Kaggle starts when you ask for work, never for a hello.
- **Talk on the laptop, work on Kaggle (D-074):** while Kaggle is up, plain conversation is answered by the laptop model (kept loaded); reading code, web look-ups, changes and plans run on Kaggle. A conversation too long for the laptop's context stays on Kaggle whole, never cut.
- **From your live session (E-102..E-105):** asking CodeMitra to find or pull information now searches the web (a new look-up phase); CodeMitra knows what it is and what it can already do; "I said ... why aren't you following" counts as a correction for `codemitra improve --chat`; reports written at start-up no longer claim a failed summary. `codemitra score` behaviour set: 14 cases (look-up, knows itself, already has it, your pick then mine).
- **`codemitra improve --chat` (D-073):** CodeMitra learns one conversation rule from the failed `codemitra score` cases and
  your `/bad` / rephrase / interrupt / undo signals, scores the quick set with and without it, and keeps it only if
  it passes at least 2 more cases with no category lower. `--rounds N`, `--dry-run`; undo with `codemitra harness revert`.

## [0.7.0] - 2026-11-11 · One CodeMitra (D-071) + qwen3.5 as the model (D-072)
- **qwen3.5:latest is CodeMitra's model** (chat, all roles, Kaggle at 256K); mimo turned conversation into builds.
- **One conversational loop** behind `architecture = "one"` or `"phased"` in codemitra.toml: the model decides whether
  to talk, look or change (phased: decide first with no file tools, then act in that phase with only its tools).
  The router stays the default until the A/B decides (EVALS).
- **Conversation memory as threads** (~/.codemitra/threads): said / decided / open per discussion, written at exit.
- **Every model call has an output cap (8,192 tokens) and a runaway guard;** an empty answer is asked for once.
- `codemitra score`: a *behaviour* category (10 cases), `--arch router|one|phased`, `--ctx`.

## [0.6.4] - 2026-11-11
- Long answers no longer vanish while they are written: a long list, table or code block scrolls normally.
- While CodeMitra works, a footer under the answer shows the time, the live speed and this machine (CPU, RAM, GPU).

## [0.6.3] - 2026-11-11 · the status line shows this machine
- Right side of the status line: the last answer's speed (tok/s, from Ollama's own timing), CPU, RAM free, GPU
  memory / load / temperature; sampled every 2 s in the background. Orange only when you should act: a much
  slower answer than this machine's best (spilled to the CPU), RAM below 2 GB or below what the model needs, a
  GPU at 85 C or more. A shorter block on narrow terminals, none on very narrow ones.
- The token count left the status line (no cost, no limit on a local model); ctx % stays (D-070).

## [0.6.2] - 2026-11-11
- `codemitra score` (or any `codemitra <command>`) typed in the chat now says to run it in another terminal, instead of being explained as a question.

## [0.6.1] - 2026-11-11 · deep dive: code review of steps 0-3 + debugging on real records
- Follow-ups keep their tools: "still not working", "try again", "no, use pytest" after a fix; "why?" after
  a code question reads the code. "run the tests", "commit the changes", "the tests are failing" work with
  tools; "write a prd" / "rewrite this paragraph" are writing; "rename X" is a small change.
- `/plan` never gets an old discussion; "can you fix X? think it through" fixes it.
- `thinking = "on"|"off"` in codemitra.toml wins again; your notes are no longer sent twice.
- `codemitra report` no longer counts planned or "where did we stop" turns as empty answers.
- Test and dev workspaces never reach your ~/.codemitra store; a timed-out score case stops for real.
- 10 review findings + 3 from debugging: E-083..E-095.

## [0.6.0] - 2026-11-11 · `codemitra score`: the measuring set (D-068 step 3) + fixes from a live session
- `codemitra score` runs the measuring set and keeps one row per run in results/scores.jsonl: sorting (no model),
  writing, explain, ideas/review, small and medium coding tasks (hidden tests). `--quick` skips the coding
  tasks, `--remote` runs on Kaggle, `--validate` checks the set, `--history` shows past scores. First: sorting 46/46 · writing 0/3 · explain 4/4 · ideas 1/2 (15 min, 2026-11-11 01:03).
- Talking an idea through ("can we brainstorm on this", "i feel ...") is answered, not planned; "ok lets build
  it" then plans it with the discussion.
- The planner streams, so the Kaggle tunnel no longer cuts it after 120 s (Cloudflare 524).
- The Kaggle-ended report no longer names an old night run.
- A mail to your manager "for a family function" is writing, not code.

## [0.5.1] - 2026-11-10 · brainstorming and reviews about your code (D-068 step 2b)
- "brainstorm ideas to make the game harder", "review game.py", "pros and cons of …" read the code first
  (explainer); ideas come as 3-5 options with trade-offs, and "go with option 2" builds the one you pick.
- "update the plan with …" / "add a task to plan.md" edit the plan in place instead of planning a feature.

## [0.5.0] - 2026-11-10 · questions about code (D-068 step 2)
- A question about the project ("explain the game logic", "where is the API defined?") gets read-only tools
  (list_files, search, read_file) and 6 steps; the last step has no tools, so there is always an answer, with
  path:line references. A vague one may be answered with up to 2 short questions. Live: 8-22 s on a small project.
- Recorded per question: steps used, budget hit, files read, files cited, line references, asked back.

## [0.4.0] - 2026-11-10 · everyday chat + records for self-improvement (D-068, docs/BUILD_ORDER.md)
- Small talk, writing (mails, messages, summaries, rewrites, translations, "make it shorter" after one) and general
  questions are sorted without a model and answered in one call with no tools and thinking off. Live on mimo-v2.6:9b:
  "hi" 1.0 s, a team mail 3.1 s, first word 0.3-0.5 s.
- `~/.codemitra/me.md` (name, signature, tone, stack; created on the first start) and `.codemitra/notes.md`, read every turn.
- `/copy`: the last answer to the clipboard.
- Thinking off by default; on only for the planner and the debugger.
- Every turn records its kind, path, machine, thinking, notes version and time to the first word; quiet signals
  (asked again, stopped, `/undo`, `/copy`); plan-first and "where did we stop" are counted as turns.

## [0.3.0] - 2026-11-10 · plan first, then small steps (D-065, docs/archive/PLAN_FIRST.md)
- "Where did we stop?" answered from CodeMitra's records (resume brief, also in the prompt), no model call.
- Requests sorted without a model: resume / question / small / big; `/plan <task>`, `/do <task>`.
- Bigger changes: a short runnable plan from a small context pack (file tree + outlines), Go / Change / Save /
  Cancel, steps run one at a time with fresh context and their own test, failed steps re-planned once,
  `.codemitra/resume.md` written.
- Large files read without a range give an outline first.
- Fixed: slash commands were stored as project-memory topics (a model chased `/logs/...` paths); wrong paths
  now suggest the real file; `run_command` states its rules; Python warning blocks folded on screen.

## [0.2.2] - 2026-11-10 · CodeMitra asks before using Kaggle (D-064)
- At every start: one check (key valid, phone verified, hours left) and one of five cases: no key → offer to
  connect; key works but not decided → "Use it? when I need it (default) / start now / later / no"; decided →
  one line or a background start; a problem → one line with the fix; already running → the status line.
- `/kaggle use now|when-needed|never` and `codemitra kaggle use ...`; `/kaggle` shows the setting.
- 'when-needed' starts Kaggle on the first write work without asking again; 'Later' asks again the next day.

## [0.2.1] - 2026-11-10
- Fixed: the memory line suggested closing Windows' own `MemCompression` (E-068).

## [0.2.0] - 2026-11-10 · Kaggle and laptop, seamlessly (D-062, docs/BACKENDS.md)
- Status line shows where the model runs and the Kaggle hours left (`☁ kaggle · … · 28.1 h left` / `💻 laptop`).
- Read work (plan mode, planner, reviewer) on the laptop, write work on Kaggle; switches between turns.
- Kaggle ends (idle, time limit, quota, tunnel): laptop model (quietly smaller if RAM is short), a report of what
  was done in `.codemitra/reports/`, and CodeMitra stops; also when it ended while CodeMitra was closed, and mid-turn.
- A long chat is compacted before moving to the laptop's smaller context.
- Write work with no Kaggle running: start it in the background (asked once per session).
- First start: CodeMitra offers to connect a free Kaggle GPU (guided).

## [0.1.2] - 2026-11-10
- Fixed: after a Kaggle run stopped by itself, `codemitra` said "no compatible local Ollama models"; it now says the Kaggle GPU has stopped and uses this machine (E-067).

## [0.1.1] - 2026-11-10
- `codemitra kaggle setup <token>`: Kaggle's Settings → API now gives a token string (saved to ~/.kaggle/access_token); a downloaded kaggle.json still works (`codemitra kaggle setup` finds it).
- No more 15-line Kaggle library sign-in help printed twice: CodeMitra's own short steps only.
- README Kaggle steps follow the current Kaggle Settings page.

## [0.1.0] - 2026-11-10 · colleague preview
First version for other people to try on their own projects.
- Terminal chat on local models (Ollama): reads code, edits with your approval, runs tests and fixes failures;
  `/undo`, ask / auto-edit / plan modes, role routing (`/role`), live `/model use` and `/context`.
- Unattended plans: `/plan template`, `/plan check`, `/run plan.md <hours>` (background night runs, report).
- `/free`: tick big programs, CodeMitra closes them to make RAM room for the model (D-059).
- Kaggle GPU: `codemitra kaggle setup|start|stop|status` and `/kaggle`, your free weekly hours at 256K context, no browser
  (D-060, D-061); `codemitra remote` for any remote Ollama.
- Local dashboard (`codemitra dashboard`), `/good` `/bad` feedback, everything recorded only in `~/.codemitra/`.
- Deep-dive review fixes E-050..E-066 (see docs/FIX_LOG.md).
- README rewritten for first-time users; feedback and bug issue forms; dependencies pinned to tested versions.

- Project docs: scope, checklist plan, decisions, error/fix/lesson logs, progress log, evals, case study, posts.
- Imported local-codex code (561 tests passing); package renamed to `mitra` (`mitra` and `codemitra` commands).
- CI: tests on Linux and Windows, lint gate for syntax errors and undefined names, gitleaks secret scan.
- Fixed: model-advisor command crashed after finishing (E-004).
- Benchmark v0: fake payments SDK, demo shop service, 10 validated tasks with hidden tests (`bench/bench.py`).
- Bench tooling: logging proxy, preflight, run recorder with completion markers (`bench/proxy.py`, `bench/preflight.py`, `bench/run.py`).
