# Tests only you can do

Pruned 2026-12-08 (D-104): open checks first; superseded ones marked [~] with the decision that replaced them.

Everything automatable is run by Claude. This list is only what needs a person: your eyes, your accounts, your
machine or your judgment. Updated every release.

| ID | Milestone | What to do | Why it needs you | Status |
|---|---|---|---|---|
| U-001 | Before starting | Write the GPU model, VRAM and current power cap in STATUS.md | Your machine settings | done by Claude via `nvidia-smi` (2026-10-24) |
| U-002 | M0 | Log in to the stock agents used as baselines | Your accounts | not needed: all five run on Ollama without a login (2026-10-26) |
| U-003 | M0 | Approve the release check, then the first push and the v0.0 post | Publishing is your call | open |
| U-004 | M4 | Record the 15-30 s demo for the README (script below; the 2-minute video is optional, D-110) | Your voice and screen | open |
| U-005 | M4 | Fresh-eyes read of README and CASE_STUDY | Needs someone who did not write them | open |
| U-006 | M0 | Free RAM before model runs: close Edge, Chrome and the ChatGPT app, or reboot and open nothing else | Your apps and tabs | open again: done 2026-10-26 for the model check (~6 GB free), but the idle bench server was then stopped for low memory; needed before the baselines |

### U-004: the demo script (15-30 s, for the top of the README)

**What the viewer should see:** CodeMitra builds a small feature from a written spec, runs the tests, and does not
say "done" while a test fails. Record the terminal only (for example with asciinema, or a screen recorder at a big
font). Real time is a few minutes on the laptop: cut the waits, or speed them up, and say so in the caption.

1. **Set up a tiny project** (before recording): a folder `demo-shop` with `cart.py` (a `Cart` with `add(item,
   price)` and `total()`), `tests/test_cart.py` (2 passing tests), `git init` and one commit. Add
   `specs/F-001-discount.md`: "Add `apply_discount(percent)` to Cart; 0-100 only, else ValueError; total rounds to
   2 decimals", with one task whose "Done when" is `python -m pytest -q`. Ask Claude to write these files (the spec
   must follow the spec format that `solve --plan` checks).
2. **Recording, shot 1 (3-5 s):** `cd demo-shop` and `cat specs/F-001-discount.md` (the viewer sees the spec).
3. **Shot 2 (10-15 s, sped up):** `codemitra solve --plan specs/F-001-discount.md`. The viewer sees it write a test
   first, the test fail, then the change, then the tests run.
