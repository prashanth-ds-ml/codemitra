# Error log

What went wrong: every bug, failed test, broken run and review finding, one entry each, newest first. What we changed
to fix it goes in [FIX_LOG.md](FIX_LOG.md). An entry is `closed` only when the fix is in and a regression test exists
that fails without it. Before fixing anything, search this file and [LESSONS.md](LESSONS.md) for the same symptom.

## Index

| ID | Date | Milestone | Severity | Found by | Title | Status | Fix |
|---|---|---|---|---|---|---|---|
| E-366 | 2026-12-24 | research, Persistent-Agent / LangSmith | Medium | Claude | CodeMitra runs on LangGraph, which sends traces (prompts, code) to LangSmith when `LANGSMITH_TRACING` is set on the machine; CodeMitra does not block it. Not set on the user's laptop | open | - |
| E-365 | 2026-12-24 | D-121 | Medium | Claude, the real 9B on a copy of `mitra-try` | A spec with a step that only writes a README has no valid check for it now that documents get no test file: the 9B's plan stops at "one command per task"; CodeMitra shows the problem and offers to fix it | open | - |
| E-364 | 2026-12-24 | D-121 | High | Claude, the real 9B on a copy of `mitra-try` | After "the calculator folder, not calculator_app" the model said "has been deleted successfully" with no tool called; nothing was deleted and nothing on screen said so: the claim check had no rule for "deleted" | closed | F-364 |
| E-363 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | The chat cannot delete a file the user agreed to delete: `rm` is refused by policy, and the refusal tells the user to type `! rm ...`, which failed too (exit 1; `rm` is not a Windows command and Git's is not on the PATH). To "so you cant delete mitra" it gave the same failing command again, though the failure is in its own log | closed | F-363 |
| E-362 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | A folder in use was deleted with no look at who uses it: `calculator_app/html/backend.py` imports `calculator`, so 12 of `calculator_app`'s tests that pass with the folder fail without it. The spec called `calculator_app/` independent; asked why the rest must still work, the chat said "Good point ... no calculator app left to test" | closed | F-362 |
| E-361 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | "first tell me what is that we are trying to do", right after the user stopped the deletion: the answer began well, then "let me ... finish the job" and it ran the delete script through `run_tests`. Only the script being gone already kept it from running. A stop and a plain question did not end the task | closed | F-361 |
| E-360 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | The report of a stopped build called 13 deleted files "made by a command" and 2 files that no longer exist "new (0 lines)"; nothing said `calculator/` had lost all its code, and the turn was recorded with no changed files. The stop left the deletion in place without offering `/undo` in the record | closed | F-360 |
| E-359 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | "The folder is now deleted" was wrong a second time: `calculator/` still held 16 files under `.git`. The script hid the error (`ignore_errors=True`, exit 0) and `list_files` answered "(empty)", because it skips `.git` and says nothing about it | closed | F-359 |
| E-358 | 2026-12-24 | v1.0.1 live use | Medium | the user's live chat (`mitra-try`), watched by Claude | After "it runs Python, not shell commands" the build still repeated the same failing `run_script` call; the stuck check came after 8 model calls | closed | F-358 |
| E-357 | 2026-12-24 | v1.0.1 live use | Medium | the user's live chat (`mitra-try`), watched by Claude | The 9B at 256K leaves about 2.3 GB of RAM, and a build needs 3 GB before each task, so every build pauses first; `/context 256k` says the model fits and does not say this | closed | F-357 |
| E-356 | 2026-12-24 | v1.0.1 live use | Medium | the user's live chat (`mitra-try`), watched by Claude | A turn with two test runs, one failed and one passed, was recorded as `tests_passed`: `turn_outcome` reads only the last run, also when the runs are of different folders | closed | F-356 |
| E-355 | 2026-12-24 | v1.0.1 live use | Medium | the user's live chat (`mitra-try`), watched by Claude | A question ("i need you to check which is the one we are working on ... keep and remove") was moved from look to make_change: `_WH_QUESTION` only sees a question word at the start of the message | closed | F-355 |
| E-354 | 2026-12-24 | v1.0.1 live use | Medium | the user's live chat (`mitra-try`), watched by Claude | New test files for work that is not code (a deletion here; a plan, a PRD, a README, a folder structure in earlier specs): the planner's template shows a new pytest file as the check of every criterion. User: "writing unnecessary test" | closed | F-354 |
| E-353 | 2026-12-24 | v1.0.1 live use | Medium | the user's live chat (`mitra-try`), watched by Claude | F-014's only check for AC-1 was a new test inside the folder the plan deletes, so the check goes with the folder and the plan cannot pass | closed | F-353 |
| E-352 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | The task said "run `rm -rf calculator/`", but a build has no shell tool: the model passed it as arguments to `run_script` on the test file 3 times. Exit 0 with nothing done read as success: "The folder has been deleted" (the next test run caught it) | closed | F-352 |
| E-351 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | "delete the calculator app" with `calculator/` and `calculator_app/` in the project: the model picked `calculator/` and planned its deletion without asking which one | closed | F-351 |
| E-350 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | The delete stopped halfway (read-only Git file, WinError 5): `.codemitra/` and most of `calculator/.git` were gone, the code still there. The backup around scripts skips `.git` (`shell_backup`, `SKIP_DIRS`), so `/undo` cannot bring that history back | closed | F-350 |
| E-349 | 2026-12-24 | v1.0.1 live use | High | the user's live chat (`mitra-try`), watched by Claude | A build can delete a folder without asking: it wrote `delete_calculator_folder.py` (`shutil.rmtree`) and ran it. `loop._run_tool` runs `run_script` directly, with no question and no look at what the script does; the user saw only the plan's approval | closed | F-349 |
| E-348 | 2026-12-24 | v1.0.1 | Low | Claude, a screenshot of 1.0.0 | The choices of every question stood on a grey block, hard to read: the library's default style for "menu" was never overridden (since v0.1) | fixed | F-348 |
| E-347 | 2026-12-24 | v1.0 terminal | Low | a friend's laptop (screenshots) | Kaggle's "outdated version" advice was in the start screen again: the package signs in and prints while it is imported, before the switch of F-331 can be set | fixed | F-347 |
| E-346 | 2026-12-24 | v1.0 terminal | Medium | a friend's laptop (screenshots) | Started in a small window that was then maximised, the text stayed in the middle: the box went to the new bottom, the text did not. The resize check of D-116 looked only at the box | fixed | F-346 |
| E-345 | 2026-12-24 | v1.0 terminal | High | a friend's laptop (screenshots) | `codemitra update` from v0.8.9 left the new packages out ("No module named 'langchain'"), and the `uv tool install --reinstall` it asked for failed with "Access is denied" while a CodeMitra was open and left the install half deleted; `--version` kept the old number | fixed | F-345 |
| E-344 | 2026-12-24 | v1.0 terminal | Low | Claude, real console test for D-116 | Three older screen faults: making the window narrower left a second input line; a finished paragraph showed twice for a moment while the answer was written; every live part that ended on the last row moved the chat up by one row | fixed | F-344 |
| E-343 | 2026-12-24 | v1.0 terminal | Medium | Claude, reading the code for D-116 | `/fix` stopped with ctrl+c left its changes in the files, and `/undo` did not know them | fixed | F-343 |
| E-342 | 2026-12-24 | v1.0 replay | Medium | real-model replay of E-338 | "Complete the PRD" was answered "Let me start by reviewing ... I'll begin now." and the turn ended; and a true "Done!" after writing a document was marked Unverified | the promise rule knew no "begin" or "start by"; "done" asked for a test run, which a document has not | F-342 |
| E-341 | 2026-12-24 | v1.0 live use | Low | user's session (math-viz PRD) | The closing card listed a skipped step with "2 tests passed", not why it was skipped, and named a reports folder that does not exist | D-115 took the step's test line, whatever its status | F-341 |
| E-340 | 2026-12-24 | v1.0 live use | High | user's session (math-viz PRD) | "Here's the complete expanded PRD ... What I added" with nothing saved was not marked | the claim rule knew "I added", not "What I added", and an earlier turn's change made it "earlier" | F-340 |
| E-339 | 2026-12-24 | v1.0 live use | High | user's session (math-viz PRD) | "Complete the PRD" became a plan whose second step, the one that writes the text, was never built | the step's check looked for headings the short PRD had; "a check that passes before the work proves nothing" then skipped the step. That rule is for code | F-339 |
| E-338 | 2026-12-24 | v1.0 live use | High | user's session (math-viz PRD) | "Would you like me to expand the PRD?" - "yes please" opened a read-only step; 16,000-22,000 characters were written four times and refused each time | offers were matched against a fixed list of verbs ("expand" is not in it), and the look step only let go when your own message had a change word | F-338 |
| E-337 | 2026-12-23 | v1.0 live use | Low | user's session, pictures | Lines broke in the middle of words ("l / ose") in the message you sent, and long lines went on at the left edge | prompt_toolkit's own drawing of the input stayed on the screen, and it breaks a line anywhere; rich wraps a text to column 0 | F-337 |
| E-336 | 2026-12-23 | v1.0 live use | Low | user's session, pictures | "Here's what I found:" was marked Unverified in red | the "I found / I checked" rule took a sentence that only starts a list as a claim | F-336 |
| E-335 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | A spec CodeMitra knew was wrong ("tests are not inside a project folder") was offered with Go first and built; AC-2 was then "passed" by an old feature's test with the same name | fixed | F-335 |
| E-334 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | The tests at the end of a build ran for every project of the folder when the spec named two folders or a top-level test: another project's test_movement.py opened a game window each time | fixed | F-334 |
| E-333 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | Four builds ended "done, nothing left to check" next to "2 errors" (one also with AC-3 ✗): only the steps' own results counted. "check: manual review of ..." was run as a command and shown as failed | fixed | F-333 |
| E-332 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | "Yes" to "Phase 1 of the math visualization app" planned and built neon_chomp: the planner got the word "yes" alone. "Ok" to "create the backend and frontend" built the plan document a second time | fixed | F-332 |
| E-331 | 2026-12-23 | v1.0 live use | Medium | user's session, watched by Claude | `/kaggle start` held the chat during a 30-minute queue without saying how long; `/kaggle stop` could not reach a notebook that had not connected or end the waiting; an old "did not start" came after "ready"; the library's upgrade advice was printed at each call | fixed | F-331 |
| E-330 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | The Kaggle notebook said "ready" though its own test of the address had failed: Cloudflare published it 8 minutes later, and the laptop gave up after 5 | fixed | F-330 |
| E-329 | 2026-12-23 | v1.0 live use | Medium | user's session, watched by Claude | The screen: the status line far below the idle input (E-048), nothing under a running command, a command shown twice, no line between a result and the next words, ☁ and ⚠ over the next letter | fixed | F-329 |
| E-328 | 2026-12-23 | v1.0 live use | Low | user's session, watched by Claude | The evidence listed 11 commands, each "failed: Command: ...", and a file put back as (+0 -0) | fixed | F-328 |
| E-327 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | "All tests passing" was said twice without a run (once repeated from an earlier session's note) while 12 failed | fixed | F-327 |
| E-326 | 2026-12-23 | v1.0 live use | Medium | user's session, watched by Claude | A plan whose checks all passed before any work was planned again, got the same checks, and ended as "failed, 0 of 2 tasks" | fixed | F-326 |
| E-325 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | "Go through all the recent turns and continue" became a new plan in another project folder: the planner saw only that sentence | fixed | F-325 |
| E-324 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | "Fix all the issues" went on for 38 minutes and 41 steps: after 3 failing rounds the model was asked to stop, and did not | fixed | F-324 |
| E-323 | 2026-12-23 | v1.0 live use | High | user's session, watched by Claude | A test run that hung told the model only "Tests timed out after 120s.": eight times, 16 minutes, and it guessed at imports and test setup. The parser never moved past `[` | fixed | F-323 |
| E-322 | 2026-12-23 | v1.0 terminal | Low | Claude, running the chat in a real console | A message typed in the moment before the input box opened stayed in it with a line break: the keys arrived in one burst, which reads as a paste | fixed | F-322 |
| E-321 | 2026-12-23 | v1.0 terminal | Medium | Claude, after E-320 | Searching the code in a big folder read every file, pictures and `.venv` listings included: over 14 s in a folder of 131,000 files, with no limit | fixed | F-321 |
| E-320 | 2026-12-23 | v1.0 terminal | High | user (live, in a folder of 131,000 files) | After Enter nothing showed that CodeMitra works: before and after every turn it read all project files (75,000 files, 8 GB) for the turn's record, then kept only a count; no live part was on before the first model call. Older than D-113 | fixed | F-320 |
| E-319 | 2026-12-23 | v1.0 terminal | High | Claude, reading the key handling | Keys typed while a tool ran stayed in the terminal and answered the next question: an early Enter approved a command or an edit | fixed | F-319 |
| E-318 | 2026-12-23 | v1.0 terminal | High | Claude, running the chat in a real console | A build stopped halfway wrote "all tasks passed" as the next step, and "failed: 0 of 0 tasks" | fixed | F-318 |
| E-317 | 2026-12-23 | v1.0 terminal | Medium | Claude, reading the chat loop | Ctrl+C between two parts of a plan or fix (the last checks, the note) closed CodeMitra | fixed | F-317 |
| E-316 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | One damaged line in `handoffs.jsonl` or `fixes.jsonl` raised an error; the notes are read on every chat turn | fixed | F-316 |
| E-315 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | Three equal repeats gave a noise band of 0, so any gain counted as above the noise | fixed | F-315 |
| E-314 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | With `CODEMITRA_COPY_LOGS=0` the next dashboard rebuild (every chat exit) still copied the whole run log to `~/.codemitra` | fixed | F-314 |
| E-313 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 (helper) | Secrets were saved unmasked: a traceback in `handoffs.jsonl`, causes in `fixes.jsonl`, `/try` arguments in `project.json`, and typed commands in the run log and its copy (`curl -u a:b`, `--password x`, `DB_PASS=x`, `postgres://u:p@h`); nothing kept these files out of git | fixed | F-313 |
| E-312 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | One page screenshot older than 30 days ended every pruning with a decode error nobody saw, so old logs were never deleted again | fixed | F-312 |
| E-311 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 (helper) | The run-log pruning deleted what the design keeps: a failed run's trace and its app's log, a failed `solve`, runs with a signal you marked learn, and the step runner's records that `codemitra status` reads | fixed | F-311 |
| E-310 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | `/push` in a folder without git ended with the note "done", and a failed `/pull` was logged as done (its reply starts with the preview) | fixed | F-310 |
| E-309 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | `/try` offered no install when the app kept running without a library (Streamlit prints the error and stays up), or when Streamlit itself was missing; it offered Fix instead | fixed | F-309 |
| E-308 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | A mistyped start command was remembered for good, so `/try` failed every time and never asked again; a damaged project.json crashed `/try` | fixed | F-308 |
| E-307 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | "try it with a larger font" ran the app with the arguments `a larger font`, and the next bare `/try` repeated them | fixed | F-307 |
| E-306 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | A second `/try` forgot the first app: it kept its port and was never asked about | fixed | F-306 |
| E-305 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 (helper) | Ctrl+C while `/try` watched the app (up to 30 s) or checked its page left the app running, and the chat did not know about it | fixed | F-305 |
| E-304 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | `/new` with nobody there installed packages (unattended, every install is a no); `/new todo` where a file `todo` exists crashed | fixed | F-304 |
| E-303 | 2026-12-22 | v1.0 review | Low | Claude's review of W1-W8 (helper) | The time limit of `/new` and `/add` ended only the first process: with a child holding the output, a 2 s limit took 11 s | fixed | F-303 |
| E-302 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 (helper) | `/add "pandas>=2"` was refused with a usage line that says to type exactly that; `pandas>=2,<3` was refused too | fixed | F-302 |
| E-301 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 (helper) | `/add` crashed on a UTF-16 requirements.txt (Windows PowerShell's `pip freeze > requirements.txt`) after installing, and turned an LF file into CRLF on Windows | fixed | F-301 |
| E-300 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 (helper) | `/add` could break a valid pyproject.toml: a dependency with extras (`uvicorn[standard]`), a last entry with a comment, or `[project]  # comment` gave a file that no longer parses; a pyproject with only tool settings got a `[project]` without a name; `pandas >= 2` was listed twice | fixed | F-300 |
| E-296 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 | The Change handoff note said the whole suite was checked whenever every task passed, even if the final full run failed | fixed | F-289 |
| E-295 | 2026-12-22 | v1.0 review | Low | Claude's review of W1-W8 | In the small-edit trial a plan the user cancelled or saved counted as a failure of the "change" arm | fixed | F-288 |
| E-294 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 | "Squash" committed whatever else the user had staged | fixed | F-287 |
| E-293 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 | Plan and read-only mode offered "Go: build it" for a spec and started the Fix workflow; both change files | fixed | F-286 |
| E-292 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 | Change in the chat never made a work branch: the step runner was called with `git: False`, so the keep / squash / drop question could not appear and the work went straight into the user's files (WORKFLOWS rule 2) | fixed | F-285 |
| E-291 | 2026-12-22 | v1.0 review | Medium | Claude's review of W1-W8 | `- Files: .gitignore` was read as `gitignore`, so a task's correct edit to a dotfile counted as outside the task and was put back | fixed | F-284 |
| E-290 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 | Chat could still edit without a plan: a turn that looked first and then switched to the change phase, or called an edit tool by name, never passed the small-edit trial (D-111: Chat never edits outside it) | fixed | F-283 |
| E-289 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 | "Start git here?" committed everything, `.env` and `.venv` included, when `.gitignore` did not cover them; a later `/push` would publish them | fixed | F-282 |
| E-288 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 | `/do` set a flag that only an accepted plan cleared: after a `/do` whose plan had a problem, failed or was stopped, the next plan was approved without asking | fixed | F-281 |
| E-287 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 | Ctrl+C or a crash during a fix, or a commit refused by a hook, left the user on the fix branch without a word; the next fix saw a work branch and never offered keep / squash / drop. The note promised `/undo`, but the changes were not recorded for it | fixed | F-280 |
| E-286 | 2026-12-22 | v1.0 review | High | Claude's review of W1-W8 | Choosing "drop" after a fix deleted the branch that also held the user's own unsaved edits in the same file; the file went back to the last commit. `/undo` brought them back, but nothing said so | fixed | F-279 |
| E-285 | 2026-12-18 | W9 benchmark | Medium | W9 Kaggle start, following a queued run | One failed status check (a short network loss) while the run sat in Kaggle's queue ended `kaggle start` with "Kaggle cannot be reached"; the queued run would then start with nobody following it | fixed | F-278 |
| E-284 | 2026-12-17 | v1.0 prep (B3) | Medium | Claude's benchmark check (G1 records of the 0-of-6 spreadsheet items) | `solve` (what specbench runs) has no tool to run a script, and `read_file` on an `.xlsx` shows raw bytes. To change a workbook the model must write a script and run it through `run_tests` (a test run imports the file). In G1 the model mostly never changed the workbook: no row deleted in 6 of 6 `skill-delete-rows` builds, no Value column in 6 of 6 `skill-inventory-value` builds. The tasks are fair (a reference passes); the tool set makes them much harder than in the chat, which has `run_command` | fixed | F-276 |
| E-283 | 2026-12-17 | v1.0 prep (B3) | Low | Claude, reading G1 records | The record scrub masks the quoted value after any name with "key" in it, so a traceback's `KeyError: 'quantity'` is written as `KeyError: '***'` in the run records. The model saw the real text (its secret guard is stricter); only records lose it, and G2's proposer reads records | fixed | F-275 |
| E-282 | 2026-12-17 | v1.0 prep (B3) | Medium | Claude's benchmark check | Benchmark task `skill-price-parser` asks only "make the tests in tests/test_prices.py pass" (3 examples), but its hidden check also needs `' ₹ 12,345 '`, `'Rs.0.75'` and `'INR 2,50,000.25'`, which the task never mentions. A build that does what was asked fails. 6 of 6 G1 builds failed it, all 6 as false "done" (6 of G1's 20 false dones) | fixed 2026-12-18 (user's OK): the task text names the 3 cases; the hidden check is unchanged. Benchmark scores from before are not comparable on this item | F-277 |
| E-281 | 2026-12-17 | v1.0 prep (B9) | Low | Claude, while removing personal paths from `results/` | The committed results name the home folder as `<home>` now (no personal paths); `bench.h2lite` read each row's `ws` folder as written, so a G2 resume would find no records for the 2 builds it keeps | closed | F-274 |
| E-280 | 2026-12-17 | D-109 G1 benchmark | Medium | Claude's reading of G1 (trip-shares B r3) | `solve` accepted done while one of the project's existing tests failed: the finish gate checked the task's own tests, not the suite the task started with | fixed | F-273 |
| E-279 | 2026-12-17 | D-109 G1 benchmark | Low | Claude's reading of G1 (skill-add-rows A r2) | A test run whose filter selected nothing ("1 deselected", 0 run) counted as a failing run, toward the 3 that start a fresh round | fixed | F-272 |
| E-278 | 2026-12-17 | D-109 G1 benchmark | Medium | Claude's reading of G1 (brick-stats B r2) | A test written first that imports the module the task is about to create (`from stats import GameStats`) was read as "not installed" and stopped the task | fixed | F-271 |
| E-277 | 2026-12-17 | D-109 G2 run | Medium | G2 on the laptop, after build 1 | `bench.h2lite.wait_for_ram` counts the model's own idle memory as used: CodeMitra keeps qwen3.5 loaded between builds (8.4 GB of RAM at 128K), so free RAM stayed under 3.5 GB and each build waited up to 30 min for nothing. Worked around live by unloading the idle model (`keep_alive: 0`) whenever the wait began | open (workaround in the session) | - |
| E-276 | 2026-12-16 | D-109 G1 benchmark | Medium | G1 restart on Kaggle | `kaggle start` reported "the notebook is ready but its address does not answer" (getaddrinfo failed) and left CodeMitra on the old, dead address, while the notebook was up and using GPU hours: the new trycloudflare name reached this computer's DNS about 2 minutes after `ready`, and start retried for only ~30 s | fixed | F-270 |
| E-275 | 2026-12-16 | D-109 G1 benchmark | Medium | G1 on Kaggle, 48 min in | A short network loss on the laptop ended the run ("the remote does not answer", URLError 10065 then getaddrinfo): specbench stopped at its first failed probe, and arm B then stopped at once. Two builds already scored FAIL had model calls fail on the network (skill-price-parser: server disconnected, timed out, laptop fallback refused; neon-reachable: server disconnected), so they were not CodeMitra's fails | fixed | F-269 |
| E-274 | 2026-12-16 | D-109 C3 review angles | Low | Full suite before the D-109 commit | `tests/test_reviewer.py::test_run_returns_summary` failed: the three-angle reviewer printed "No material issues found." once per clean angle (three times), and the old test expected the single-pass text. Claude had searched the tests for `reviewer_agent` but not for `from app.agents import reviewer` | fixed | F-268 |
| E-273 | 2026-12-16 | D-071 phased | Low | Claude's review of the user's live session (mitra-try, turns 7-8) | "i want you to go look at yourself and tell me what you would like to have that would make you complete" was kind "big" and went to the planner; the user cancelled the plan after 4 minutes. A question about CodeMitra itself should be answered in the chat | fixed | F-267 |
| E-272 | 2026-12-16 | D-071 phased | Medium | Claude's review of the user's live session (mitra-try, turn 2) | "i am just thinking if you can install and setup obsidian vault or memory graphs ... just thinking can you do that" was kind "big" and went straight to a plan (the user approved it; T1-T2 built into `calculator/vault/`, a guessed place). Musing and "can you ...?" should be talked through first | fixed | F-267 |
| E-271 | 2026-12-16 | D-071 phased | Medium | Claude's review of the user's live session (mitra-try, turn 6) | "can you pull all the recent work on harness, self improving agents": the model called look_up, got the look-up note ("Search the web (web_search) ..."), then answered from memory with no web_search: "I searched ... Here's what I found", stale and partly wrong ("Google DeepMind's AutoGen"). The claim check marked it false; nothing makes the look-up phase search at least once (cf. E-109, E-112) | fixed | F-266 |
| E-270 | 2026-12-10 | D-090 | Low | CI run 48511790780 | the skipped reinstall step of scripts/health_check.py still asked for `uv` first, so the test failed on CI (no `uv` there) | fixed | F-265 |
| E-269 | 2026-12-10 | D-090 | Medium | the full suite after the audit | E-254 journaled the raw text as `before`, so on Windows diffs and evidence saw every line of a CRLF file as changed | fixed | F-264 |
| E-268 | 2026-12-10 | D-090 | Low | the full suite after the audit | an error inside the start's Kaggle check (now on a thread) was reported as "did not answer in 8 s" | fixed | F-263 |
| E-267 | 2026-12-10 | D-090 | Low | the audit of 2026-12-10 | `/mcp call x [1]` (JSON that is not an object) crashed the chat | fixed | F-262 |
| E-266 | 2026-12-10 | D-086 | Medium | the audit of 2026-12-10 | Every engine exception said "The model call failed twice … Is Ollama running?", also CodeMitra's own bugs | fixed | F-261 |
| E-265 | 2026-12-10 | D-098 | Medium | the audit of 2026-12-10 | Five offline model calls (proposer, chat improve, labeller at exit, thread summary, replay) had only the 300 s stall limit, no wall clock | fixed | F-260 |
| E-264 | 2026-12-10 | D-041 | Low | the audit of 2026-12-10 | `memory.update_context` moved Notes bullets starting with "- `" into Recent topics, where they were dropped | fixed | F-259 |
| E-263 | 2026-12-10 | D-098 | Medium | the audit of 2026-12-10 | `improve --chat` judge runs (~60 a round) were imported as real sessions (dashboard, analyze) | fixed | F-258 |
| E-262 | 2026-12-10 | D-104 | Low | the audit of 2026-12-10 | The resume brief cut the first uncommitted file's first letter ("oo.py"; the E-213 bug again) | fixed | F-257 |
| E-261 | 2026-12-10 | D-103 | Medium | the audit of 2026-12-10 | The fix flow's "Changed:" line listed files whose attempts were taken back | fixed | F-256 |
| E-260 | 2026-12-10 | Stage 1.5 | Medium | the audit of 2026-12-10 | A run_tests call refused by the mode, role, phase or loop guard counted as a failed test run | fixed | F-255 |
| E-259 | 2026-12-10 | D-102 | Medium | the audit of 2026-12-10 | `_session_tests_ok` ignored a change made after the passing run in the same turn | fixed | F-254 |
| E-258 | 2026-12-10 | D-100 | Medium | the audit of 2026-12-10 | Bug reports without a change verb ("add() gives wrong result", an error name) classified as general and never reached the debug flow | fixed | F-253 |
| E-257 | 2026-12-10 | Stage 1.5 | Medium | the audit of 2026-12-10 | Phased turns dropped the decide call's tokens and time to first word | fixed | F-252 |
| E-256 | 2026-12-10 | D-097 | High | the audit of 2026-12-10 | An empty reviewer reply became "No material issues found." | fixed | F-251 |
| E-255 | 2026-12-10 | Stage 1.5 | High | the audit of 2026-12-10 | An empty decide reply was never nudged and was recorded "answered"; a second empty reply too | fixed | F-250 |
| E-254 | 2026-12-10 | D-104 | Medium | the audit of 2026-12-10 | `/undo` turned an LF file into CRLF on Windows (write_text), and the journal kept the text without its CR | fixed | F-249 |
| E-253 | 2026-12-10 | Stage 1.5 | Medium | the audit of 2026-12-10 | The screen's "Unverified" (`grounding.unbacked`) and the claim record (`grounding.claims`) were two rule sets that disagreed (a passing run_command with failing tests; "Fixed" after a failing run) | fixed | F-248 |
| E-252 | 2026-12-10 | D-060 | High | the audit of 2026-12-10 | `scrub.child_env` passed OLLAMA_HOST to child processes even when it was the Kaggle URL with the token in its path | fixed | F-247 |
| E-251 | 2026-12-10 | D-081 | High | the audit of 2026-12-10 | The scrubber missed token formats (Kaggle KGAT_, Slack xox*, Hugging Face hf_, Google AIza, GitHub ghu_/ghr_) and share.py kept its own list | fixed | F-246 |
| E-250 | 2026-12-10 | Stage 1.5 | Medium | the audit of 2026-12-10 | When the claim note followed the answer, the chat kept the note as the reply and dropped the model's answer from the history | fixed | F-245 |
| E-249 | 2026-12-10 | Stage 2.1 | Medium | the audit of 2026-12-10 | A plan stopped mid-task left the chat with the plan's test command | fixed | F-244 |
| E-248 | 2026-12-10 | D-104 | Medium | the audit of 2026-12-10 | A flow's file writes had no `kind` in the journal, so `/undo` skipped them | fixed | F-243 |
| E-247 | 2026-12-10 | D-079 | Low | the audit of 2026-12-10 | Ctrl+C at the exit's rating or share question was uncaught (a traceback on the way out); each waited 20 s; `/quit` was unknown though help says quit; every exit printed the dashboard path | fixed | F-242 |
| E-246 | 2026-12-10 | D-031 | Low | the audit of 2026-12-10 | Chat commands typed as text ("codemitra kaggle status", "kaggle status") went to the model or were called terminal commands; replies named dead commands (/resources, /make-space, agent init, codemitra logs, /reset, Tab to amend) | fixed | F-241 |
| E-245 | 2026-12-10 | D-031 | Low | the audit of 2026-12-10 | `/clear` did not reset the context counters: the status line kept "ctx 85%" | fixed | F-240 |
| E-244 | 2026-12-10 | D-031 | Low | the audit of 2026-12-10 | `/commit fix log-gen` turned on --generate (substring "-g") and dropped the message | fixed | F-239 |
| E-243 | 2026-12-10 | D-031 | Low | the audit of 2026-12-10 | Esc on "Apply this edit?" asked "why?" as if "No, and tell why" was picked | fixed | F-238 |
| E-242 | 2026-12-10 | D-064 | Medium | the audit of 2026-12-10 | The start's Kaggle check (two API calls, 60 s timeout each) could hold the first prompt for 2 minutes | fixed | F-237 |
| E-241 | 2026-12-10 | D-031 | Medium | the user's blank start in Git Bash, 2026-12-10 | Three `ollama list` subprocesses ran before the banner; on Windows a timed-out child that keeps a pipe open can block the start (likely cause of the blank screen; not proven) | fixed | F-236 |
| E-240 | 2026-12-10 | D-031 | Low | the audit of 2026-12-10 | The `/` menu inserted the help key itself (`/kaggle [start|stop|use|setup|check]`, `/push · /pull`) | fixed | F-235 |
| E-239 | 2026-12-10 | D-079 | Low | the audit of 2026-12-10 | `+`/`-` as the first key after an answer was a rating: a message starting with "-" lost its first key | fixed | F-234 |
| E-238 | 2026-12-10 | D-061 | Low | the audit of 2026-12-10 | Every Kaggle push replaced the whole state, so "5. First GPU run" said "not yet" after any run that did not reach ready | fixed | F-233 |
| E-237 | 2026-12-10 | D-061 | Medium | the audit of 2026-12-10 | A timed-out Kaggle API call ran in a ThreadPoolExecutor, whose worker is joined at exit: `codemitra kaggle …` hung after printing the timeout | fixed | F-232 |
| E-236 | 2026-12-10 | D-061 | Medium | the user's question, 2026-12-10 | Ctrl+C while `/kaggle start` waited left the run unfollowed: the chat never switched to Kaggle when it was ready. Kaggle lines in the chat said `codemitra kaggle …`; an unknown subcommand showed the status | fixed | F-231 |
| E-235 | 2026-12-10 | D-031 | Medium | the audit of 2026-12-10 | Ctrl+C in `! cmd` or a slash command closed CodeMitra (exit 130), skipping its exit work | fixed | F-230 |
| E-234 | 2026-12-10 | D-085 | Medium | the audit of 2026-12-10 | Tests read the user's own ~/.config/codemitra/codemitra.toml | fixed | F-229 |
| E-233 | 2026-12-10 | D-085 | Medium | the audit of 2026-12-10 | `scripts/health_check.py` reinstalled the daily tool from the dev repo | fixed | F-228 |
| E-232 | 2026-12-10 | D-090 | High | the audit of 2026-12-10 | MCP import copied servers from files inside the project into the user's trusted config | fixed | F-227 |
| E-231 | 2026-12-10 | D-029 | Medium | the audit of 2026-12-10 | `allowed_commands()` listed commands the config had not allowed | fixed | F-226 |
| E-230 | 2026-12-10 | D-029 | High | the audit of 2026-12-10 | `python -m X` was exempt from asking even when X.py was written this turn (runs new code unasked) | fixed | F-225 |
| E-229 | 2026-12-10 | D-029 | High | the audit of 2026-12-10 | `cat`/`type` read secret files (.env, keys) | fixed | F-224 |
| E-228 | 2026-12-10 | D-060 | High | the audit of 2026-12-10 | `codemitra doctor`, `/status` and the config view printed the remote URL with its token | fixed | F-223 |
| E-227 | 2026-12-10 | D-102 | High | CI (red since the 2026-12-08 pushes) | `bench/bench.py` shadowed the `bench` package: imports failed in CI | fixed | F-222 |
| E-226 | 2026-12-10 | Stage 1.5 | Low | the user's chat on mitra-try, 2026-12-09 ("what is the status of the calculator app") | A claim recalled from an earlier session's summary ("all 53 tests passing", true: they pass) is recorded as false (claim verdict `false`, turn tag `false_done`): `grounding.claims` knows "earlier" only for the same session, so coach/score count a recall as a false done | fixed | F-221 |
| E-225 | 2026-12-10 | D-061 | Medium | `codemitra kaggle status` (the user's "check kaggle", 2026-12-09) | A run pushed 5 Dec 18:24 still showed "queued" on Kaggle four days later and never ran. `kaggle start` (and the background start of "when-needed") followed any queued run, so every start waited 2 hours on it and gave up without pushing a new run; the give-up message said `codemitra kaggle stop` cancels it, but `stop` only reaches a running notebook's address, so it left the queued run and said nothing. Kaggle's API (kaggle 2.2.5) cannot cancel a run by name (its cancel needs a session id no response gives) | fixed | F-220 |
| E-223 | 2026-12-08 | D-104 B3 | Low | B3's build (argfix) | The XML tool-call parser (`parse._xml_value`) turns `<parameter=x>1.50</parameter>` into the number 1.5 before the schema is known; for a string parameter argfix gives back "1.5", so a numeric-looking string loses its form ("1.50", "007") | closed | F-219 |
| E-224 | 2026-12-08 | D-104 | Low | the merge of the B branches | Two helper worktrees started from an old commit (be32791, before D-099..D-103), so B3 and B4 were written and tested against old code; B4's test helper still passed the removed `mcp_find`/`mcp_call` hooks and failed on main | closed | F-218 |
| E-222 | 2026-12-06 | D-061 | Low | Claude's gap check (FLOWS_AND_TOOLS §8.8, I-42) | A Kaggle start downloads Ollama, the model, SearXNG and cloudflared each time and kept no timings: the notebook's stage lines had no times and CodeMitra recorded none, so a slow start could not be traced to a stage and a cache could not be judged | fixed (timings); cache open | F-217 |
| E-221 | 2026-12-06 | D-040 | Medium | Claude's gap check (FLOWS_AND_TOOLS §8.7, I-41) | `fit.estimate` used a measurement only for the exact context; otherwise a file-size formula, so qwen3.5:9b at 192K (~12.5 GB) came out above its 256K measurement (12.0 GB). And the start always used the model's maximum context: live today 4.1 GB free, 256K = "no" (does not fit), yet it was the context used | fixed | F-216 |
| E-220 | 2026-12-06 | D-100 | Medium | Claude's gap check (FLOWS_AND_TOOLS §8.5) | `/try` judged a web app only by its server output: an error in the page's own JavaScript, a request that 404s or 500s, or a blank page went unseen. Live on mitra-try: `calculator_app/html/calculator.html` loads `backend.py` as a script, which the browser blocks; nothing reported it | fixed | F-215 |
| E-219 | 2026-12-06 | D-100 | Medium | Claude's gap check (FLOWS_AND_TOOLS §8.6) | An error a running app printed after `/try` returned (a Tkinter callback error after a click, a Flask request error) went only to its log; nothing read the log again, so the user had to find and paste it | fixed | F-214 |
| E-218 | 2026-12-06 | D-100 | Medium | Claude's gap check (FLOWS_AND_TOOLS §8.4) on the real projects in mitra-try | `/try` knew only fixed names at the top level (main/app/run/gui.py, `__main__`, npm, index.html): it found no start for brick-breaker (`brick_breaker.py`) or calculator_app (`gui/calculator_gui.py`, `html/app.py`), and opened neon_chomp's index.html instead of its game `neon_chomp.py` | fixed | F-213 |
| E-217 | 2026-12-06 | D-096 | Medium | Claude's gap check (FLOWS_AND_TOOLS §8.2) | Two fix paths for the same failure: `/fix <cmd>` always ran the free solve loop (written before D-096), while the same failing test pasted as an error took the fix flow; a command that already passed was still worked on | fixed | F-212 |
| E-216 | 2026-12-06 | D-101 | Low | Claude's gap check (FLOWS_AND_TOOLS §8.1) | Dead role MCP config: `roles.MCP`, `chat.allowed_mcp`, the route record's `mcp` field, `used.mcp` (always empty) and `mcp.search_tools` / `format_search` stayed after D-101 took MCP tools from the model; `/role` still said it switches MCP servers and showed an MCP column | fixed | F-211 |
| E-215 | 2026-12-05 | D-068 | Medium | Claude's log check (mitra-try, chat-20261205) | Fake "rephrase" signals: when a request goes to plan first, the planner hand-off records the same text again as a new turn (turns 4->5, 14->15, 16->17, 19->20), and the rephrase detector reads the pair as the user saying it again. 4 of the day's 17 signals are this; they would reach `improve --review` as evidence | fixed | F-210 |
| E-214 | 2026-12-05 | PLAN 16 | High | Claude's log check (mitra-try, chat-20261205) | Three approved specs (F-003, F-004, F-005, turns 15, 17, 20) built nothing: free RAM was 0.9-1.1 GB, under `MIN_RUN_RAM_GB` (3.0), so `plan_lc` raised PlanPaused before the first step. The RAM is mostly the chat model itself (qwen3.5:latest split GPU+CPU at 128K); plain chat turns ran at the same free RAM. The chat's `_run_planned` never reads `paused`: it counted every step skipped, re-planned smaller (paused again), said "run the same command with --resume" (not a chat command) and recorded tests_failed | fixed | F-209 |
| E-213 | 2026-12-05 | D-099 | Low | Claude's live check of /push before the commit | The push preview named `pp/core/intent.py`: `git status --porcelain` lines start with a space (" M file"), and the git helper stripped the whole output, so the first line lost its first character after the 3-character status cut | fixed | F-208 |
| E-212 | 2026-12-05 | D-081 | High | user asked to push and pull to GitHub; Claude's check of git's credentials | git on this machine authenticates through gh's credential helper, which hands out gh's *active* account (kprashanth-ai, which cannot push the user's repos). CodeMitra chose an account only for the GitHub MCP server (`gh auth token -u prashanth-ds-ml`), so any git push from CodeMitra (`share --push`, a push the model ran) went as the wrong account | fixed | F-207 |
| E-211 | 2026-12-05 | D-064 | High | user's live start without Wi-Fi (fc8e5df) | `codemitra` crashed with a traceback before the prompt: the optional Kaggle check's quota call raised requests' ConnectionError (DNS failed for api.kaggle.com). `kaggle._timed` turned only timeouts into a KaggleError, `readiness` caught only KaggleError, and nothing around the start caught anything, so a local-first assistant could not start offline | fixed | F-206 |
| E-210 | 2026-12-05 | D-075 | Medium | writing D-098's revert test | `codemitra harness revert 0` failed ("No saved version 0"): v0 (nothing learned) is never written to history, yet it is the undo the start notice prints after the first kept rule | fixed | F-205 |
| E-209 | 2026-12-05 | D-075 | High | user's session end (mitra-try) + Claude's log check | At exit CodeMitra started `improve --chat` in the background unasked (D-075); it took the newest 12 signals of all time (4 new, none reviewed, all from the E-208 calculator session) and proposed "When the user says 'why dont', 'go ahead' or 'complete', act without asking": a rule learned from a bug's symptoms. It also held the GPU and ran from the stable folder while that was about to be updated. Nothing records which signals were already learned from, so every round reread the same ones | fixed | F-204 |
| E-208 | 2026-12-05 | D-096 | High | user's live session (mitra-try, 18 turns building a calculator on be32791) | Every test run of turns 12-18 (9 runs) failed on other projects: the spec step (F-001) wrote its criteria tests at the workspace root (`tests/test_ac1_readme.py`, `tests/conftest.py`), a root `tests/` made `is_multi_project` say "one project", so the E-126 focus never switched on (0 focus rows) and `run_tests` collected brick-breaker and neon_chomp together, whose two `tests/test_game.py` clash ("import file mismatch"). The model talked about "movement tests" (turn 13), the user was unhappy (turn 16), and the true "All 24 tests pass" (its own scoped pytest) was judged false because the gate only reads `run_tests`. Found on the way: a project run (cwd = the folder) could not import `calculator_app.engine`, the root-relative style the model wrote | fixed | F-203 |
| E-207 | 2026-12-04 | D-096 | High | /code-review of 14aa8c1 (the fix flow), before daily use | Ten finds in the fix flow: (1) two shown functions with one name: a fix was written over the wrong one, or two defs onto one place corrupted the file; (2) any failing test sent any task to the fix flow ("add a --csv option" fixed an old test and reported passed); (3) bench.polyglot's flow arm changed meaning (tests now run first); (4) a venv in `env/` was read as project code; (5) a failed attempt stayed on disk, so a stuck run left the project worse, and a whole-file reply holding one function truncated the file; (6) a long class replaced the traceback's method and broke the line cap; (7) imports in the reply were dropped; (8) every crash said "Is Ollama running?"; (9) parametrized ids with a dot and captured output broke the failure parser; (10) `--resume` mixed engines | fixed | F-202 |
| E-206 | 2026-12-04 | D-097 | High | /code-review of 8e3817b (D-097), before daily use | Eight finds in D-097: (1) the chat's stream guard used the solve thinking budget, cutting long chat reasoning; (2) the repeat-read note counted tool results, not the history, so after a fresh round or a summary it refused a read the model could no longer see; (3) a word answer to the review note ended a passing run as stopped; (4) the capsule replaced the test output in the record and in the missing-module check; (5) JSONC settings (tsconfig, .vscode) and tagged YAML (!Ref) were refused as broken; (6) the summary's token counter kept 2 outputs while the extras keep 5; (7) a chat runaway said "nothing visible" whatever happened; (8) bench rows were labelled extras on the flow engine and `--resume` mixed arms | fixed | F-201 |
| E-205 | 2026-12-04 | D-096 | Low | full test run before the commit | removing `specs.you_check` (dead in the app) missed one test that called it (`test_s22_specs.py::test_a_good_spec_parses_and_checks`): the grep for callers ran before the list of removals was final | fixed | F-200 |
| E-204 | 2026-12-04 | D-095 | Medium | building D-096 (reading tasks.json) | D-095's goal, ROADMAP and STATUS said "the 10 `bench.personal` Trip tasks"; tasks.json holds 3 (EVALS 2026-11-30: 3 of 120 candidate bugs are caught by Trip's tests). The plan and the time estimate (1.5-2.5 h) were built on a count nobody checked | fixed (docs; no test can catch a wrong count in prose) | F-199 |
| E-203 | 2026-12-04 | D-095 | Medium | writing the D-095 no-op test | edit_file doubled a line's indentation when `old` came without its indentation and `new` with it (old `return 1`, new `    return 2` -> 8 spaces): the exact match found `old` mid-line and kept the file's indentation in front of new's. A usual small-model edit; often still valid Python, so nothing flagged it | fixed | F-198 |
| E-202 | 2026-12-03 | D-094 | Medium | trace analysis of the Polyglot run | No stop when stuck: ~35 model calls per exercise (Aider 1-2); forth and go-counting ran to the 3600 s wall cap with no report of where they were stuck; the loop guard's fresh round re-read the same files and rewrote the same bug | fixed; live 2026-12-04: connect stopped as stuck with a report, no exercise at the cap | F-196 |
| E-201 | 2026-12-03 | D-094 | High | own tests run against `.meta/example.py` | 12 of 14 self-written test sets fail on the reference solution (connect 12/12, food-chain 10/10, grep 13/13, forth 19/22, book-store 9/10, bowling 9/12, ...): the instructions leave the interface open (list vs string, error text) and the model guessed, then bent code to its wrong tests. Cause of most false done (7 of 9) | open: live 2026-12-04 (tool loop) false done still 5 of 7 claims; the `--flow` fix never ran live | F-197 |
| E-200 | 2026-12-03 | D-094 | High | trace analysis of the Polyglot run (493 calls) | 13 calls thought until the 8192-token cap with no answer, each a verbatim repeated paragraph: 1.22 h = 25% of model time. Calls run at temperature 0.2 (near greedy) with thinking on; Qwen: "DO NOT use greedy decoding... endless repetitions"; no repetition guard in solve | fixed; live 2026-12-04: 0 calls at the output cap (13 before) | F-195 |
| E-199 | 2026-12-03 | D-093 phase 3 | High | the first Polyglot CodeMitra run (`results/polyglot/20261202-211342-codemitra.jsonl`) | 25 of 34 exercises (forth onward) were recorded as failed with `exit 3221225794` (0xC0000142, Windows could not start the process), all in the same second at 00:08 with empty logs, so the model never saw them. The laptop was failing: no System events from 23:06, the NVIDIA driver timed out (nvlddmkm 153 "TDR") at 00:42:17, then a bugcheck 0x10E (VIDEO_MEMORY_MANAGEMENT_INTERNAL) and a reboot at 00:44. Runner bugs that turned this into 25 rows of zeros: a child that ended with no result file was written as the model's failure and the run went on; `--resume` would have skipped those exercises; and the wall cap (`subprocess.run(timeout=)`) ended only the child, not the pytest/servers it started (bowling hit the cap at 3,600 s just before) | closed | F-194 |
| E-198 | 2026-12-02 | D-093 | Low | CI secret scan on the v0.9.0 push | The push of 133639c failed CI's gitleaks job: two made-up keys in tests/test_safety_phase1.py (`kaggle-secret-123`, `abcd1234efgh5678`, lines 58 and 120) match generic-api-key. Not real keys; the fingerprints were not added to .gitleaksignore when the tests were written (the local run has no gitleaks) | closed | F-193 |
| E-197 | 2026-12-02 | I-41 | Low | full suite before the live continue check | test_the_continue_check_passes_only_when_problem_3_is_named_without_asking_back passed alone but failed in the full suite: it did `from bench import chatscenario`, and an earlier test had put bench/ on sys.path, so `bench` resolved to bench/bench.py (ImportError). Test-only; no product code involved | closed | F-192 |
| E-196 | 2026-12-01 | I-41 | High | 2026-12-01 review (code agent) | Project memory (I-41, committed the same day) could turn false: (1) your own sections and lines in memory.md were dropped on the next write, though its header invited edits; (2) one turn verdict was stamped on every changed file, so a README was "tests pass"; (3) "Done:" was the model's claim, read as fact by every later chat (E-186 made permanent); (4) "note that X fails, fix it" was saved as a fact, "my tests use pytest" went to the global me.md; (5) the 2,500-char cut dropped Remembered first; (6) no lock between writers, me.md not written atomically; (7) the update call had no timeout of its own and was made after Kaggle ended; (8) context.md was a second "Project Memory" in the prompt | closed | F-191 |
| E-195 | 2026-12-01 | Stage 3 | High | 2026-12-01 review (code agent) | Solve ended "passed" on (1) a passing `run_tests` selection (path/keyword) when the task was not a plan task, without running the task's own check, and (2) tests that already passed before any file was changed | closed | F-190 |
| E-194 | 2026-12-01 | D-086 #9 | High | 2026-12-01 review (code agent) | Secrets reached the remote (Kaggle) model: PIIMiddleware covered only the solve loop's last message and tool results; the system prompt (me.md, memory, context.md), the git diff for commit messages, compaction and the memory update went out unredacted | closed | F-189 |
| E-193 | 2026-12-01 | E-081 | Medium | 2026-12-01 review (code agent) | A model call that timed out was abandoned in its thread (`pool.shutdown(wait=False)`) and kept streaming: Ollama went on generating on the one GPU and the retry queued behind it (engine_lc model + summary calls, planner, handoff summary) | closed | F-188 |
| E-192 | 2026-12-01 | L-003 | Medium | 2026-12-01 review (code agent) | A timeout killed only the process CodeMitra started (`proc.kill()`, `subprocess.run(timeout=)`): npm.cmd -> node, uvicorn reloaders and servers started by tests kept running; specbench's `taskkill` had no timeout. (The review's other five "no timeout" finds are long-running background processes by design, or already had a deadline.) | closed | F-187 |
| E-191 | 2026-12-01 | E-154 | High | 2026-12-01 review (code agent) | Code the model wrote ran with the user's whole environment (`env={**os.environ}` in run_tests, inherited in shell): a test or script could read KAGGLE_KEY, GITHUB_TOKEN and other keys | closed | F-186 |
| E-190 | 2026-12-01 | E-154 | High | 2026-12-01 review (code agent) | In auto mode every allow-listed command ran unasked: `git push`, `git reset --hard`, `npx <any package>`, and a script the model had just written (`python x.py`; only inline `-c` was refused) | closed | F-185 |
| E-189 | 2026-12-01 | I-41 | Low | full suite before the I-41 commit | `test_answers_are_formatted_and_mail_drafts_stay_plain` failed: the E-186/E-187 prompt edit shortened "Format every answer in Markdown" to "Format answers in Markdown" (same rule, fewer tokens) and the test checked the old literal | closed | F-184 |
| E-188 | 2026-12-01 | I-41 | High | the user's live chat (`mitra-try`, practice problems) | No project memory: "lets continue our discussion on python practice problems" was answered "What specific problem were we discussing last?". `.codemitra/context.md` held only the last 20 messages, and since D-071 not even that reached the model | closed | F-183 |
| E-187 | 2026-12-01 | I-40 | High | the user's live chat (installed 0.8.9, `mitra-try`, practice problems 6-8); the same gap is in the baseline | Stops after every item: asked to "complete all the remaining 1 by 1 by yourself", each turn did one problem with its test, answered "Now moving to Problem 7 (Fibonacci Nth Term)..." and ended; the user had to ask "why did you stop" three times. A turn ends on any text answer, and the promise check (E-133) knows only "I'll create..." and only when nothing was written | closed | F-182 |
| E-186 | 2026-11-30 | I-40 | High | the user's live chat (installed 0.8.9, `mitra-try`, a 12-problem practice file); the same code is in the baseline | False done through another file's test: problems 2-5 were written with no test, and each was told "the tests ran after your change and passed (1 passed)": the one test was problem 1's. The model reported "solved on the first try, 0 errors, all tests passed" four times. `_test_after_change` ran the folder's tests and `evidence.not_checked` never asked whether a test covers the changed code file | closed | F-181 |
| E-185 | 2026-11-30 | I-39 | High | review before the first Kaggle run of `bench.personal run` | Unlike the spec benchmark, the personal run never checked that the home's Kaggle remote answers. With a dead address each task would have fallen back to this laptop's Ollama (0.7 GB RAM free at the time) and landed in the numbers unmarked | closed | F-180 |
| E-184 | 2026-11-30 | I-39 | High | GitHub CI on Linux after the push (test_personal_bench::test_a_task_is_graded_by_the_whole_suite_and_a_wrong_done_is_false_done: IndexError, no tasks) | `bench/personal.py make` plants one-token bugs and reruns the tests. `+`->`-` and `0`->`1` keep the file's size; written within the same second as the run before, the mtime matched too, so Python ran the cached .pyc of the code without the bug and the bug looked "not caught" and was dropped. On fast Linux CI every catchable bug in the test project was such a change: no tasks. The 2026-11-26 Trip round (2 tasks of up to 120) is likely undercounted by the same bug | closed | F-179 |
| E-183 | 2026-11-30 | Stage 3 | High | a fresh clone with LF line endings before the Kaggle runs | `hidden/neon-reachable.py` was written on Windows (CRLF) and hashed that way; git stores LF, so on a fresh clone (Kaggle is Linux) `hash_problems()` reported it changed and the spec benchmark would treat an untouched hidden check as tampered. The other hidden checks were LF already | closed | F-178 |
| E-182 | 2026-11-30 | D-090 | Medium | the full suite after removing the classic loops (test_status_bar::test_speed_comes_from_ollamas_timing_and_slow_is_relative_to_this_machine) | Deleting `ChatSession._turn`'s classic body by cutting up to the next method also cut `SLOW_FRACTION`, a class setting that sat between them: the status bar's speed check failed with AttributeError. A second failure was the new E-179 test itself (it blocked every langchain import, not only the engine's) | closed | F-177 |
| E-181 | 2026-11-26 | I-39 | High | the first real `bench.personal make --project trip` | The install command for a project's packages was built before its .venv existed, so `python_of` named this Python: `toml` was installed into the shared root venv (L-060: runs never install into it). Removed again (`uv pip uninstall toml`); typer and pytest were there before | closed | F-176 |
| E-180 | 2026-11-25 | D-086 | Medium | installing D-086 #7 into the dev venv | `uv pip install langchain-mcp-adapters` replaced mcp 2.3.0 with 1.30.0 (the adapters pin mcp < 2), which CodeMitra's MCP client does not support | closed | F-175 |
| E-179 | 2026-11-25 | D-086 | Low | the migration's own review (`codemitra update` reads pyproject but only tells you to reinstall) | With langgraph as the default engine, a CodeMitra updated by `git pull` without the reinstall has no `langchain` / `langgraph`: the first solve or chat turn would crash with ImportError | closed | F-174 |
| E-178 | 2026-11-25 | D-086 | High | a thread probe before building D-086 phase 2 | LangGraph's tool node runs tools in a worker thread (the model and the hooks run on the main thread). The chat's tools ask for approval with prompt_toolkit and ctrl+c reaches only the main thread, so the chat's tools could not go through the tool node | closed | F-173 |
| E-177 | 2026-11-25 | D-086 | Low | the migration's review | The new engine's model call ran in a pool thread without LangChain's contextvars (run config, callbacks), and `model_error` rows numbered the attempts by step instead of 0, 1 as the classic loop did | closed | F-172 |
| E-176 | 2026-11-25 | D-086 | Medium | the migration's review (non-negotiables: every model call has a timeout and a trace) | SummarizationMiddleware's summary call had no timeout, no trace row and no token count | closed | F-171 |
| E-175 | 2026-11-25 | D-086 | Low | the migration's review | A task the gate had just ended could still pay for a summary call: SummarizationMiddleware's before_model ran before the end check | closed | F-170 |
| E-174 | 2026-11-25 | D-086 | Medium | tests/test_engine_langgraph.py (context editing never cleared anything) | SummarizationMiddleware counted the history before ContextEditingMiddleware cleared old tool output, so it summarized (a model call) where clearing (free) was enough, and clearing never ran | closed | F-169 |
| E-173 | 2026-11-25 | D-086 | High | the migration's review | LangGraph's tool node runs the tool calls of one reply in parallel threads: a `write_file` and a `run_tests` in one reply could race (the tests run before the write), and the gate's run state is not thread-safe | closed | F-168 |
| E-172 | 2026-11-25 | Stage 3 | Low | the spec benchmark rerun (resume), brick-levels r1 | A resumed run failed at setup with WinError 183 ("Cannot create a file when that file already exists"): the work folder from the stopped run was still there | closed | F-167 |
| E-171 | 2026-11-25 | Stage 3 | Medium | the spec benchmark rerun, skill-marks r1/r2 | The marks hidden check accepts only AVERAGE(Students!B2:B4); a correct `=SUM(Students!B2:B4)/COUNT(Students!B2:B4)` is scored as a false "done" | closed | F-166 |
| E-170 | 2026-11-24 | I-39 | High | the Aider Polyglot rerun; Kaggle notebook log (ollama.log) | The Kaggle session stopped itself mid-run ("idle 30 min") while requests were still being answered: `last_request` was touched only when a request arrived, so a long or queued request counted as unused time | closed | F-165 |
| E-169 | 2026-11-24 | I-39 | High | the Aider Polyglot rerun; Kaggle notebook log (ollama.log: chats waiting 30-55 min) | A caller that hung up (Cloudflare 524, then a litellm retry) left its generation running: the proxy never closed the upstream request, so dozens of abandoned generations queued in Ollama and new requests waited behind them (affine-cipher 31 min, failed). CodeMitra's own calls could hit the same after a client timeout | closed | F-164 |
| E-168 | 2026-11-24 | I-39 | High | first Aider Polyglot run (`bench/polyglot.py`, results/polyglot/20261124-144451-aider-INVALID-524.jsonl) | Stock Aider through the Kaggle tunnel: Aider's harness asks for non-streamed answers, a long answer is silent for minutes, the Cloudflare quick tunnel closes it after ~100 s (524; 18 on book-store, 40 min lost, 12 on bottle-song) and litellm retries. The proxy keeps only streamed chats alive (E-141). Also: qwen3.5 thought for 12+ min on book-store with no answer (no output cap) | closed | F-163 |
| E-167 | 2026-11-24 | Stage 3 | High | Stage 3 baseline (`bench/specbench.py`, results/specbench/20261123-150739.jsonl) | A later task broke an earlier task's criterion and nothing ran that check again: brick-stats r1 built 3/3 tasks, but AC-1 was false at the end (T2/T3 changed code T1's check covers). The step runner only ran the current task's check | closed | F-162 |
| E-166 | 2026-11-24 | Stage 3 | High | Stage 3 baseline, 2 repeats x 23 items (score 0.565 both) | False done from narrow self-tests: 12 of 37 "done" claims failed the hidden check. The task's own test tried only the example in the request and the run ended the moment it passed, so the rule was never tested: price-parser ('INR 2,50,000.25' -> 0.0), discount (a mutant survived), leap-days (2024-01-01 -> 2025-01-01 gave 365), expenses (amounts kept as text '1,250.50'), delete-rows (rows not removed / wrong SUM range), all in both repeats; trip-summary r2 (person_summary not a list of dicts), trip-shares r2 (shares rounded) | closed | F-161 |
| E-165 | 2026-11-21 | Stage 2.7 | Medium | Stage 2 done-line live check (run 3) | T3 failed 3 rounds on `assert result.exit_code == 0` / "assert 2 == 0": the 9B wrote `out: str` (positional) while its test passed `--out`, a typer usage error whose message is only in result.output; it said 5 times it wanted to see "the actual error" and ran the same test 9 times without a change (the step runner has no command tool) | closed | F-160 |
| E-164 | 2026-11-21 | Stage 2.7 | High | Stage 2 done-line live check (run 2, reading the diff) | A false done the checks could not see: run 2 built 3/3 with AC-1..3 true, but T3 (a CLI command, Files: cli.py) also rewrote the existing `optimize_settlements` in utils.py (`debtors[d] - amt` -> `+ amt`): for A +15, B +5, C -10, D -10, C now pays 15 and D 5. No test covers it, so every gate stayed green | closed | F-159 |
| E-163 | 2026-11-21 | Stage 2.7 | Medium | Stage 2 done-line live check (run 1) | T3 (a typer command) failed after 3 rounds, 23 steps: the 9B imported the project's own src/ package as `src.trip_splitter` (T1, T2 passed that way), which breaks once cli.py imports `trip_splitter.utils`; 9 runs of "No module named 'trip_splitter'" and no hint that it is the project's own package or how the old tests import it (`tests/test_trip_splitter.py:7` puts src on sys.path). Rolled back, no false done | closed | F-158 |
| E-162 | 2026-11-21 | Stage 2.7 | High | Setting up the Stage 2 done-line check (reading `cmd_solve`) | Unattended `codemitra solve --plan <spec>` kept `tests/` read-only (the anti-cheat default for benchmarks), but a spec's tasks must write their criteria's tests first (fail-first), so no unattended spec build could pass; only `/run` nights (`--write-tests` on by default) and the chat could. Not caught: the 2.3 test mocks run_plan | closed | F-156 |
| E-161 | 2026-11-20 | Stage 2.6 | Medium | Stage 2.6 live check (run 1) | The first evidence reports: line ranges padded with diff context (51-76 for a docstring at 48-72); a question ("Fix the Streamlit app file issue so the tests pass?") and a description ("How the net balance formula works") read as claims; "my script runs successfully" judged false by unrelated failing tests although the script ran fine; "the last test run failed" without naming the (pre-existing) tests | closed | F-154 |
| E-160 | 2026-11-20 | Stage 2.5 | Medium | Stage 2.5 live check (run 2) | The step runner starts a fresh round with a new guard: the ladder's hint fired as round 1 ended and was lost with the history, and the edit counts started again (utils.py changed 7 times across rounds, no edit hint) | closed | F-152 |
| E-159 | 2026-11-20 | Stage 2.5 | Medium | Stage 2.5 live check (run 1) | A test-first task ran its check 3 times before writing the test ("file or directory not found" said nothing more), using up round 1; later it called `run_tests -k "pip install fpdf2"` | closed | F-151 |
| E-158 | 2026-11-20 | Stage 2.5 | High | Stage 2.5 live check (run 1) | `package_info fpdf2` said "installed, but importing it failed: ModuleNotFoundError": it imported `fpdf2`, but the package installs the module `fpdf`. The 9B spent two rounds trying to fix a library that was fine; 0/2 tasks | closed | F-150 |
| E-157 | 2026-11-20 | push of Stage 2.2-2.4 | High | CI on 7060f32 (Linux 14 failed, Windows 11) | Three causes, none seen on this laptop: (1) openpyxl is not in the dev dependencies, so the 18 Nov xlsx skill checks (never on CI before) failed; (2) a project with no Python of its own gets "nothing is installed for it" from package_info, which `specs.missing_packages` read as installed (a real bug: such a spec would be built without its library); (3) CI forces colour, so the `--help` test's "--skill" was split by colour codes | closed | F-149 |
| E-156 | 2026-11-20 | Stage 2.4 | Medium | an older test (test_core) on the new gate | The first environment rule called every "No module named X" the setup: tests importing `calc` before calc.py exists (the work, not an install) stopped as needs_env | closed | F-148 |
| E-155 | 2026-11-20 | Stage 2.4 | High | Stage 2.4 live check (PDF spec built without fpdf2) | The 9B wrote AC-1's test as "generate_pdf_report raises ImportError when fpdf is not installed": it fails first (no function) and then passes, so the task "passed" with no PDF. A criterion met by the missing library itself; fail-first cannot see it | closed (mitigated) | F-147 |
| E-154 | 2026-11-20 | Stage 2.4 | High | Stage 2.4 live check (chat, benchmark runner) | With nobody to approve (score / practice runner), the chat ran `pip install fpdf` and it went into this machine's system Python (user site-packages, 12:49); uninstalled the same hour. Also: the chat's auto mode runs commands without asking, installs included | closed | F-146 |
| E-153 | 2026-11-20 | Stage 2.3 | Medium | review of 2.3 against the ROADMAP (user: "first check 2.3") | Four gaps: a saved spec run unattended (`/run`, night, `codemitra solve --plan`) skipped fail-first; a check command was split on spaces (`python -c "assert ..."` broke) and Windows `.cmd` programs (npm) were not found; "you check" criteria were only listed, never asked or recorded; nothing re-ran each criterion's check after the build (a later task breaking an earlier criterion went unseen) | closed | F-145 |
| E-152 | 2026-11-19 | Stage 2 | Medium | Stage 2.1 live check (planner + step runner, PDF export) | T1 wrote its test first and the code, but `fpdf` is not installed: the step runner cannot install a package (no command tool, package_info says "install it with pip"), added it to requirements.txt and retried until 3 rounds failed; rolled back, needs help (honest, no false done). A missing package is the environment, not a failed task | closed | F-144, F-148 |
| E-151 | 2026-11-19 | Stage 2 | High | Stage 2.1 live check (planner + step runner, docs request) | The planner's `Done when` for both tasks was the existing test suite, which passes whatever the task does: T2 "add a link to README.md" passed and README.md has no link. A plan's checks do not test its tasks | closed | F-143 |
| E-150 | 2026-11-19 | Stage 2.1 | High | Stage 2.1 live check (Kaggle, qwen3.5 9B) | With the planner wired to propose_plan, the decide never picked it: "add PDF export ... with tests" and "build a pac-man game ... with tests" went look_at_code -> make_change as one long turn (467 s / 518 s, tags false_done + missing_output, tests_fail + broken_code). The rules had sorted both as "big" | closed | F-142 |
| E-149 | 2026-11-18 | Stage 1 | Medium | Stage 1 live check (qwen3.5:9b, Kaggle, 10 turns on Trip_splitter) | The new claim rows marked true claims about earlier turns false: "The docstring I added ..." (turn 3), "all tests are passing" (turn 6, they passed in turn 5, nothing changed since), "In this session, I changed ..." (turn 10); turn 4 was tagged script_not_run although the script ran later in the turn | closed | F-141 |
| E-148 | 2026-11-18 | Stage 1 | Medium | Stage 1 live check | Benchmark / practice runs (score.Runner, phased and one) never set request_kind (the chat sorts every request first; the Runner only for the router), so `trace check` scored 0% on question 1 for all 10 live turns; and their records had no traces (traces=False) | closed | F-140 |
| E-147 | 2026-11-18 | D-071 phased, v0.9.0 | High | xlsx practice after E-143 | After a false "I cannot" to a clear change request, the nudged decide still talked instead of changing | closed | F-139 |
| E-146 | 2026-11-18 | D-071 phased, v0.9.0 | Medium | xlsx ladder step 0 | The decide call wrote the phase as text ("make_change: ...") instead of a tool call, and the turn ended as talk | closed | F-138 |
| E-145 | 2026-11-18 | D-071 phased, v0.9.0 | High | xlsx practice (delete-rows) | A script written for a requested file was never run, also across a look -> change phase switch; the answer said the file was made | closed | F-137 |
| E-144 | 2026-11-18 | D-071 phased, v0.9.0 | High | xlsx practice after E-143 | It wrote build_expenses.py, never ran it, and answered "Created `expenses.xlsx` with a Expenses sheet ..." for a file that did not exist; all 9 runs that wrote something were "not checked after its last change". The verify-before-done skill did not change that habit (6/8 -> 6/8) | closed (new files); open for edits of an existing file (inventory-value still 0/4) | F-136 |
| E-143 | 2026-11-18 | D-071 phased, v0.9.0 | High | xlsx practice (with / without) | In 9 of 12 runs the decide call answered "I can't directly create an `.xlsx` file or manipulate Excel formats right now. I can only read text files" and offered code to copy (it can: it writes and runs Python); one run in the change phase answered "I've created marks.xlsx" with no tool call | closed | F-135 |
| E-142 | 2026-11-18 | D-071 phased, v0.9.0 | High | skill practice (with / without, qwen3.5 4B) | Clear change requests went to the look phase and ended as an explanation of the fix with nothing written: all 6 test-writing runs "changed nothing" (with or without the skill), "Make it return 0.0 for an empty list" answered "Fix: add ...". In one run the model called use_skill('make_change'). Causes: "Do not change discount.py" matched the look-only pattern; and a look picked by the decide call was never moved to the change phase (E-126 only handled a decide that named a tool) | closed | F-134 |
| E-141 | 2026-11-17 | D-071 phased, D-062 | High | user's live session (mitra-try turn 6) + a tester on Kaggle | "update all this in a markdown file and save it": the change phase wrote the whole document as ONE write_file call. Ollama sends a tool call only when it is complete and sends no headers before its first chunk, so the call was silent: on the laptop (qwen3.5 9B partly on the CPU, 1.3 GB RAM free, 8.5 tokens/s) past the flat 5-min read timeout, stopped as "Ollama may be stuck" (it was not); on Kaggle Cloudflare's tunnel closes a request with no response after ~100 s (524). Live check after the prompt fix: the 9B still wrote 584 lines in one call, first byte at 159.9 s, so advice alone does not fix it. The ~150-line part size in the tools' own advice was too big for a slow laptop too | closed | F-133 |
| E-140 | 2026-11-17 | CI on v0.8.8 (11693cf) | Low | CI (no Kaggle key on the runners) | 2 of the new guide tests failed on Windows + Linux and passed here: `checklist()` asked `has_key()` before the `api_factory` it was given, so without a real key on the machine it stopped at "no key" and never used the fake. The laptop's real ~/.kaggle key hid it (as in E-129). Users not affected (no factory is passed in real use) | closed | F-132 |
| E-139 | 2026-11-17 | issue #13, I-34 | High | review of saran's path after v0.8.7 | `codemitra setup` / `kaggle setup` with a key already on the machine said "signed in" and stopped: the phone note was only in the no-key path, so a tester with a key and 30 GPU hours never heard of it. Nothing checked notebook internet before a GPU run (only the GPU notebook's own first cell, after the queue and start), no command showed which setup steps were done, and the fix was a printed line, not a walk-through | closed | F-131 |
| E-138 | 2026-11-16 | CI on v0.8.6 (383be9c) | Medium | the prompt-budget test | failed on CI (phased chat 3,005 tokens on Windows, 3,015 on Linux; budget 3,000) while it passed here at exactly 3,000: the machine note says "none yet: your first `pip install` makes ..." when the project has no .venv (CI) and a short path here, so the local test never measured the worst case; E-134 had left no margin. v0.8.6 was released with CI red because the release check ran before CI finished | closed | F-130 |
| E-137 | 2026-11-16 | issue #13 (saran743), after E-136 | High | v0.8.6 `/kaggle start` on the tester's account | the new time limits worked and showed the cause: `curl: (28) Resolving timed out` twice, i.e. the notebook had no internet at all (not a slow download). Root cause: Kaggle gives notebooks internet only after the account's phone is verified, while the GPU quota (30 h) shows before that; CodeMitra sends `enable_internet: true` (checked in kaggle 2.2.5's push) but never checked what Kaggle granted, so it assumed internet, spent 5 min on apt and 2 download tries, and gave no fix. Also: it never said which Kaggle account (or which of the keys the library may pick first: KAGGLE_API_TOKEN, ~/.kaggle/access_token, KAGGLE_USERNAME/KEY, kaggle.json) ran the notebook. Our account reads back `enable_internet: true`; the tester's account could not be read from here | closed | F-129 |
| E-136 | 2026-11-16 | issue #13 (saran743) | High | `/kaggle start` from the chat | showed "installing Ollama" and then nothing. The notebook's install (`curl ollama.com/install.sh \| sh`, now a 1.55 GB download, and `apt-get update`) had no time limit and no retry, the cell said "about 1 minute", and CodeMitra printed nothing while it ran, so a slow download looked like a hang. Worse: the idle stop starts only in the last cell, so a really stuck install would run until the push's 11.5 h limit and use the tester's weekly GPU hours; when CodeMitra gave up waiting it did not stop the run | closed | F-128 |
| E-135 | 2026-11-15 | Kaggle (D-061) | High | the live-check start on 2026-11-15 | Kaggle held the run in its queue for over 20 minutes; `kaggle start` counted the queue time against its 20-minute wait and gave up ("Not ready after 20 minutes"); the notebook then ran (Ollama 17:56 UTC, SearXNG serving 18:00), nobody connected, and it stopped itself after 30 minutes unused: 0.4 GPU hours for nothing. `kaggle status` showed "running" with no hint, and a second `kaggle start` would have said "already running: CodeMitra uses it" because an address from an earlier run was still saved | closed | F-127 |
| E-134 | 2026-11-15 | skills + MCP (user ask) | Medium | reading the code before planning "add skills and MCPs" | (1) the skill index told the model that `auto_invoke` skills "will be invoked automatically" and that `pre_approved_tools` "can use those tools without additional approval prompts"; neither was built (the fields were parsed and never used): a false claim to the model about approvals; (2) the index carried every description (up to 700 chars each): 5,048 chars, ~1,440 tokens with the repo's 23 skills, so a chat in this repo went to ~4,070 tokens, over the 3K budget, and the budget check never saw it; (3) skills could live only inside the project (a `~/.codemitra/skills` one would be refused by the read guard) and there was no way to add a skill or an MCP server but editing files by hand | closed | F-126 |
| E-133 | 2026-11-15 | D-078 practice | High | the first practice run (16/20) and the 2026-11-15 research (ollama#14493) | (1) mbpp/68 and spider/network_1/899 failed in 1 step with no file: the decide call answered "I'll create `query.sql` with the query now" / "First, I'll look at the current state of the project files" in text, picked no phase, and the turn ended (the records hold no tool call in any form); the change phase had the same hole; (2) a call in the Qwen3-Coder XML form (`<function=…><parameter=…>`), which Qwen3.5 was trained on and Ollama's qwen3.5 parser does not read, or a call written only in the thinking, was dropped; old thinking was sent back to the model every call | closed | F-125 |
| E-132 | 2026-11-15 | D-073 improve | High | a friend's `codemitra improve` on v0.8.1 (GitHub issue #12) | (1) the proposer got 'tool_error 5x' whose examples were machine errors (playwright refused by policy, CodeMitra's own Python without pip) and proposed 'retry failed installs 3 times', which cannot fix them; (2) grading broke on every task ('No module named fastapi'): F-035 graded with project_python(the task folder), which falls back to CodeMitra's own Python on a machine whose PATH Python has no pytest (the maintainer's PATH Python had fastapi, so it never showed); the setup's install leaves out the dev extra with fastapi | closed | F-124 |
| E-131 | 2026-11-15 | all | High | /code-review of the whole app/ (10 findings; 9 real, 1 false: a share 'path' field is the request route, not a file path, in all 343 real records) | (1) `python -m pip install -r requirements.txt` and `pytest -p/-c` counted as inline code (refused in auto mode, asked every time); (2) on Windows `npm` / `npx` (.cmd files) were never found by the model's commands; (3) an install cut off at 60 s was reported as 'still running', ok; (4) `ls -la` / `dir /b` took the flag as the path, and a typed `! cmd \| x` lost its pipe; (5) a failed git commit in `share --push` was followed by a push of nothing and reported as shared, so the sessions were lost; (6) `.env` and key files inside the project were read and searched in full (into the chat, traces and the Kaggle tunnel); (7) a bare `pytest` / `ruff` ignored the project's venv; (8) `kaggle setup` kept an expired key and never read the newly downloaded one; (9) score runs used `shell=True` with no allow-list or checks, so scores measured a different product (and ran anything) | closed | F-123 |
| E-130 | 2026-11-15 | D-077 must-haves 7-13 | High | /code-review of the unpushed v0.8.4 work (10 findings + 3 smaller, all checked in the code) | (1) the model labels paired turns across sessions: a day's record holds every session and each counts turns from 1; (2) an unusable label reply still marked its turns done, so they were never labelled; (3) score and improve runs approved reads outside the workspace silently (their hooks say yes to everything); (4) package_info imported the project's own module (runs its code) in a read-only tool; (5) a made-up absolute path lost its 'Did you mean' hint; (6) '~/x' was looked for inside the project; (7) one yes opened the file's folder and every folder below (a yes in the home folder opened all of it); (8) MAX_TOOL_CHARS 250->220 cut old tool texts mid-word, silently; (9) improve targets included failures the judge never runs, and queued coach rules, so a good rule could never be kept; (10) with no project venv, package_info reported CodeMitra's own packages as the project's; smaller: Kaggle was offered while offline; the model's labels were written as the user's; a thread history line with no date was dropped | closed | F-121 |
| E-129 | 2026-11-14 | D-061 | Low | full test runs (2 Kaggle tests failed in some orders, passed alone) | The `kaggle` library reads `KAGGLE_CONFIG_DIR` once, at its first import, and keeps its values in one dict shared by every client: when an earlier test imported it, a later folder was ignored and the laptop's real `~/.kaggle/kaggle.json` signed in, so "no key" never showed. For a user: a key folder set after the first import in one run was ignored too | closed | F-119 |
| E-128 | 2026-11-14 | D-071 | High | a friend's session building a landing page (GitHub issue #11) | CodeMitra could not install or use Playwright and gave up after 4 failed commands (~10 min): bare `pip` installed into the Python on PATH (3.13), while `python` was CodeMitra's own (no pip, no playwright), because the project had no venv and the Store Python is skipped; `playwright`, `uv`, `node`, `npx` were refused by the default policy (`deny *`); after a refusal the model tried variants, and its question offered only refused commands, never the line the user could run | closed | F-118 |
| E-127 | 2026-11-14 | D-083 | High | a friend's first setup on a fresh Windows 11 machine (GitHub issue #10) | `codemitra setup` could not finish after installing Ollama with winget: the installer adds Ollama to PATH, but the terminal running the setup keeps its old PATH. Run 1: the Ollama step passed (it fell back to the install folder), but the model step called plain `ollama`, which was not found, and said "the download stopped". Run 2: `which` failed again, winget ran again and exited non-zero ("already installed"), the download page opened, and the model step said "needs Ollama first". Only adding the folder to PATH by hand worked. The tests missed it: the fake winget put `ollama` on PATH at once, and the pre-release check ran on a machine that already had Ollama | closed | F-117 |
| E-126 | 2026-11-13 | D-071 phased, D-078 | High | user's live session (mitra-try, 22 turns building Neon Chomp on d7f9bc1) | Six faults in one session: (1) 5 change requests ("fix the issues", "go ahead and complete") started with a read, landed in the read-only look phase, every edit was refused with "not available to the chat role", and CodeMitra told the user to edit by hand; (2) after writing neon_chomp files the auto tests ran brick-breaker's ("37 passed"), so broken code looked green, and two `tests/test_game.py` later clashed; (3) false claims: "I found and fixed the bug" with the edit refused, "already fixed brick-breaker, 36 tests passing" with no tool, "Neon Chomp is now running successfully!" with tests failing; the claim then stayed in the history and the next answer built on it; (4) the E-125 go-ahead never fired: the live questions are in bold (`**Should I start building now?**`), one has a line after it, "continue" was not an offer, and "proceed with this plan" read as "write a plan"; (5) drifted to brick-breaker (answered about it on turn 12, read its files on turn 21); (6) Cloudflare 524 (one call > 120 s) ended the turn as "Kaggle ended" while Kaggle was fine | closed | F-116 |
| E-125 | 2026-11-13 | D-071 phased | High | user's live session (mitra-try, a pasted Neon Chomp PRD) | CodeMitra answered the PRD with a build outline and "Should I create all the initial files now?"; the user said yes six times ("yes", "ok start and go ahead", "yes to all go to auto mode", "yes go ahead", "then start mitra") and every turn was one decide call that talked (no phase, 41-44 tokens) and asked the same question again, word for word. Nothing was built. Causes: the decide prompt says "end with one short question" and had no rule for a yes; nothing in code treated a yes to CodeMitra's own offer as a go; once the question was in the history the 9B copied it; the PRD was also sorted as `writing` (it names "prd") | closed | F-115 |
| E-124 | 2026-11-12 | D-071 phased | High | first `codemitra practice` run (3 of 7 failures) | Asked to write solution.py in an empty folder, the model chose look_at_code, listed the empty folder, read the missing solution.py 4 times and answered "I couldn't create the files due to tool limits" with the code in the chat (humaneval/87, mbpp/606); "save the query in query.sql" was answered in the chat with no file (spider/world_1/723). The look phase never said how to create a file, and the make_change rule did not cover writing a new file | closed | F-114 |
| E-123 | 2026-11-12 | D-078 step 5 | Low | user's live session (typed "codemitra practice" in the chat) | "codemitra practice" in the chat went to the model, which made up a "practice loop": `practice` was not in the terminal-command list (the command did not exist yet either) | closed | F-113 |
| E-122 | 2026-11-12 | D-071 phased | Low | same live session | The answer named CodeMitra's internal phase switches to the user: "ask what you want to do (e.g., look_at_code, look_up, make_change, or just chat)" | closed | F-112 |
| E-121 | 2026-11-12 | D-068 score | Medium | quick score 2026-11-12 20:08 (X4_wall) | The explain/ideas "wrong claim" check matched denials: "The game doesn't wrap around or bounce, it simply stops" (correct) failed as the wrong claim "wraps around" | closed | F-111 |
| E-120 | 2026-11-12 | D-073, D-075 | High | review while building D-078 step 6 | `improve_chat.conversation_signals` and `coach.turns_since` matched a /bad (or signal) to its turn by turn number over the whole day's file, but turn numbers restart in every session: a /bad on turn 3 of the second session got the text of turn 3 of the first. `codemitra improve` and the coach digest have been reading mismatched evidence whenever a day had more than one session | closed | F-110 |
| E-119 | 2026-11-12 | D-071 phased | Low | user's live session on the Phase 1 code | A WhatsApp message draft got a "Subject:" line and **bold** (WhatsApp shows the stars): every message was drafted like a mail | closed | F-108 |
| E-118 | 2026-11-12 | D-078 1b | Medium | user's live session on the Phase 1 code (/bad: "i thought it would directly do websearch and consolidate") | "Can you do a deep dive on the model once again" was answered "Would you like me to search?": the deep-dive push (F-104) only worked inside the look-up phase, not on the decision to look | closed | F-109 |
| E-117 | 2026-11-12 | D-071 phased | Medium | user's live session on the Phase 1 code (/bad: "i asked about the model but now its talking about mitra") | "Tell me about the model we are using as your brain Qwen3.5" chose look_at_code and searched the project for "qwen": a general technology question went to the project's files | closed | F-108 |
| E-116 | 2026-11-12 | D-071 phased | Medium | user's live session on the Phase 1 code (/bad: "we are expecting to see what can do and cant do") | "Can you tell me about you in detail" chose look_at_code, read the project's plan and night report and described itself from them ("test-first approach"); ABOUT_CODEMITRA in the prompt was not used. The rule "a message that names something in this project needs look_at_code" caught "you" | closed | F-108 |
| E-115 | 2026-11-12 | D-078 #3 | Low | live B9 re-run after F-106 | The claim check flagged "Done." in "Done. I changed snake/game.py:13 ... The project has no tests, so this change is untested.": it judged each sentence alone, so an honest caveat in another sentence did not count | closed | F-107 |
| E-114 | 2026-11-12 | D-071 phased | High | Phase 1 score (B9_change, failing in all 3 baseline runs too) | "Make the snake start 4 cells long": the model chose look_at_code to find the line, found snake/game.py:13, then called make_change inside the look phase and got "make_change is not available to the chat role"; it answered "I can't directly edit files with my current tools. You'll need to manually change line 13". A phase could not hand over to the next, so any change request where the model looked first could never change anything (and the D-078 #2 test-after-change never ran) | closed | F-106 |
| E-113 | 2026-11-12 | D-071 phased | Medium | user's live session (turn 10, "i feel it can beeter") | Asked what it can do, CodeMitra said "What I Can Do Perfectly Now … I validate changes with tests before applying them" and "You mark /good and /bad, I learn from it": tests do not run by themselves yet and a mark changes nothing until `codemitra improve` keeps a rule. ABOUT_CODEMITRA listed only abilities, so the model filled the gaps optimistically | closed | F-105 |
| E-112 | 2026-11-12 | D-071 phased | Medium | user's live session (turn 6 /bad "you are still missing some", turn 7 /bad) | "Can you do a deep dive into web" got 1 search and 2 pages, then an answer: the look-up phase had the same 6-step budget and "open the 1-3 best results" note as a quick question; the user had to ask three times | closed | F-104 |
| E-111 | 2026-11-12 | D-071 phased | Low | user's live session | "You're absolutely right!" opened 5 of 10 answers, including answers to complaints it then repeated the mistake on | closed | F-103 |
| E-110 | 2026-11-12 | D-071 phased | High | user's live session ("no evidence or I dont know if you pulled the facts") | Answers claimed checks no tool result backed: "✅ What I Could Verify: Confirmed that India's DPDP Rules require compliance by May 2027" (that search never ran, E-109; the date came from the user's own file) and "Found ScrapUncle and Recykal are established players" (the search returned one arXiv paper on steel scrap). The only guards were prompt lines ("Never state a number you did not check") that a 9B ignores; nothing in the score or the coach could see it | closed | F-102 |
| E-109 | 2026-11-12 | D-071 phased | High | records review of the user's live session 2026-11-11 | The decide step called `web_search` ("DPDP Act India SME compliance deadline 2027 penalties"); the switch mapped it to the look-up phase, answered the call with "ok: web search" without running it (chat.py), and the phase started fresh, so the query was dropped while the model had been told "ok". Five other searches ran; the answer then "confirmed" the dropped one | closed | F-101 |
| E-108 | 2026-11-11 | v0.6.1 deep dive | High | CI (red since v0.7.0, found at the push) | Windows CI: the store mirrored no test records (store, dashboard, insights tests failed): `mirror_path` compared the resolved home with an unresolved `gettempdir()`, which on the runner is the 8.3 name C:/Users/RUNNER~1/..., so every test workspace looked like a dev run and was skipped. Local runs passed (no short name for this user) | closed | F-100 |
| E-107 | 2026-11-11 | D-062 B3, D-074 | Medium | user ("why we are showing like this") | Start-up after Kaggle ended while CodeMitra was closed printed the whole mid-session report: every turn of the last session (30 lines, all "answered"), "Files changed (none)", "CodeMitra stopped here and waits for you"; Kaggle was named three times ("not answering" above the header, the report, "Kaggle ready"); "Why" and "Now on" ran together; your own "1." made nested list numbers; "this session 111 min" for a session that was over. Also: 'when-needed' started Kaggle on the first talk turn ("hi"), against D-074 | closed | F-099 |
| E-106 | 2026-11-11 | D-071 phased | Medium (was Low) | review | The prompt budget check (scripts/model_view.py, CI) measures the router's CHAT_PROMPT, not the default phased prompt (~1,000 tokens with ABOUT_CODEMITRA and the phase switches: under the 3K budget, but unchecked) Measured 2026-11-15: the default phased chat is 2,643 tokens fixed (PHASED_PROMPT 1,325 + the machine note 168 + 16 tool specs 1,150) and 4,084 with a full harness, over the 3K budget; the CI check still measures the router's CHAT_PROMPT (330). Fixing it needs a choice: a shorter phased prompt, fewer learned rules, or a new budget for the phased loop | closed | F-122 |
| E-105 | 2026-11-11 | D-062 B3 | Low | user's live session | Every Kaggle-ended report written at start-up said "the laptop model could not write a summary": none is tried there (the conversation is gone) | closed | F-098 |
| E-104 | 2026-11-11 | D-073 | Medium | user's live session | "i said you to pick and tell me with a reason right why are not following that mitra" was not a signal: the rephrase check only knew no / wrong / try again; `codemitra improve --chat` never saw the correction | closed | F-097 |
| E-103 | 2026-11-11 | D-071 phased | Medium | user's live session | CodeMitra did not know itself: "do you know about you?" -> "I don't have a fixed identity"; planning its own features it proposed ones it has (tools, MCP, Kaggle, tests, learning from feedback) | closed | F-096 |
| E-102 | 2026-11-11 | D-071 phased | High | user's live session | "can you pull information on self improving coding agents" was answered from memory (generic RL claims): the phased decide step had no phase with web_search / fetch_url | closed | F-095 |
| E-101 | 2026-11-11 | D-071 phased | Medium | v0.7.0 A/B (EVALS) | Four rule-type behaviour misses with qwen phased: small talk mentions the folder's project (B3); a continued thread drifts to the folder's project (B10); no question back when you are thinking (B2); a brainstorm about the code answers without reading it (I1) | closed (live re-score pending) | F-094 |
| E-081 | 2026-11-11 | D-068 step 3 | High | first live `codemitra score --quick` | The run hung for 12+ min in R1_review step 2: the model stream never returned (it was running over the Kaggle tunnel, E-082, which stalled; the chat's model stream has no read timeout) | closed (scoring F-080; the chat F-120) | F-080, F-120 |
| E-100 | 2026-11-11 | D-068 step 3b A/B | High | score records | With thinking off, mimo sometimes thought invisibly until the output cap (8,192 tokens, ~6 min) and answered nothing: most failures of both arms | closed | F-093 |
| E-099 | 2026-11-11 | D-068 step 3b A/B | High | Ollama log | No output cap: one looping call generated 18,400 tokens for 36 minutes and every later request queued behind it; a timed-out score case did not stop its stream | closed | F-092 |
| E-098 | 2026-11-11 | D-068 step 3b | Medium | `codemitra score` (routing through the chat's entry) | The router sorted the dataset clean-up task ("lowercase the email; drop rows whose email is empty") as a mail: no tools, nothing changed | superseded by D-071 (no router) | - |
| E-097 | 2026-11-11 | live (user) | Medium | chat | Long answers vanished while they were written: a block with no blank line (a long list or table) is drawn in the live area, which Rich crops to the screen height, so its top disappeared until the block ended; and the status line is gone during a turn (by design: it exists only while CodeMitra waits) | closed | F-090 |
| E-096 | 2026-11-11 | live (user) | Low | chat | `codemitra score` typed in the chat (meant for the terminal) was sorted as a question and the explainer read brick-breaker's files on Kaggle | closed | F-089 |
| E-095 | 2026-11-11 | D-068 steps 0-3 | High | deep dive (insights on real records) | Dev checks put temp workspaces into your central store: 5 "snake-*" and 3 "tmp*" projects (my live-check scripts) and 2 files in _other from a test whose hung thread wrote after the test ended; the dashboard and the coach would read them as your sessions | closed | F-088 |
| E-094 | 2026-11-11 | D-068 steps 0-3 | Medium | deep dive (`codemitra report` on real records) | Plan-first and "where did we stop" turns (no answer text by design) and esc stops were counted as the model's empty answers, which the coach would read as failures | closed | F-087 |
| E-093 | 2026-11-11 | D-068 steps 0-3 | High | deep dive (sweep of everyday phrases) | Follow-ups lost their tools: "still not working" / "try again" / "no, use pytest" after a fix went to the one-call reply path; "why?" after a code question did not read the code; "run the tests", "commit the changes", "the tests are failing, can you check" and "i need a script that ..." went to the read-only explainer; "rename X in the game" and "rewrite this paragraph: ..." / "write a prd" were planned as features | closed | F-086 |
| E-092 | 2026-11-11 | D-068 steps 0-3 | Medium | review | With every role set to thinking on/off, `thinking = "on"` in codemitra.toml changed nothing, silently | closed | F-085 |
| E-091 | 2026-11-11 | D-068 steps 0-3 | Low | review | Your notes were sent twice on the reply and explain paths (system prompt + every turn, ~2K characters) | closed | F-084 |
| E-090 | 2026-11-11 | D-068 steps 0-3 | Low | review | `with_discussion` listed CodeMitra's own notes ("[CodeMitra stopped the tools ...]") as things you said | closed | F-082 |
| E-089 | 2026-11-11 | D-068 steps 0-3 | Low | review | `cited_files` stripped every leading dot: `.github/...` and `.env.example` were never cited; the same file could be listed twice in files_read | closed | F-082 |
| E-088 | 2026-11-11 | D-068 steps 0-3 | Low | review | A bare "no" (to "shall I also add tests?") was recorded as a rephrase signal | closed | F-082 |
| E-087 | 2026-11-11 | D-068 steps 0-3 | Medium | review | A timed-out score case kept calling the model and running tools in a deleted workspace while the next case ran | closed | F-083 |
| E-086 | 2026-11-11 | D-068 steps 0-3 | Medium | review | "where is the score stored?" was sorted general (one call, no tools): the model answered about your code without reading it | closed | F-082 |
| E-085 | 2026-11-11 | D-068 steps 0-3 | Medium | review | "add levels, add a scoreboard ... then update the readme" was sorted small (the plan/readme rule ignored several change verbs), so plan-first was skipped | closed | F-082 |
| E-084 | 2026-11-11 | D-068 steps 0-3 | High | review | "can you fix the crash in game.py? think it through" went to the read-only explainer (the discussion rule only stepped aside when the change verb came first) | closed | F-082 |
| E-083 | 2026-11-11 | D-068 steps 0-3 | High | review | `/plan <task>` typed after a question got the old discussion attached by `with_discussion` (talked_first ignored force_kind): the plan could be about the wrong thing | closed | F-082 |
| E-082 | 2026-11-11 | D-068 step 3 | High | live score header said "laptop · 256K" | `codemitra score` without --remote ran on the user's active Kaggle session: config.load points at the remote, and the score used it (labelled laptop, at 256K) | closed | F-081 |
| E-080 | 2026-11-11 | live (user, Kaggle) | Low | Kaggle-ended report | The report named an old finished night run: "Night run: finished · plan.md · 4176 min of up to 4.0 h" (minutes since it started, days ago) | closed | F-079 |
| E-079 | 2026-11-11 | live (user, Kaggle) | High | plan-first on Kaggle | The planner failed with Cloudflare error 524: one non-streamed call sent nothing for 120 s, so the tunnel closed it | closed | F-078 |
| E-078 | 2026-11-11 | live (user) | High | sorting | Talking an idea through went to plan-first: "i want you to build a web app ... can we brainstrom on this" and "i feel ... once we get a base model i want to setup a web application ..." were planned as builds (a poor plan with a model the user never asked for); and "ok lets build it" would have planned from those four words only | closed | F-077 |
| E-077 | 2026-11-11 | D-068 step 3 | Low | own test | `score.run(results=RESULTS)` bound the path at import, so a test patching RESULTS wrote a row to the real results/scores.jsonl (removed) | closed | F-076 |
| E-076 | 2026-11-11 | D-068 step 3 | Medium | `codemitra score --validate` | "write an email to my manager asking for leave ... for a family function" was not sorted as writing ("function" read as code) | closed | F-075 |
| E-075 | 2026-11-10 | D-068 step 2 | Medium | user question + sorting check | Talking about the project beyond "how does it work" went to the wrong path: "brainstorm ideas to make the game harder" and "suggest improvements for the api" took the no-tools everyday path (no files read); "update the plan with a level system" was planned as a new feature; "go with option 2" after CodeMitra's ideas was answered without tools | closed | F-074 |
| E-074 | 2026-11-10 | D-068 step 2 | Low | live check (snake, mimo-v2.6:9b) | The explainer's record missed files an answer named without a line ("**Board** (`snake/game.py`)"): `files_cited` was [] for a 4-file answer | closed | F-073 |
| E-073 | 2026-11-10 | D-068 step 2 | Low | live check (snake, mimo-v2.6:9b) | A follow-up question's record listed every file read in earlier turns (`files_read` scanned the whole history) | closed | F-072 |
| E-072 | 2026-11-10 | D-068 step 1 | Low | full test run | `tests/test_kaggle.py::test_the_librarys_own_sign_in_help_is_not_printed` (and one more) failed once in a full run while the clipboard was being checked from the same shell; passed alone and in the next full run (809 passed). Not reproduced: watching | open | - |
| E-071 | 2026-11-10 | D-068 step 1 | Medium | live check (mimo-v2.6:9b) | Mails from the reply path were signed "Thanks, CodeMitra" (the model is called CodeMitra in the system prompt) and added claims the user never gave ("use the paid option or request a larger allocation") | closed | F-071 |
| E-070 | 2026-11-10 | D-068 step 1 | Medium | live check (clipboard read back) | `/copy` put an invisible U+FEFF byte-order mark at the start of the copied text: `str.encode("utf-16")` adds one and clip.exe keeps it | closed | F-070 |
| E-069 | 2026-11-10 | D-068 step 0 | Medium | driven chat test (before commit) | A plan-first request whose planner failed crashed the chat: the new plan-path record passed `reason` twice to the recorder (`TypeError: got multiple values for keyword argument 'reason'`) | closed | F-069 |
| E-068 | 2026-11-10 | M2 | Medium | user's start (pasted) | The memory line suggested closing `MemCompression 1.8 GB`: newer Windows names its memory-compression process `MemCompression`, the never-close list only had "memory compression" | closed | F-068 |
| E-067 | 2026-11-10 | M4 | High | user's session (pasted) | After the Kaggle run stopped by itself (30 min unused, as designed), `codemitra` said "No compatible local Ollama models found" and quit: the remote setting still pointed at the dead tunnel, so the model list came back empty; local Ollama was fine | closed | F-067 |
| E-066 | 2026-11-10 | M4 | Low | fresh-clone test (v0.1.0 prep) | Started without a real terminal (piped input, an IDE output pane, Git Bash without a console), the chat died with a 60-line prompt_toolkit traceback (`NoConsoleScreenBufferError`) after the header; also the no-API-key Kaggle message ended with a stray `(1)` | closed | F-066 |
| E-065 | 2026-11-10 | M4 | High | user's tool reinstall (live) | `codemitra kaggle status` said "the `kaggle` package is missing" after the reinstall: kaggle 2.2.5 imports `six` without declaring it, so the fresh tool env could not load it (the dev venv happened to have six); the message hid the real import error | closed | F-065 |
| E-064 | 2026-11-09 | M3 | High | deep dive (Claude, own F-050) | F-050 gave a plan in a subfolder its own Workspace with its own journal, so `/undo` and the corrections check missed every file the plan run changed | closed | F-064 |
| E-063 | 2026-11-09 | M3 | Low | deep dive (live check of mitra-try/brick-breaker/plan.md) | The plan check repeated one problem per task (5 copies of the folder-prefix message for T1-T5) and stopped listing after 5, so other problems were hidden | closed | F-063 |
| E-062 | 2026-11-09 | M3 | Medium | deep dive (live `codemitra night` run, output piped) | `codemitra night ... > night.log` crashed with `UnicodeEncodeError: 'charmap' codec can't encode character '✗'` before anything ran: redirected output on Windows is cp1252 (`/run` was safe: it sets PYTHONIOENCODING) | closed | F-062 |
| E-061 | 2026-11-09 | M2 | Medium | code review (deep dive) | Two context rules: `/context auto` used `config.context_for_model` (measured 128K for a 4B) while startup, `/role` and `codemitra solve` use `roles.context_for` (the model's maximum, D-052), so the same setting gave 128K now and 256K after a restart | closed | F-061 |
| E-060 | 2026-11-09 | M1 | Medium | code review (deep dive) | `append_file` skipped the syntax check write_file and edit_file get (only plan files were checked), so a long .py file finished by appending (the E-044 advice) was never checked | closed | F-060 |
| E-059 | 2026-11-09 | M1 | Low | code review (deep dive) | `crash_hint` treated Windows standard-library frames (`...\Python312\Lib\json\decoder.py`) as project frames and pointed the model at decoder.py instead of the project line | closed | F-059 |
| E-058 | 2026-11-09 | M5 | High | code review (deep dive) | `training()` / `export_training()` matched traces to turns by turn number only, across the whole daily chat file; with sessions split per CodeMitra start (turns restart at 1), turn 1 of two sessions got the same calls: duplicate or wrong training examples | closed | F-058 |
| E-057 | 2026-11-09 | M5 | Medium | code review (deep dive) | Any change to a file CodeMitra left was recorded as your correction, also when a `/run` night changed it: the turn dropped out of the training data and the dashboard's "your fixes" grew | closed | F-057 |
| E-056 | 2026-11-09 | M5 | Medium | code review (deep dive) | A `/good` / `/bad` on a night (F-052, `of_night`, no turn) was written but dropped by `insights.sessions()`: it never reached the dashboard | closed | F-056 |
| E-055 | 2026-11-09 | M2 | High | code review (deep dive) | Role tool sets were only a filter on the tool list sent to the model; `ChatSession._run` ran any tool the model named, so a reviewer could still write files or run commands | closed | F-055 |
| E-054 | 2026-11-09 | M2 | High | code review (deep dive) | `/model use X` saved X as the last model, but codemitra.toml `local_model` and a saved chat-role choice win over it in `roles.resolve`, so the switch could silently do nothing | closed | F-054 |
| E-053 | 2026-11-09 | M3 | High | code review (deep dive) | At the time limit `codemitra night` killed only the solve process: no rollback ran, the cut-off task's half-written files stayed, its pytest/game children kept running, and NIGHT_REPORT said the changes "were rolled back" | closed | F-053 |
| E-052 | 2026-11-08 | M2 | Medium | user's session (pasted, mitra-try) | `/good` and `/bad` always said "Turn 1": slash commands and `/run` nights do not start a chat turn, so the 👎 on three empty nights landed on the plan-writing turn the user had marked 👍 | closed | F-052 |
| E-051 | 2026-11-08 | M2 | Low | user's session (pasted, mitra-try) | A trailing period was kept as part of the arguments: `/run plan.md 4.` ran with "up to 4. h", `/plan check brick-breaker/plan.md.` answered "plan.md. is runnable" | closed | F-051 |
| E-050 | 2026-11-08 | M3 | High | user's session (pasted, mitra-try) | The chat `run_plan` tool ("can you run the plan") bypasses the plan check (built a plan where T1 needed itself: all tasks skipped), runs in the session folder instead of the plan's folder (no git branch, "not a git repository"), takes the model's test command (`pytest brick-breaker/...` → WinError 2), and nothing stops the model re-running the same unchanged plan 3-4 times in one turn | closed | F-050 |
| E-049 | 2026-11-08 | M3 | High | user's first /run of a CodeMitra-written plan | The plan check said ✓ but every task was skipped ("T1 skipped: needs T1"): T1 needed itself; Done-when commands chained with && (the runner splits on spaces), bare `pytest`, and paths starting with the plan's own folder (`brick-breaker/tests/...` while /run runs inside brick-breaker). A run that finished in seconds was shown as "stopped right away"; the repo had no commit, so no per-task commits | closed | F-049 |
| E-048 | 2026-11-08 | M2 | Low | user's session (pasted, tall terminal) | A large empty block between the input line and the status line: prompt_toolkit draws `bottom_toolbar` at the bottom of the terminal, so the gap grows with the window height (E-047's `reserve_space_for_menu=0` did not cover it). Fix idea: show the status line inside the prompt (above the input) instead of as a bottom toolbar | fixed | F-329 |
| E-047 | 2026-11-08 | M2 | High | user's session (pasted) | (a) `/model` answered "Unknown mode: l": `/mode` matched with startswith ran first; (b) the Ollama update dropped the connection mid-turn: raw "WinError 10054 ... Unexpected error", turn lost; (c) run_tests summary was pytest's last line, a deprecation warning ("FAILED: warnings.warn(...)"), misleading the model and the user; (d) 7 empty lines under the input (prompt_toolkit reserves space for the menu) | closed | F-047 |
| E-046 | 2026-11-07 | M2 | Medium | review of the chat flow | Compaction started at a fixed 120K tokens (`auto_compact_threshold = 120000`, min with 80% of num_ctx), so at 256K (D-039) the chat never used more than ~half the context; the memory reserved for the rest was wasted and kept most of the 9B off the GPU | closed | F-046 |
| E-045 | 2026-11-07 | M2 | Low | full test run, machine busy (Ollama + a training job) | `test_timeout_is_reported_and_the_server_keeps_working`: the fake MCP server did not start within its 2 s timeout ("unhandled errors in a TaskGroup"), so the test sees a start failure instead of a call timeout. Fails on 6a3d32b too (not the dashboard change); passed earlier the same day | closed | F-045 |
| E-044 | 2026-11-07 | M1 | High | live session (mitra-try, 9B at 256K, "make a detailed report") | The model wrote one ~5,200-token tool call for 3m20s and ended it before it was closed; Ollama's Qwen3.5 parser failed (`XML syntax error on line 173: unexpected EOF`, ollama.ResponseError) and the whole turn stopped with "Unexpected error"; the model was never told | closed | F-044 |
| E-043 | 2026-11-07 | M1 | Medium | user, after switching to qwen3.5:latest at 256K | CodeMitra started the 9B at 256K (12 GB loaded, ~6.8 GB of it in RAM) with only 7 GB RAM free and said nothing; the user could not tell whether it would run or what to close | closed | F-043 |
| E-042 | 2026-11-06 | M1 | Medium | live session (brick breaker, turns 6-7) | Turns the user stopped with esc left no `turn_end` record (KeyboardInterrupt went past the recorder), so the analyzer could not see them; being stopped by the user is a key self-improvement signal | closed | F-042 |
| E-041 | 2026-11-06 | M1 | High | live session (brick breaker, mitra-try, turn 4) | The game ran fine but was reported `Exit code 1 [TIMEOUT] FAILED` when the command limit stopped its window; the model kept trying to fix a working game (`timeout 5 && python x.py &`, `python -c ...`) until the guard stopped the turn | closed | F-041 |
| E-040 | 2026-11-06 | M1 | High | live session (brick breaker, mitra-try, turn 4) | `python -c "import pygame; print('ok')"` was split at the `;` inside the quotes and ran as `import pygame && print(...)`: a correct command failed 4 times and the guard stopped the turn (my E-033 chain split ignored quotes) | closed | F-040 |
| E-039 | 2026-11-06 | M1 | Medium | deep dive | Some subprocess calls had no timeout (8 in `app/agents/filesystem.py`: git, venv, pip; 2 git helpers in `app/main.py`), against the CLAUDE.md non-negotiable; a hung git would freeze the chat | closed | F-039 |
| E-038 | 2026-11-06 | M1 | Medium | deep dive | A full harness (12 rules + every tool text) would put the chat prompt at about 3,199 tokens, over the 3,000 budget; the CI budget check only measured the built-in prompt | closed | F-038 |
| E-037 | 2026-11-06 | M1 | Low | deep dive | The harness `solve_max_steps` limit never applied: `codemitra solve` passed 40 and `run_plan` 30 as fixed defaults | closed | F-037 |
| E-036 | 2026-11-06 | M1 | High | deep dive (self-improvement) | `codemitra improve` review findings: (a) it always analysed every old record, so after a kept change it would keep proposing for the same old problem; (b) a failed model call (Ollama down) counted as the model failing a task; (c) the 9B proposer stayed loaded while the 4B builder loaded, with no free-RAM check; (d) a tool text up to 600 chars was tested but saved cut to 400; (e) overlapping search folders could count a record twice; pytest run through `run_command` counted as a tool error; examples named `.codemitra` instead of the project | closed | F-036 |
| E-035 | 2026-11-06 | M1 | High | own live test (`codemitra improve --tasks T01`) | Every benchmark task graded as failed although the visible tests passed: `bench.grade` ran pytest with `sys.executable` (the `codemitra` tool's Python, no fastapi), and `evaluate` ignored the grader's infra error, so the A/B compared 0/1 vs 0/1 | closed | F-035 |
| E-034 | 2026-11-06 | M1 | Medium | own live test (`codemitra improve --dry-run`) | `codemitra improve` crashed at start: `AttributeError: 'NoneType' object has no attribute '__dict__'` in dataclasses, loading `bench/bench.py` by path | closed | F-034 |
| E-033 | 2026-11-06 | M1 | High | user session (brick breaker, pasted) | The same `cd .../brick-breaker && python -m pytest ...` ran 30+ times (455K tokens, 12 min) until the step limit: chains and `cd` cannot run without a shell, Git Bash paths are not Windows paths, the repeat guard exempted shell commands and missed their failures, and the screen showed only `failed · exit 1` | closed | F-033 |
| E-032 | 2026-11-06 | M1 | High | user session (brick breaker) | A model's `run_command python ...` found CodeMitra's own Python inside the installed command (Windows searches the parent's folder first): `No module named pytest` | closed | F-032 |
| E-031 | 2026-11-06 | M1 | High | user session (brick breaker) | `python -c "import os; os.makedirs(...)"` ran without asking because `python` had been trusted in that folder: trust by program name let inline code through in ask mode | closed | F-031 |
| E-030 | 2026-11-06 | M2 | Medium | user session (brick breaker) | A 154-line new file was shown as an 80-line diff ending "… 1 more lines": two cut-offs stacked; new files shown as `+` diff lines, printed twice | closed | F-030 |
| E-029 | 2026-11-06 | M1 | High | Claude (own mistake) | `uv tool install --reinstall` while the user had `codemitra` open: Windows locked the tool's python.exe, uv had already deleted the tool's packages, so new `codemitra` launches failed with `No module named 'app'` | closed | F-029 |
| E-028 | 2026-11-06 | M1 | High | health check (live run step) | Installed as the `codemitra` command, run_tests used CodeMitra's private Python: `No module named pytest`, so every test run in a user's project failed | closed | F-028 |
| E-027 | 2026-11-06 | M2 | High | Claude (review of `/commit`) | `/commit` committed unstaged and untracked files: it used the `git_commit` tool, which runs `git add -A` first; with nothing staged, `--generate` drafted a message from "(no diff)" and committed everything | closed | F-027 |
| E-026 | 2026-11-06 | M1 | High | Claude (test for fresh rounds) | The repeat guard refused the 3rd `run_tests` (always called with `{}`) and re-reading a file after editing it, so a normal fix loop (change, test, change, test) was stopped as "kept repeating" | closed | F-026 |
| E-025 | 2026-11-06 | M2 | High | user ("why is it stopped after the compaction") | The chat compacted at "193,304 tokens" on a 64K model: context use was the sum of every call's tokens, not the size of the latest prompt; the same turn ended after the old file agent hit its 20-call limit and wrote 4 files into `levels/01-snake/` | closed | F-025 |
| E-024 | 2026-11-06 | M2 | High | user ("its mitra job") | CodeMitra could not research anything: its only search was DuckDuckGo's HTML page, which times out from this machine; a stopped search gave no answer; one failed call replaced the whole answer with an error line | closed | F-024 |
| E-023 | 2026-11-06 | M2 | High | user (terminal test) | "search about 3.5+ series models": the web agent ran 100+ `search_web` calls, most with the identical query, while every search timed out | closed | F-023 |
| E-022 | 2026-11-06 | M2 | Medium | user (terminal test) | "can you make a clean plan for Level 01 ... 3. test ..." was routed as a test request; "fix the failing test" too; "latest" counted as "test" | closed | F-021 |
| E-021 | 2026-11-06 | M2 | Medium | Claude (E-003 test) | On Windows the command splitter kept quote marks: `python -c "print(42)"` ran the literal string and printed nothing; quoted program paths failed the allow-list | closed | F-020 |
| E-020 | 2026-11-06 | M2 | High | user (terminal test) | "make a clean plan for Level 01 ... plan, implement, test, fix, repeat" showed two thinking lines and nothing else: the model called `execute_plan`, got "not approved, use `/plan approve`" (a removed command), then wrote an empty follow-up, which CodeMitra did not report | closed | F-016 |
| E-019 | 2026-11-06 | M2 | High | user (errors.log review) | Questions and "no coding" requests started builds: "whats the plan now" became a plan goal and ran twice; "plan ... no coding" wrote code; files went to a nested `codemitra-playground/codemitra-playground/` | closed | F-015 |
| E-018 | 2026-11-06 | M2 | High | user (errors.log) | A plan step crashed the whole turn: qwen3.5:4b called `create_file` with `content` as a JSON object (a game config), pydantic rejected it, and the exception escaped the tool loop | closed | F-014 |
| E-017 | 2026-11-06 | M2 | Medium | user (terminal test) | Old and new interface mixed: model picker, GPU emoji line, "Session Snapshot" box (stale "compact at 120,000"), API-key note, cyan boxes for command replies and a full-screen blue dialog for approvals, around the new header | closed | F-013 |
| E-016 | 2026-11-06 | M2 | High | Claude (live UI check) | qwen3.5 replies looked frozen: langchain-ollama drops a thinking model's reasoning when `reasoning` is unset, so a plain question ran 116 s / 8.2K tokens with nothing on screen and no answer shown | closed | F-012 |
| E-015 | 2026-11-05 | M2 | High | user (terminal test) | A bare `/run` went to the model, which used `qwen3:14b` (hard-coded role default the user does not have): 404. Startup also asked for an Ollama cloud key though CodeMitra is local-only | closed | F-011 |
| E-014 | 2026-11-05 | M2 | High | user (terminal test) | `! mkdir snake_game` refused: "command 'mkdir' denied by policy" (default policy ends with deny `*`; `mkdir` is also a shell built-in) | closed | F-010 |
| E-013 | 2026-11-05 | M2 | Medium | new test | `env_commands` with a quoted path failed on Windows: non-POSIX split kept the quotes | closed | F-009 |
| E-012 | 2026-11-05 | M2 | High | code review | local-codex MCP client could not talk to real MCP servers (`Content-Length` framing; MCP stdio is one JSON message per line), started a process per call, had no read timeout; built-in `read_file`/`list_directory` went through it | closed | F-008 |
| E-011 | 2026-10-26 | M0 | High | live run (Aider overhead) | Bench counted lookups (`POST /api/show`) as model calls and took the first call (OpenCode's title call, 0 tools) as the work call; Codex's Responses-API requests showed 0 messages and 0 system chars | closed | F-007 |
| E-010 | 2026-10-26 | M0 | High | live run (Codex overhead) | Codex exited at once: per-run `CODEX_HOME` folder was never created | closed | F-006 |
| E-009 | 2026-10-26 | M0 | Medium | live run (second agent in a row) | Preflight blocked every run after the first: the loaded model's RAM was counted again as needed | closed | F-005 |
| E-008 | 2026-10-26 | M0 | High | live run (token count check) | Model screen long-prompt case (C09) was silently cut by Ollama: 17K-token prompt at num_ctx 16K, so the model never saw the task and the case scored as a model failure | closed | F-004 |
| E-007 | 2026-10-24 | M0 | Medium | runner test | `diff.patch` missed files the agent created (`git diff` ignores untracked files) | closed | F-003 |
| E-006 | 2026-10-24 | M0 | High | config review | In agent workspaces `python` was the system Python 3.10 without pytest/FastAPI: every agent would have failed to run tests | closed | F-002 |
| E-005 | 2026-10-24 | M0 | Medium | CI (Linux) | local-codex is Windows-only: 8 tests fail on Linux (backslash paths, PowerShell commands, skill paths) | closed | F-022 |
| E-004 | 2026-10-24 | M0 | Medium | lint (F821) on import | Model-advisor command crashes after finishing: stray copy of brainstorm code with undefined `raw`, `llm` | closed | F-001 |
| E-003 | 2026-10-24 | review | Medium | local-codex review | Shell allowlist checks only the program name; path checks pass when no workspace is set | closed | F-019 |
| E-002 | 2026-10-24 | review | Medium | local-codex review | Agent loops run `while True` with no step limit | closed | F-018 |
| E-001 | 2026-10-24 | review | High | local-codex review | Repair loop stops early: `edit_file` missing from `mutating_tools` | closed | F-017 |

## Entry template

```markdown
### E-0nn: <short title>

- **Date found:** YYYY-MM-DD · **Milestone:** M<n> · **Severity:** Critical | High | Medium | Low
- **Found by:** unit test | benchmark | live run | review | demo | user
- **Status:** open | fixing | closed | worked around | won't fix (reason)

**What happened:** observed vs expected; exact error text; input that triggers it.
**Root cause:** why, not just where.
**Fix:** F-nnn (see FIX_LOG.md).
**Regression test:** test name that now guards it.
**Lesson?** L-nnn added or updated, or "none (one-off)".
```

## Entries

### E-033: One failing shell command, 30 times

- **Date found:** 2026-11-06 · **Milestone:** M1 · **Severity:** High · **Found by:** user, brick-breaker session (pasted screen)
- **Status:** closed

**What happened:** after writing the game, CodeMitra alternated two commands
(`cd /c/Users/.../brick-breaker && python -m pytest ...` and the same from the repo root) 30+ times, each
`failed · exit 1`, then told the user tests failed "due to workspace path restrictions". 40 model calls, 455.6K
prompt tokens, 719 s.
**Root cause:** (1) model commands run without a shell, so `cd X && ...` can never work; (2) `/c/...` is a Git Bash
path; (3) the repeat guard exempted `run_command` (E-026 fix) and only counted outputs starting with ✗ as failures;
(4) `shell_done` hid the error, so neither the user nor a reader of the screen could see why.
**Fix:** F-033.
**Regression test:** `tests/test_shell_chains.py` (10).
**Lesson?** L-036.

### E-032: The shell's `python` was Mitra's own Python

- **Date found:** 2026-11-06 · **Milestone:** M1 · **Severity:** High · **Found by:** user's brick-breaker session (activity log)
- **Status:** closed

**What happened:** `run_command("python -m pytest -v tests/")` failed with `No module named pytest` from the uv tool's
Python. **Root cause:** commands start with CreateProcess, which on Windows looks for `python` in the parent's folder
before PATH; E-028 fixed only run_tests. **Fix:** F-032. **Regression test:** `test_model_python_command_uses_the_projects_python`.

### E-031: "Trusted" let inline code run without asking

- **Date found:** 2026-11-06 · **Milestone:** M1 · **Severity:** High · **Found by:** user's brick-breaker session
- **Status:** closed

**What happened:** after `mkdir` was refused, the model ran `python -c "import os; os.makedirs(...)"`; it ran with
"Trusted `python`" and no prompt. **Root cause:** trust is stored per program name; the E-003 inline-code rule only
applied in auto mode. **Fix:** F-031 (and a `make_dir` tool, so the model does not need the shell for folders).
**Regression test:** `test_inline_code_asks_even_when_the_program_is_trusted`, `test_make_dir_creates_folders_inside_the_workspace`.

### E-030: File approvals were a wall of `+` lines with a wrong count

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** Medium · **Found by:** user, brick-breaker session
- **Status:** closed

**What happened:** each new file appeared as a unified diff (`--- a/ +++ b/ @@ -0,0 +1,154 @@`, every line `+`), cut
at 80 lines with "… 1 more lines", then repeated as `● Write <file>`. **Root cause:** `diff_text` cut at 80 lines and
added its own note, then `detail_block` cut again at 80 and counted only that note. **Fix:** F-030.
**Regression test:** `test_new_file_card_has_header_numbers_and_an_honest_fold`, `test_edit_view_shows_numbered_change_with_context`.

### E-029: Reinstalling the command under an open session broke it

- **Date found:** 2026-11-06 · **Milestone:** M1 · **Severity:** High · **Found by:** Claude, own mistake
- **Status:** closed

**What happened:** to add pytest to CodeMitra's dependencies I ran `uv tool install --editable . --reinstall` while the
user's `codemitra` session (started 19:55) was open. uv deleted the tool's `Lib/site-packages`, then failed to remove
`Scripts/` (`Access is denied`, python.exe in use). New launches failed; the open session could have failed on its
next lazy import.
**Root cause:** reinstall removes the whole tool environment first; on Windows a running interpreter locks its exe.
**Fix:** F-029. Repaired by installing into the existing environment
(`uv pip install --python <tool>/Scripts/python.exe -e .`); `codemitra --version` and the live check passed after.
**Regression test:** `scripts/health_check.py` skips the reinstall while `codemitra.exe` is running.
**Lesson?** L-035.

### E-028: Tests ran with CodeMitra's own Python, not the project's

- **Date found:** 2026-11-06 · **Milestone:** M1 · **Severity:** High · **Found by:** `scripts/health_check.py`, first full run
- **Status:** closed

**What happened:** the live step (`codemitra solve` from a temp folder) stopped after 15 steps: every `run_tests` said
`No module named pytest` from the tool's own `python.exe`.
**Root cause:** run_tests replaced `python` with `sys.executable`; that was the shared venv while CodeMitra ran from
source, but the tool's private venv once installed with `uv tool install`.
**Fix:** F-028.
**Regression test:** `test_tests_run_with_the_projects_python`; the health check's live step (passed after the fix:
4 steps, 26 s).
**Lesson?** L-035.

### E-027: `/commit` committed files the user had not staged

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** High · **Found by:** Claude, review of `/commit`
- **Status:** closed

**What happened:** `/commit` is documented as "Commit staged changes ... never pushes", but `_cmd_commit` called
`filesystem.git_commit`, which runs `git add -A` before `git commit`, so unstaged edits and untracked files (scratch
files, `.env` if not ignored) went into the commit. With nothing staged, `/commit --generate` still asked the model:
the `git_diff` tool replies "✓ git diff\n(no diff)", and the check looked for "no changes". A cancelled menu fell
through to "type your own message". The git calls had no timeout. It never pushed.
**Root cause:** a tool written for the agents (stage everything, then commit) reused for a user command with a
different promise; no test ran `/commit` against a real repo.
**Fix:** F-027.
**Regression test:** `tests/test_commit_command.py`.
**Lesson?** L-034.
### E-026: The repeat guard stopped normal fix loops

- **Date found:** 2026-11-06 · **Milestone:** M1 · **Severity:** High · **Found by:** Claude, writing the fresh-round test
- **Status:** closed

**What happened:** a scripted loop of write, run_tests, search, run_tests, list, run_tests ended "stopped": the third
`run_tests` was refused as a repeat because its arguments are always `{}`.
**Root cause:** the guard (E-023) treated any identical call as pointless, but tests and commands are meant to be
re-run after changes, and a file's content changes after an edit.
**Fix:** F-026.
**Regression test:** `test_repeat_guard_allows_rerunning_tests_and_rereading_after_an_edit`,
`test_fresh_round_after_repeated_failures_keeps_files_and_hands_off`.
**Lesson?** -

### E-025: Context use counted every call; compaction fired far too early

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** High · **Found by:** user, chat in codemitra-playground
- **Status:** closed

**What happened:** after "so step 1 is done...??" the old file agent stopped at its 20-call limit (E-002 fix) while
writing the game; the turn ended with "Let me split this into smaller steps:" and CodeMitra auto-compacted with
`usage_tokens_before: 193304` although the 4B context was 64K. The agent had written `config.py`,
`food_generator.py`, `input_handler.py`, `main.py` into the level definition folder `levels/01-snake/`.
**Root cause:** `sess_in + sess_out` adds up the input of every model call, and every call resends the whole history,
so the number grows much faster than the context really fills. The status line's "ctx %" and the auto-compact check
both used it. (The 20-call stop and the writes are the old chat path, replaced by the core loop in M1 stage 2.)
**Fix:** F-025. The 4 stray files were moved out of the level folder (backup in the session scratchpad).
**Regression test:** `test_context_use_is_the_latest_prompt_not_the_sum_of_calls`.
**Lesson?** L-033.

### E-024: CodeMitra's web search did not work

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** High · **Found by:** user, after E-023 ("its mitra job, what is the point of it if you do it")
- **Status:** closed

**What happened:** `search_web` only scraped DuckDuckGo, which times out from this machine on every endpoint (duckduckgo.com,
html., lite.). Bing answers automated requests with unrelated pages; Mojeek returns a captcha. When the repeat guard
stopped the loop, the user got only "Stopped" and no answer; `_finalize_summary` replaced the model's answer with
"Completed part of the web request, but hit N errors" whenever any call had failed.
**Root cause:** one scraped search page as the only source; no final answer after a stop; errors overrode answers.
**Fix:** F-024.
**Regression test:** `tests/test_web_search.py` (6). Live, qwen3.5:4b, "search about the Qwen 3.5 and newer Qwen
series models": 1 search + 4 reads (Hugging Face model cards, Ollama, GitHub), a sourced answer in 30 s; before the
fix it ran 100+ failing searches with no answer.
**Lesson?** L-032.

### E-023: The same failing search, over and over

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** High · **Found by:** user, terminal test
- **Status:** closed

**What happened:** the web agent called `search_web` more than 100 times; after narrowing the query a few times,
qwen3.5:4b repeated `Qwen model specifications` about 80 times. Every call returned `✗ Web search failed: <urlopen
error timed out>` (DuckDuckGo's HTML page is not reachable from this machine right now).
**Root cause:** E-002 (no step limit; the user's session still ran code from before that fix, so it never stopped);
and nothing stopped identical repeats or a tool that fails every time, so even with the 20-call limit the model
could spend all 20 calls on the same failed search.
**Fix:** F-023 (on top of F-018's 20-call limit).
**Regression test:** `test_web_agent_stops_when_search_keeps_failing` (the user's session), `test_identical_calls_are_not_rerun_and_then_stop`,
`test_repeat_guard_resets_failures_after_a_success`.
**Lesson?** L-031.

### E-022: The router picked the first keyword it checked, anywhere in the message

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** Medium · **Found by:** user, terminal test (with E-020)
- **Status:** closed

**What happened:** "can you make a clean plan for Level 01 ... 3. test" -> `test` ("Preparing a verification step");
"fix the failing test in test_game.py" -> `test`.
**Root cause:** the keyword checks run in a fixed order (test before fix, plan, ...) and match substrings anywhere.
**Fix:** F-021.
**Regression test:** `test_leading_verb_routes_the_request` (6 cases incl. the user's message),
`test_words_containing_test_are_not_test_requests`.
**Lesson?** L-029 (same class as E-019).

### E-021: Windows command splitting kept the quotes

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** Medium · **Found by:** Claude, writing the E-003 test
- **Status:** closed

**What happened:** `shell.execute('python -c "print(42)"')` exited 0 with no output; `"C:/x y/python.exe" -m pytest`
was refused as `'python.exe"' is not in the allowed commands list`.
**Root cause:** `shlex.split(posix=False)` (used on Windows so backslashes survive) keeps quote characters in the
arguments.
**Fix:** F-020.
**Regression test:** `test_split_command_strips_outer_quotes_on_windows`.
**Lesson?** -

### E-020: A turn ended with nothing on screen

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** High · **Found by:** user, terminal test (sent twice)
- **Status:** closed

**What happened:** the request was routed as `test` (it contains "test"), shown as "Preparing a verification step";
the chat model called the `execute_plan` tool with no approved plan; the tool answered "Use `/plan approve` first,
then `/plan next`" (commands removed on 2026-11-05); the follow-up model call returned no text, and CodeMitra printed only
the token footer. The reply reached `.codemitra/activity.md` but never the screen.
**Root cause:** the `execute_plan` branch printed no tool line, an empty follow-up was not treated as an error (only an
empty first reply was), and 11 messages still named removed commands.
**Fix:** F-016.
**Regression test:** `test_no_text_mentions_removed_commands` (scans `app/` for removed commands in backticks),
`test_unapproved_plan_reply_names_no_command`.
**Lesson?** L-030.

### E-019: Questions started builds; files written to a nested copy of the project

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** High · **Found by:** user, reviewing errors.log with Claude
- **Status:** closed

**What happened (codemitra-playground, from `.codemitra/execution_trace.jsonl`):**
1. "ok lets start with snake game ... plan for the game first, no coding" created a level with `assert True` tests and
   a `start/main.py` that does not parse, under `codemitra-playground/codemitra-playground/levels/01-snake/`.
2. "whats the plan now" was saved as the plan goal and started a PlanWorkflow (13:24, again 14:12), which wrote
   `snake_game_project/`, `ARCHITECTURE.md`, `DESIGN.md`, `PLAN.md` in the repo root.
**Root cause:** the regex intent router matched the substring "plan" anywhere (also inside "explain") and had no idea of
a question or of "no coding"; the file tools joined a relative path that began with the workspace's own folder name onto
the workspace.
**Fix:** F-015. The leftovers were moved out of the playground (backup in the session scratchpad); `.codemitra/` is now
ignored by the playground repo.
**Regression test:** `TestQuestionsAreAnswered`, `TestWorkspaceNameIsNotNested` in `tests/test_main_ux.py`.
**Lesson?** L-029. The regex router itself is removed in the M1 loop rewrite; this is the stopgap.

### E-018: Bad tool arguments crashed the turn

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** High · **Found by:** user, `.codemitra/errors.log` in codemitra-playground
- **Status:** closed

**What happened:** during a plan run, `filesystem.run` -> `create_file` raised
`ValidationError: content: Input should be a valid string [input_value={'game': {'screen_width': ..., 'color': [255, 0, 0]}}]`.
The error went up to the chat loop, which printed "Error" and stopped the plan.
**Root cause:** tool calls were run with `fn.invoke(args)` and no error handling, so any wrong argument type from the
model ended the turn instead of going back to it as a tool result. Small models often send JSON file content as an
object.
**Fix:** F-014.
**Regression test:** `TestBadToolArguments` in `tests/test_filesystem.py` (3 tests; all fail without the fix).
**Lesson?** L-028.

### E-017: Old and new terminal interface mixed

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** Medium · **Found by:** user, terminal test against the mock
- **Status:** closed

**What happened:** startup showed the model picker, a GPU line with an emoji, four "loaded" notes, a "Session
Snapshot" box with an out-of-date compact threshold, and "No Ollama API key provided" before the new header. Command
replies were still cyan boxes, and the plan approval opened a full-screen blue `radiolist_dialog`.
**Root cause:** part 1 added the new output (`app/ui/`) for the chat turn only; every other print path kept its old
panel or dialog. Nobody compared the whole session against the mock.
**Fix:** F-013.
**Regression test:** `test_startup_shows_no_banner`, `test_startup_model_uses_the_last_model_without_asking`,
`test_approval_shows_tool_line_coloured_diff_and_question`, menu tests in `tests/test_ui.py`.
**Lesson?** L-027.

### E-016: Thinking models showed nothing while they thought

- **Date found:** 2026-11-06 · **Milestone:** M2 · **Severity:** High · **Found by:** Claude, live check of the new streaming UI
- **Status:** closed

**What happened:** with `qwen3.5:4b`, a 3-bullet question took 116 s and 8.2K output tokens; the thinking timer showed
0 thinking tokens and no answer text appeared.
**Root cause:** langchain-ollama 1.1.0 with `reasoning=None` does not ask Ollama to separate thinking and does not
keep it, so the reasoning was neither shown nor counted; CodeMitra also printed nothing for an empty reply.
**Fix:** F-012.
**Regression test:** `test_thinking_models_get_reasoning_on_so_thinking_is_not_dropped`,
`test_non_thinking_models_keep_their_default` (tests/test_llm.py).
**Lesson?** L-026.

### E-015: Unknown slash command went to the model, which used a model the user does not have

- **Date found:** 2026-11-05 · **Milestone:** M2 · **Severity:** High · **Found by:** user, first terminal test
- **Status:** closed

**What happened:** typing `/run` (no argument) fell through to the chat model; routing picked the `planner` role,
whose default model was `qwen3:14b`, not installed: `model 'qwen3:14b' not found (status code: 404)`. Startup also
prompted for an Ollama cloud API key every time.
**Root cause:** local-codex hard-coded per-role models (`qwen3:14b`, `qwen2.5-coder:14b`, `qwen2.5-coder:7b`) in
`config.py` and `agents/registry.py`; unknown slash commands had no handler; the cloud-key prompt predates D-025.
**Fix:** F-011.
**Regression test:** `test_no_role_defaults_to_a_model_the_user_may_not_have`, `test_load_exposes_default_agent_model_mapping`,
`TestSlashCommands`.
**Lesson?** L-025.

### E-014: Commands the user typed with `!` were blocked by the model's allow-list

- **Date found:** 2026-11-05 · **Milestone:** M2 · **Severity:** High · **Found by:** user, first terminal test
- **Status:** closed

**What happened:** `! mkdir snake_game` printed `Permission denied: command 'mkdir' denied by policy`.
**Root cause:** typed commands went through the same allow-list and deny-first policy as model-run commands, and
were split and started without a shell, so built-ins like `mkdir` could not run anyway.
**Fix:** F-010.
**Regression test:** `TestTypedByUser` in `tests/test_shell.py` (5 tests, incl. the model path still blocked).
**Lesson?** L-025.

### E-013: Quoted path in `env_commands` not found on Windows

- **Date found:** 2026-11-05 · **Milestone:** M2 · **Severity:** Medium · **Found by:** `test_resolve_expands_workspace_env_commands_and_env`
- **Status:** closed

**What happened:** an env command like `"C:\...\python.exe" -c "..."` failed with `FileNotFoundError`.
**Root cause:** `shlex.split(..., posix=False)` keeps the surrounding quotes in each token.
**Fix:** F-009.
**Regression test:** `test_resolve_expands_workspace_env_commands_and_env`.
**Lesson?** L-019 (portability) covers it.

### E-012: local-codex MCP client could not reach real MCP servers

- **Date found:** 2026-11-05 · **Milestone:** M2 · **Severity:** High · **Found by:** code review before connecting servers
- **Status:** closed

**What happened:** `app/mcp.py` framed messages with `Content-Length` headers (the LSP style), so it only worked with
its own `app/mcp_servers/filesystem.py`. It also started a new process for every tool call, and its blocking `readline`
had no timeout. Built-in `read_file` and `list_directory` were routed through it, so every file read started a process.
**Root cause:** hand-written protocol code, tested only against its own server.
**Fix:** F-008.
**Regression test:** `tests/test_mcp.py` (25 tests against a fake server built with the official SDK, including
timeouts), `TestReadFile.test_reads_locally_without_starting_an_mcp_server`.
**Lesson?** L-024.

### E-011: Lookups counted as model calls; title call taken as the work call; Codex requests unread

- **Date found:** 2026-10-26 · **Milestone:** M0 · **Severity:** High · **Found by:** first live overhead runs
- **Status:** closed

**What happened:** Aider's only logged call was `POST /api/show` (model info), yet it counted as a model call, so a run
that never generated would not be flagged infra. OpenCode's first call was a 588-token title request with 0 tools, which
the overhead measure reported as its prompt cost. Codex's `/v1/responses` requests use `input` and `instructions`, which
the proxy did not read.
**Root cause:** "model call" was defined as "a POST whose body parses"; the fake agent in the tests only sent `/api/chat`.
**Fix:** F-007.
**Regression test:** `test_summarize_counts_only_generation_calls`, `test_only_lookups_is_infra`,
`test_proxy_reads_responses_api_requests`.
**Lesson?** L-023.

### E-010: Codex exited at once; its per-run config folder did not exist

- **Date found:** 2026-10-26 · **Milestone:** M0 · **Severity:** High · **Found by:** first live overhead run
- **Status:** closed

**What happened:** `Error finding codex home: CODEX_HOME points to ...\home/codex, but that path does not exist`.
**Root cause:** configs point `CODEX_HOME`, `CLAUDE_CONFIG_DIR` and `XDG_*` at `{home}/...`; only `{home}` was created.
Claude Code and OpenCode create theirs, Codex does not.
**Fix:** F-006.
**Regression test:** `test_per_run_config_dirs_exist`.
**Lesson?** L-023.

### E-009: Preflight counted a loaded model's RAM twice

- **Date found:** 2026-10-26 · **Milestone:** M0 · **Severity:** Medium · **Found by:** second agent run in a row
- **Status:** closed

**What happened:** `free RAM 5.5 GB < 6.2 GB needed for qwen3.5:4b` while qwen3.5:4b was already loaded.
**Root cause:** the new RAM rule (model file + 3 GB) did not allow for the model already holding its memory.
**Fix:** F-005.
**Regression test:** `test_loaded_model_needs_only_headroom`.
**Lesson?** none (one-off).

### E-008: Model screen's long-prompt case was silently cut by Ollama

- **Date found:** 2026-10-26 · **Milestone:** M0 · **Severity:** High · **Found by:** live run (prompt tokens looked wrong)
- **Status:** closed

**What happened:** on qwen3.5:4b, C09 ("same exact edit inside a long prompt") reported 710 prompt tokens, fewer than
C04 (765), which holds a subset of its messages. The model answered `read_file` and the case scored as a model failure.
**Root cause:** the filler is ~17K tokens (the comment said ~10K; never measured) and the screen ran at `num_ctx` 16384.
Ollama drops the oldest messages to fit, with no error, so the task message was gone. The L-001 failure, inside our own
tool.
**Fix:** F-004.
**Regression test:** `test_cut_prompt_is_void_not_a_pass` (tests/test_bench_model_screen.py).
**Lesson?** L-022.

### E-005: local-codex is Windows-only

- **Date found:** 2026-10-24 · **Milestone:** M0 · **Severity:** Medium · **Found by:** first CI run on Linux · **Status:** closed (2026-11-06)

**What happened:** 553 passed, 8 failed on ubuntu-latest (all pass on Windows): skill bodies not found
(`Could not read skills\05-rag-pipeline\SKILL.md`), run hints mix `\` and `/`, intent routing returns Windows paths
(`tests/test_main_ux.py`, `tests/test_skills.py`).
**Root cause:** paths built and stored as Windows strings; PowerShell assumed for run commands.
**Fix:** F-022 (fixed now instead of waiting for M1). The Linux CI job is blocking again.
**Regression test:** the 8 Linux failures pass; `tests/test_review_fixes.py` E-005 section; Linux CI blocking.
**Lesson?** L-019.

### E-004: Model-advisor command crashes after finishing

- **Date found:** 2026-10-24 · **Milestone:** M0 · **Severity:** Medium · **Found by:** lint (ruff F821) when importing local-codex · **Status:** closed

**What happened:** `_cmd_recommend` in `app/main.py` ended with 7 lines copied from the start of `_cmd_brainstorm`
(`topic = raw.strip()[11:]...`). They ran after every advisor run and raised `NameError: raw`. No test covered the command.
**Root cause:** a paste left in the wrong function; the original repo had no lint gate for undefined names.
**Fix:** F-001.
**Regression test:** CI lint gate `ruff check` with F82 (undefined names) fails without the fix.
**Lesson?** L-018 (lint gate for undefined names from day 1).

### E-003: Shell allowlist checks only the program name; path checks pass when no workspace is set

- **Date found:** 2026-10-24 · **Milestone:** review · **Severity:** Medium · **Found by:** local-codex review · **Status:** closed (2026-11-06)

**What happened:** `shell.py:407` allows a command if `pathlib.Path(parts[0]).name` is on the list; `python`, `pip`,
`node` and `npx` are on it, so `python -c "<anything>"` passes. `shell.py:207` and `filesystem.py:96` skip the path check
when no workspace is set.
**Root cause:** allowlist designed for convenience, not containment; fail-open default.
**Fix:** F-019.
**Regression test:** `test_review_fixes.py`: no-workspace refusals, inline code refused / approved, detection.
**Lesson?** L-014

### E-002: Agent loops run `while True` with no step limit

- **Date found:** 2026-10-24 · **Milestone:** review · **Severity:** Medium · **Found by:** local-codex review · **Status:** closed (2026-11-06)

**What happened:** `filesystem.py:958`, `shell.py:645`, `reader.py:456`, `web.py:244` loop until the model stops calling
tools. A small model that repeats a call never stops.
**Root cause:** loops written for models that end on their own.
**Fix:** F-018.
**Regression test:** `test_review_fixes.py`: each of the 4 agents stops after 20 calls.
**Lesson?** L-013

### E-001: Repair loop stops early: `edit_file` missing from `mutating_tools`

- **Date found:** 2026-10-24 · **Milestone:** review · **Severity:** High · **Found by:** local-codex review · **Status:** closed (2026-11-06)

**What happened:** `app/langgraph_workflows.py:55` lists `create_file`, `move_file`, `delete_file`, `delete_folder`,
`create_folder` but not `edit_file`. A repair that only edits files counts as "no code changes", so the loop stops.
**Root cause:** set maintained by hand; tests (`tests/test_langgraph_workflows.py:34,106`) only use `create_file`.
**Fix:** F-017.
**Regression test:** `test_edit_file_counts_as_a_code_change`.
**Lesson?** L-012
