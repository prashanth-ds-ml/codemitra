# Using CodeMitra

Start it in a project folder: `cd ~/my-project` then `codemitra`. The header shows the model, where it runs (laptop
or Kaggle) and a memory check (**✓** fine; **⚠ / ✗** not enough free memory: see `/free` below).

## Just type
- **Questions about your code:** *"explain the game logic"*, *"where is the API defined?"* are answered read-only,
  with `file:line` references; nothing is changed. So are brainstorms and reviews (*"ideas to make the game
  harder"*); *"go with option 2"* then builds the one you pick.
- **Changes:** *"add a --verbose flag to cli.py, with a test"*, *"the tests in tests/test_api.py fail, fix them"*.
  CodeMitra reads before it edits, runs your tests after every change and fixes what fails (up to 3 rounds, then it
  says honestly what still fails). A project without tests is called untested, never "done".
- **Bugs:** paste the error, or say what is wrong (*"2π gives the wrong result"*, *"it crashes when I press ="*).
  CodeMitra runs your tests; if none fails, it first writes one test that shows your bug (it must fail the way you
  said), then fixes the code until that test and all the others pass. The test stays, so the bug cannot come back
  unnoticed. Python projects with pytest; anything else is worked on the usual way.
- **Run it:** *"run it"*, *"open the app"* (or `/try`) starts your app the way it starts (main.py, app.py, a
  script named after the folder, `gui/…` or `html/app.py` one folder down, a Streamlit file, `npm run dev`,
  index.html; if there are several ways it asks once), watches it for a few seconds and says what happened; a
  window or server stays open for you. If it crashed, CodeMitra offers to fix it. A web page is also loaded in a
  headless browser: errors in the page, failed requests and a blank page are reported, with a screenshot (needs
  Playwright: `uv tool install --force --editable <codemitra folder> --with playwright`, then
  `playwright install chromium`). An error the app prints later (after a click) is shown with your next message,
  and CodeMitra offers to fix it.
- **Fix a failing command:** `/fix pytest -q` runs it; failing tests go through the same fix flow as a pasted
  error, anything else through the usual loop.
- **Plain commands:** *"undo that"* (`/undo`), *"undo everything"*, *"run the tests"* (`/test`), *"push it to
  github"* (`/push`), *"pull the latest"* (`/pull`) run at once, without the model.
- **Bigger work** (*"build a snake game with a web page"*, a pasted spec) is planned first: a short plan, then
  *"Should I start?"*; a **yes** starts it. Long builds run in small steps, each checked by a test; `/plan <task>`
  forces a plan, `/do <task>` approves the plan for you, `/run plan.md 4` builds a plan unattended for up to 4 hours.
- **Everyday help:** *"draft a mail to the team about …"*, *"make it shorter"*, *"summarise this: …"*, *"translate
  …"*, general questions get one quick answer. Mails use your name and signature from `~/.codemitra/me.md`.
- **"where did we stop?"** is answered at once from CodeMitra's records (last requests, plan progress, git).
- **Web:** *"look up the latest pygame version"* searches and cites what it found (the whole web while Kaggle
  runs; on the laptop Wikipedia, GitHub, arXiv, Hugging Face and the Ollama library).
- **Files outside the project:** *"read C:\notes\api.md"*: CodeMitra asks first, then only reads it (once per
  folder per session). Secret files (.env, keys, ~/.ssh, ~/.kaggle) are never read.

## Modes and keys
| Key | |
|---|---|
| **enter** / **shift+enter** | send / new line |
| **shift+tab** | ask before each change (default) → auto-edit → plan only (reads, changes nothing) |
| **esc** | stop the work; a message you lined up is sent next |
| typing while it works | goes into the box at the bottom, as always; **enter** lines it up as your next message, **↑** takes it back |
| **tab** | on the empty line: take the grey suggestion (enter sends it) |
| **esc** twice | clear the line; on the empty line: go back to an earlier message (`/rewind`) |
| **?** then enter | every key |
| **+** / **-** then enter | right after an answer: it went well / badly |
| **ctrl+o** | show the last folded output in full |
| **ctrl+c** twice | quit (or type `exit`) |

## Commands
| Command | What it does |
|---|---|
| `/help` | all commands and keys |
| `/model use <name>` · `/context 128k\|256k\|auto` | switch model or context size, live (until you pick one, each start takes the largest context that fits the free memory and says so) |
| `/free` | close programs to make RAM room for the model (you tick which) |
| `/undo` · `/undo all` | undo CodeMitra's last changes (all: every change this session) |
| `/rewind` | go back to just before one of your messages: its files, the conversation, or both |
| `/theme` | colours: phosphor, light (for a white terminal), contrast (colour-blind friendly) |
| `/test [cmd]` · `/diff` · `/review` | run the tests (the project you work on) · show the changes · a review of the diff |
| `/commit [msg]` · `/commit --generate` | commit what is staged (never pushes) · with a drafted message |
| `/try` | start your app the way it starts and watch it for errors (or say "run it", "open the app") |
| `/push` · `/pull` | your commits to GitHub / new ones from it (or say "push it to github"); push asks first, never forces, pull only fast-forwards |
| `/github` · `/github use <account>` | which GitHub account CodeMitra uses (checked with GitHub's MCP server); any account you are logged in to with `gh auth login` |
| `/good` · `/bad <why>` · `/rate 1-5` | how the last answer was, with a reason · the whole session |
| `/copy` | the last answer to the clipboard |
| `/kaggle start\|stop\|status` · `/kaggle use now\|when-needed\|never` | the free Kaggle GPU ([guide](KAGGLE.md)) |
| `/plan <task>` · `/do <task>` · `/run plan.md 4` | plan first / the same, approved for you / build a plan unattended |
| `! <command>` | run a shell command yourself |

In the terminal (not inside the chat): `codemitra update` (the newest release), `codemitra setup` (setup again),
`codemitra kaggle start|stop|status`,
`codemitra share --push` ([guide](SHARING.md)), `codemitra dashboard` (a local page with your sessions: what worked,
what failed), `codemitra score` (the measuring set: how good it is today, kept in `results/scores.jsonl`),
`codemitra --help` for everything. Every path a request can take, every tool and server:
[FLOWS_AND_TOOLS.md](../FLOWS_AND_TOOLS.md).

## Skills and MCP servers
A **skill** is a folder with a `SKILL.md`: a playbook (how to review a PR, set up FastAPI, ...) that CodeMitra opens
when your request matches. It is the same format Claude Code uses. A skill is only text: nothing in it is run.

| Command | What it does |
|---|---|
| `codemitra skills` | list them: this project's (`skills/`, `.codemitra/skills/`) and yours (`~/.codemitra/skills/`, every project) |
| `codemitra skills add <folder or git URL> [name]` | add to yours; a repo of skills adds all, or only `name`; `--project` adds to this project, `--replace` updates |
| `codemitra skills remove <name> [--project]` | remove one |
| `codemitra skills import claude` | copy your Claude Code skills (`~/.claude/skills`) |
| `/skills show <name>` | read one in the chat |

CodeMitra's instructions carry only a short list (one line per skill, the whole list about 230 tokens however many you
add); the model opens a skill with `use_skill` when it needs it.

An **MCP server** is a program with tools (git, GitHub, library docs, a database, ...). git, GitHub, context7 and
semgrep are built in. You call their tools with `/mcp call <server> <tool> {json}`, and CodeMitra's own commands
use GitHub's (`/github`, `/push`). The model is not given MCP tools: it never used them, and listing them cost
tokens on every call.

| Command | What it does |
|---|---|
| `codemitra mcp add <name> -- <command> [args]` | a server that runs on your machine, e.g. `codemitra mcp add time -- uvx mcp-server-time` |
| `codemitra mcp add <name> --url <https://...> [--header 'Authorization=Bearer ${TOKEN}']` | a server on the web; `--env K=V` for a command's environment |
| `codemitra mcp remove <name>` | remove one you added (`/mcp off <name>` turns a built-in off) |
| `codemitra mcp import [cursor\|vscode]` | copy servers from Claude Code (default), Cursor or VS Code |
| `/mcp` · `/mcp test <name>` · `/mcp tools <name>` | list them, start one, see its tools |

They go into `~/.codemitra/mcp.json` and start once straight away so you see they work. Every tool of a server you
add asks you first until you add `allow` patterns to its entry (for example `"allow": ["get_*", "list_*"]`).
`--project` writes the project's `.codemitra/mcp.json` instead: CodeMitra uses it only after `/mcp trust`, and refuses a
secret typed into it (write `${VAR}` and set VAR in your environment).

## Feedback, without extra work
Your **next message** tells CodeMitra how the last answer went, and it records that by itself: *"why don't you…"*,
*"did you do that?"*, a pasted error → it went wrong; *"thanks"*, *"works"*, a yes to its offer → it went right.
Anything else is not counted. **+** / **-** says it in one key; once in a while, after a change, a dim *"worked?"* line
reminds you (just keep typing to skip). At `exit` after a few turns: *"rate this session 1-5"* (any other key skips).
These are only candidates: CodeMitra learns from a signal after **you** review it. `codemitra improve --chat
--review` shows each new one (what you said, what it answered, any failed tools or tests around it) and you mark it
**learn** (a manner a rule can fix), **bug** (CodeMitra's code: fixed in code, never learned from) or **skip** (not a
real problem). `codemitra improve --chat` starts with that review, then runs one learning round on what you marked
learn; it never starts by itself. At `exit`, a dim line says how many signals wait for your review.

## Your notes
- `~/.codemitra/me.md`: your name, role, mail signature, tone, stack. Read every turn.
- `.codemitra/notes.md` in a project: facts about that project (how to run it, conventions). Read every turn there.

## What stays on your machine
Everything CodeMitra records stays in `~/.codemitra/` (sessions, traces for the dashboard, settings). Nothing is
uploaded, except: a once-a-day check for a new release (a plain request to GitHub; `codemitra update --check
never` stops it), web searches you ask for, MCP servers you use (git, GitHub, docs lookups; `/mcp` lists them), your
prompts and code while you use Kaggle ([guide](KAGGLE.md)), and sessions you choose to share ([guide](SHARING.md)).