4. **Shot 3 (5 s), the point of the demo:** the moment a test still fails and CodeMitra sends "done" back ("not done
   yet", or the end line that says what was not verified). If it does not happen in the take, record again, or end
   on the honest end line that lists what the final test run verified.
5. **Shot 4 (3 s):** `python -m pytest -q` by hand: all green.
6. **Caption:** "qwen3.5 9B on a laptop GPU (sped up 4x). It only says done when your tests pass."

Claude embeds the file at the top of the README once you send it (B6).

## Still to check (2026-12-08)

### D-113: the terminal (before it ships; about 10 minutes)
- [ ] Start it in a project you worked in: "Last time …" is true, and Tab takes the grey suggestion.
- [~] The box and the status line stay at the bottom while it thinks, writes and builds (D-114); no flicker? Make the window narrow: still one line? (superseded by the next check)
- [ ] The box is on the last rows of the window all the time (D-116), and the welcome box starts right under your command (D-120): at the start, while it thinks, writes and builds, under a question, during `! <command>`. No flicker? Scroll up, select and copy still work? Resize the window while it works
- [ ] Ask something long; type a second message and Enter while it answers: you see it, and it is sent when the answer ends.
- [ ] Type half a message while it works, then let it finish: the text waits in the input box.
- [ ] `/plan <small task>`, Go: the steps tick off, the live line says what it does; esc stops it, and the note says where.
- [ ] After a change: esc twice on the empty line, pick a message, "files and the conversation": the files are back.
- [ ] `/theme light`, then `/theme phosphor`: readable in your terminal? Does anything look odd or feel slow?
- [ ] `exit`: closes at once; the next day's start still knows the conversation.

### v1.0: the five workflows in real use (after the next ship; 2-3 days, in your own git projects)
Just work as usual; tick what you met. Something odd: `/bad <why>`, and Claude reads the run logs.
- [ ] **Chat:** ask how something works: an answer with file:line, no edit.
- [ ] **Change:** "add <a small feature>": a plan, Enter, "working on the branch codemitra/change-…", then keep / squash / leave / drop. Once, choose drop with an unsaved edit of yours in the same file: your edit is still there.
- [ ] **Fix:** paste a real traceback: a plan, a fix branch, a test that shows the bug, all tests pass, keep.
- [ ] **Ctrl+C** in the middle of one fix or plan: `git status` shows your own branch.
- [ ] **Run:** `/try` in a project it does not know: it asks how to start it, and the next `/try` does not ask.
- [ ] **Commands:** `/new <name>` once, then `/add <library>` in it.
- [ ] `/last` after any of them: true, and useful?

### D-109: rules, debug journal, review angles, fail-first, blocked (after the next ship)
- [ ] In a project, create `.codemitra/rules/style.md` with a first line `paths: *.py` and a rule; `/rules` lists it. Ask CodeMitra to change a .py file: the rule shows in that read's tool output.
- [ ] Make a change and run `/review`: three headed parts (Line by line, Removed behaviour, Python pitfalls) and an "Angles walked" line; it takes about three times as long as before.
- [ ] Ask for a fix where the tests keep failing: from the second round, `.codemitra/debug.md` exists with Hypothesis / Change / Result per attempt. (Add `.codemitra/` to the project's .gitignore if it is not there.)

### D-108: talk first, and a look-up always searches (after the next ship)
- [ ] Say "i am just thinking if you could set up a memory graph for our projects": an answer that talks it through and ends with an offer, no plan. Then "yes": the plan appears and includes what you talked about.
- [ ] Say "build a small todo app with tests": the plan appears straight away, as before.
- [ ] Ask "pull the recent work on self-improving agents": a "Searching: …" line appears before the answer, and the answer names its sources.

### D-107: grow the context instead of summarising (after the next ship)
- [ ] In a long laptop chat (~105K tokens; `/status` shows it), with 10 GB+ RAM free: before "Compacting", a menu asks to grow to 192K or 256K. Grow: "context: 256K for this session", the next reply is slower once (Ollama reloads), no summary. Restart: back at 128K.
- [ ] Same with little RAM free (under ~6 GB): no question, it compacts as before.

### The audit of 2026-12-10: terminal and Kaggle (after the next ship)
- [ ] Start `codemitra` in a new Git Bash window: the header appears within a few seconds (E-241, E-242); the folder line ends with the project's name; the tips line is the last line above the prompt.
- [ ] `/kaggle start`, then ctrl+c while it waits: "following the run in the background"; keep chatting; when it is ready the chat says so and switches to Kaggle (E-236). If Kaggle says "queued" for more than 2 hours, the next start pushes a new run (E-225).
- [ ] Type `kaggle status` (no slash): `/kaggle status` is put in the input box; Enter runs it (E-246).
- [ ] After an answer, type `-v makes it verbose` and Enter: it is sent whole (E-239); `-` then Enter alone rates the answer.
- [ ] Type `/k` and pick `/kaggle` from the menu: only `/kaggle ` is inserted (E-240).
- [ ] Esc on "Apply this edit?": a plain no, no "why?" (E-243).
- [ ] Ask "what is the status of <a project you finished earlier>": a claim from the earlier session shows a faint ↺ line, not "Unverified" (E-226).

### D-104 C: the chat's notes come with the message (new, 2026-12-08)
- [ ] In a new chat ask "what can you do?": it lists real features (Kaggle, tests, plans, MCP, skills, mails) and claims nothing from "Not built yet" (charts).
- [ ] Ask "draft a mail to <someone> about <something>": a Subject line, your signature from me.md, plain text, [placeholders] for missing facts.
- [ ] Say "hi mitra" and "good, what about you": a short friendly reply, no feature list.


Each item keeps its date and decision in brackets, so you can find where it came from.

### Install and setup

- [~] With CodeMitra closed: `uv tool install --reinstall -e <path to your clone>`
      (adds the kaggle package) (2026-11-10, D-061) (superseded: missing packages are installed by themselves, D-117)
- [ ] A friend on 0.8.9 or 1.0.0 runs `codemitra update`, then `codemitra`: the start box says 1.0.1 or newer, and "hi"
      gets an answer, with nothing pasted (2026-12-24, D-117)
- [ ] A friend (or a spare Windows user account) clones and runs `setup.ps1`: Ollama, the model, Kaggle guidance,
      "Ready" at the end, without your help (2026-11-14, D-083)
- [ ] Check `~/.codemitra/me.md` (seeded with your name, signature, tone, stack): change anything that is not you
      (2026-11-10, D-068)

### Kaggle and the remote GPU

- [ ] Kaggle: phone verified; Settings shows the weekly GPU quota (write it in STATUS) (2026-11-10, D-060)
- [ ] The Kaggle step with a new account: the page opens, the pasted token signs in, the hours show (2026-11-14)
- [ ] `codemitra kaggle status`: your hours (used / 30 / reset) (2026-11-10, D-061)
- [ ] `codemitra kaggle start`: stages, then ready within ~8 min; the `codemitra` header says remote GPU and shows the
      hours line (2026-11-10, D-061)
- [ ] `codemitra kaggle start`: qwen3.5:latest at 256K, fully on the GPU (2026-11-11, v0.7.0)
- [ ] `/kaggle start`: the start shows "web search ready (N results in a test)"; then *"latest news about qwen"*
      cites news or blog pages (must-have 10; needs your GPU hours) (2026-11-15)
- [ ] In the chat: `/kaggle stop` switches back to this machine; Kaggle shows the run ended; `/kaggle start` switches
      live (2026-11-10, D-061)
- [ ] Leave it unused 30+ min: the run ends by itself (2026-11-10, D-061)
- [ ] Your next start (key set, not decided): asked once, "Yes, when I need it" pre-selected; then one ready line
      (2026-11-10, D-064)
- [ ] Friend's first start (no key): "Use a free Kaggle GPU? Yes, guide me / Later / No" (2026-11-10, D-064)
- [ ] `/kaggle use now`: Kaggle starts in the background; `/kaggle` shows the setting (2026-11-10, D-064)
- [ ] Fresh machine (empty ~/.codemitra): first start offers Kaggle; Yes opens the settings page and takes the token
      (2026-11-10, D-062)
- [ ] Status line shows `☁ kaggle · … h left` on Kaggle and `💻 laptop` after `/kaggle stop` (2026-11-10, D-062)
- [ ] shift+tab to plan mode: next message runs on the laptop (one ☁/💻 line); back: on Kaggle (2026-11-10, D-062)
- [ ] Stop the Kaggle run from kaggle.com while CodeMitra works: report in `.codemitra/reports/`, your message back in
      the box (2026-11-10, D-062)
- [ ] Write work with Kaggle off: asked once; Yes starts it in the background and the status line shows progress
      (2026-11-10, D-062)
- [ ] Turn the Wi-Fi off with Kaggle up: the status line says offline, the next turn runs on the laptop, Kaggle is
      used again after Wi-Fi is back (must-have 13) (2026-11-15)
- [ ] Plan-first on Kaggle no longer fails with error 524 (2026-11-11)
- [ ] Manual notebook path: import `remote/kaggle/codemitra_kaggle_server.ipynb`, GPU T4 x2 + Internet on, Run All:
      it prints `codemitra remote set ...` within ~6 min; the load line says "fully on GPU" at 262144 (2026-11-10, D-060)
- [ ] Laptop: paste the line, start `codemitra`: header `remote GPU`, `☁ runs on kaggle at 256K`; a chat reply
      streams (2026-11-10, D-060)
- [ ] `/run` a small plan on it; `codemitra remote off` afterwards; stop the Kaggle session (2026-11-10, D-060)

### Chat behaviour

- [ ] Restart CodeMitra: the header shows qwen3.5:latest; "hi", "i am thinking…", "either X or Y" get short replies,
      no file reading (2026-11-11, v0.7.0)
- [ ] "hi" answers at once, no tools (2026-11-10)
- [ ] "good what about you" after "hi": no project talk; "i am thinking mitra": ends with a question (2026-11-11)
- [ ] "how does the paddle move?" reads the code and cites file:line; "make … " changes and tests it (2026-11-11)
- [ ] In one of your projects ask "explain how X works": an answer in under a minute with file:line, no edits
      (2026-11-10)
- [ ] A follow-up ("and where is Y?") builds on what it read (2026-11-10)
- [ ] "brainstorm ideas to make <your game> harder": it reads the code first, 3-5 ideas with file:line (2026-11-11)
- [ ] "can we brainstorm on <an idea>" answers (no plan); then "ok lets build it" plans it with what you discussed
      (2026-11-11)
- [ ] Talk about an idea, type `exit` ("remembering this conversation"), restart, "let's continue the … idea"
      (2026-11-11)
- [ ] "draft a mail to …" gives a mail in your voice, signed as you, nothing invented; "make it shorter" refines it
      (2026-11-10)
- [ ] `/copy`, then paste into your mail app: the text arrives intact (2026-11-10)
- [ ] A code request ("fix the failing test in …") still works with tools as before (2026-11-10)
- [ ] *"read <a file in another folder>"*: the question appears; yes reads it, no is respected (must-have 12)
      (2026-11-15)

### Plan first and `/run`

- [ ] "where did we last stop": the brief appears at once (no tool calls) (2026-11-10, D-065)
- [ ] "build a feedback web app" shows a plan and asks before building (2026-11-11)
- [ ] A big request (e.g. "add a pause menu and a high score file"): a plan, then Go builds it step by step
      (2026-11-10, D-065)
- [ ] Change it: say what to change; the plan is redone; Save: `/run <name>.plan.md 4` works (2026-11-10, D-065)
- [ ] Reading a big file shows an outline, then the model reads only a part (2026-11-10, D-065)

### Feedback, learning and the coach

- [ ] After an answer, press `+` (or `-`) on the empty prompt: "Turn N … marked 👍" at once, no Enter (2026-11-14, D-079)
- [ ] `+1 for this` typed as a message still types normally (only a first key on an empty prompt rates) (D-079)
- [ ] After a turn that changed files: a dim "worked? + yes · − no" line (not after every turn) (D-079)
- [ ] `exit` after 3+ turns: "rate this session 1–5"; a digit is noted, any other key skips (D-079)
- [ ] Say "why dont you do that" after an answer: `codemitra coach` / the records show it as unhappy for that turn
      (D-079)
- [ ] A session of 5+ turns, then `exit`: "noted how N answer(s) went" (must-have 9) (2026-11-15)
- [ ] A wrong answer: `/bad <why>` (this is evidence for `codemitra improve --chat`) (2026-11-11)
- [ ] With CodeMitra closed: `codemitra improve --chat --dry-run` shows the evidence count and one proposed rule
      (2026-11-11, D-073)
- [ ] When the GPU is free (~20 min): `codemitra improve --chat`, then `codemitra harness` shows any kept rule
      (2026-11-11, D-073)
- [ ] With about 12 GB free, or on Kaggle: `codemitra improve --chat` runs one round with the fair gate and says kept
      or dropped with the reason (must-have 7) (2026-11-15)
- [ ] `codemitra coach`: the report lands in ~/.codemitra/coach/ with findings from your sessions; rules it suggests
      show as queued (2026-11-11, D-075)
- [ ] `codemitra score --quick` on the laptop; once on Kaggle: `codemitra kaggle start`, then
      `codemitra score --remote` (2026-11-11)

### Sharing sessions

- [ ] After the friend's invite: `codemitra share --push` lands in people/<name>/ of codemitra-logs; then
      `codemitra share --pull` on your side and `codemitra dashboard` shows it (2026-11-14, D-081)
- [ ] `exit` with at-exit = ask: "share this session?" appears; `y` pushes, any other key skips (2026-11-14, D-081)

### Skills and MCP servers

- [ ] `codemitra skills add <a skill folder or a git URL of skills>`, then in a chat ask for that job: CodeMitra opens
      the skill (a `use_skill` line) and follows it (2026-11-15, E-134)
- [ ] `codemitra mcp add <a server you use> -- <its command>`: it starts at once and lists its tools (2026-11-15, E-134)

### Status line and memory

- [ ] Restart CodeMitra: bottom right shows CPU · RAM free · GPU; after an answer also tok/s (2026-11-11, v0.6.3)
- [ ] Open Chrome tabs until RAM is low: RAM turns orange; a slow answer turns tok/s orange (2026-11-11, v0.6.3)
- [ ] `/free` lists Edge, Code, Chrome, Claude ... with sizes; Edge and Chrome are pre-ticked, Code and Claude are not
      (2026-11-10, D-059; real programs, tests only use stand-ins)
- [ ] space / 1-9 tick, enter closes: Edge closes like ✕ and reopens its tabs next time (D-059)
- [ ] a program with a save prompt stays open: CodeMitra asks before forcing; "No" leaves it open (D-059)
- [ ] the last line shows GB freed and a new ✓/⚠/✗, and the model then loads (D-059)
- [ ] The start line says the context it picked when RAM is short (no `/context` chosen) (2026-12-06)

### Terminal keys (2026-11-06, D-035)

Real Windows Terminal, `python -m app.main`. Automated tests drive the same key bindings through a simulated input;
these need a real console and a person.

- [ ] Shift+enter makes a new line; enter sends; alt+enter and ctrl+j also make a new line
- [ ] ↑↓ move between lines in a multi-line prompt; at the top line ↑ shows the previous prompt (also after a restart)
- [ ] Ctrl+←/→ jump words; ctrl+backspace deletes a word; ctrl+r finds an earlier prompt
- [ ] Typing `/` opens the command menu with descriptions; `@ga` offers `snake/game.py`
- [ ] Pasting 40+ lines shows `[pasted text #1: N lines]`; the model receives the full text
- [ ] Esc while the model writes stops it and keeps the partial answer; text typed meanwhile is in the next prompt
- [ ] Shift+tab changes the mode in the status line (ask → auto-edit → plan)
- [ ] A command with long output shows 10 lines and `+N lines (ctrl+o)`; ctrl+o prints the rest
- [ ] An approval rings the bell / flashes the taskbar and the tab title says "waiting for you"
- [ ] Ctrl+l clears the screen; ctrl+c clears the input; ctrl+c twice on an empty line quits

### `/try` and fixing your apps

- [ ] In mitra-try/calculator_app, "run it" asks GUI or html once; the second "run it" does not ask (2026-12-06, E-218)
- [ ] In the Tkinter calculator, press = after 2π; your next message shows the error and offers the debug flow
      (2026-12-06)
- [ ] After installing Playwright for CodeMitra, `/try` on the html calculator prints a page check and a screenshot
      path (2026-12-06)

### Neon Chomp live check (2026-11-14, E-125, E-126)

Restart CodeMitra in mitra-try. On Kaggle or the laptop.

- [ ] "i cant move the orb in neon chomp, check the keyboard controls and fix them" → it changes files (no "apply it
      manually"), and the tests that run are neon_chomp's (`in neon_chomp/`), not brick-breaker's
- [ ] It answers a bold "Should I …?" with work when you say "yes", without asking again
- [ ] No "fixed" / "running successfully" while a test fails; if one slips through, the next answer corrects it
- [ ] It stays on neon_chomp (never reads brick-breaker files unless you name it)
- [ ] `python neon_chomp.py` in neon_chomp/: the arrows and WASD move the orb

## Superseded checks (kept for the record)

The open checks from these dated sections moved to the list above; only the superseded ones stay here.

### 2026-11-15 · Skills and MCP servers (E-134)

- [~] `codemitra mcp add <a server you use> -- <its command>`: it starts at once and lists its tools; in a chat
  "use <server> to ..." asks you before each of its tools (superseded: D-101, the model's mcp_find/mcp_call tools
  removed; the add part is above)

### 2026-11-11 · Two self-improvement layers (D-075)

- [~] Use CodeMitra, mark 3 wrong answers with `/bad <why>`, exit: "learning in the background" appears (superseded:
  D-098, no learning round starts by itself)
- [~] ~20 min later, start CodeMitra: "learned since last time: …" (or nothing if the rule was dropped);
  `codemitra harness` (superseded: D-098, rounds only start when you run them)

### 2026-11-10 · Questions about code (D-068 step 2, v0.5.0)

- [~] A hard question: it stops at 6 steps and still answers, saying what it could not check (superseded: D-071, the
  6-step explain path runs only in the router architecture; phased is the default)
