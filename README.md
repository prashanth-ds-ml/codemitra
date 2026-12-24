# CodeMitra

**A coding assistant in your terminal that runs on small local models.** You chat with it in your project folder; it
reads your code, changes files (asking first), runs your tests and fixes what fails. It runs on your own GPU through
[Ollama](https://ollama.com), or on a free Kaggle GPU when your laptop is too small. No API key, no subscription.

> **Version 1.0.1.** It works for everyday tasks on 4-9B models, within the [limits](#limitations) below. Please try it
> and tell me what breaks. Already have it? `codemitra update`. (Until v0.7 it was called Mitra: see [Upgrading from Mitra](docs/guide/SETUP.md#upgrading-from-mitra).)

## Set up (one command, ~15 minutes)

You need **git** and **16 GB RAM** (an 8 GB GPU helps; without one, the free Kaggle GPU does the work).

**Windows** (PowerShell):
```
git clone https://github.com/prashanth-ds-ml/codemitra.git
cd codemitra
powershell -ExecutionPolicy Bypass -File setup.ps1
```

**macOS / Linux**:
```
git clone https://github.com/prashanth-ds-ml/codemitra.git
cd codemitra
sh setup.sh
```

The setup installs what is missing and asks before each step: uv (Python tools), CodeMitra itself, Ollama, the model
that fits your machine, the free Kaggle GPU, your name for mails, and sharing. Run it again any time: it only does
what is still missing.

**Kaggle needs two things only you can do** on its website (2 minutes, the setup opens the page): make a free
account, and verify your phone (Kaggle requires it for GPUs). The setup then takes the token and does the rest.

## Use it

```
cd ~/my-project
codemitra
```
Then just type, for example:
- *"what does this project do?"*
- *"add a --verbose flag to cli.py, with a test"*
- *"the tests in tests/test_api.py fail, fix them"*, or paste an error: it reproduces the bug as a test, then fixes it
- *"run it"*: starts your app and watches it for errors
- *"push it to github"*, *"undo that"*: done at once, no model call
- *"draft a mail to my team saying the release moves to Friday"*

CodeMitra shows a plan or asks before it changes files (**shift+tab** switches to auto-edit). In a git project, plans
and fixes work on their own branch, and you choose to keep, squash or drop the result. **esc** stops it, **ctrl+c** twice
quits. After an answer, press **+** or **-** to say how it went. Everything: [docs/guide/USING.md](docs/guide/USING.md).

## Feedback

Your next message already tells CodeMitra how the last answer went ("why don't you…", a pasted error = wrong;
"thanks", "works" = right), so feedback costs you nothing. To help more:
- **Share your sessions** so I can see where it goes wrong: `codemitra share --push` (light and scrubbed,
  with a preview first; [docs/guide/SHARING.md](docs/guide/SHARING.md)).
- **Tell me** in a [feedback issue](https://github.com/prashanth-ds-ml/codemitra/issues/new?template=feedback.yml)
  (2 minutes) or a [bug report](https://github.com/prashanth-ds-ml/codemitra/issues/new?template=bug.yml).

## Results

CodeMitra is measured on its own spec benchmark: 23 small tasks (7 features on 3 real projects, 16 one-file tasks).
It builds each task alone, unattended, and **hidden tests it never sees decide pass or fail**. Each task ran 3 times,
in two setups (its two self-checks before "done" off and on).

| | Self-checks off | Self-checks on (default today: off) |
|---|---|---|
| Builds passed (pass@1) | **0.49** (34 of 69) | **0.51** (35 of 69) |
| 95% interval (tasks resampled) | 0.32-0.65 | 0.33-0.67 |
| Task passed at least once in 3 (pass@3) | 0.65 | 0.70 |
| Task passed all 3 times (pass^3) | 0.30 | 0.35 |
| False "done" (said done, hidden tests fail) | 10 of 41 claims (0.24) | 10 of 43 claims (0.23) |
| Median time · tokens per build | 3.0 min · 74K | 3.1 min · 64K |

- **Model:** qwen3.5 9B (`qwen3.5:latest`, Q4_K_M) through Ollama, 256K context.
- **Hardware:** the model ran on a free Kaggle T4 GPU; CodeMitra and the tests ran on a laptop (RTX 5050, 8 GB).
- **Code:** commits a296aa7 to 3204737 (2026-12-16/17), before 1.0; the 1.0 releases are not measured yet. Raw rows: `results/specbench/20261216-142226.jsonl` (off)
  and `results/specbench/20261216-151007.jsonl` (on).
- **The two setups are within noise** (one build apart; better on 5 tasks, worse on 4).
- **These are the tasks the harness was tuned on (a dev set), not a held-out test.** One task turned out to be unfair
  (it asks less than its hidden test checks); it accounts for 6 of the 20 false "done" claims. Details and every other
  run, including the ones that went badly: [docs/EVALS.md](docs/EVALS.md).

Reproduce (from a clone with the dev install; the scratch folder is a copy of your CodeMitra config, with Ollama or a
Kaggle remote set up in it; one setup is about 4.5 hours on a Kaggle T4; run it again with `CODEMITRA_LOOP_EXTRAS=1`
for the other column):
```
CODEMITRA_LOOP_EXTRAS=0 python -m bench.specbench run --home <scratch folder> --repeats 3
python -m bench.report_g1 results/specbench/<run A>.jsonl results/specbench/<run B>.jsonl
```

## Limitations

- **It finishes about half of its own benchmark tasks** with a 9B model. Expect to check its work.
- **It still says "done" when it is not, about 1 time in 4** (E-201 is open). It checks its work with tests, but the
  tests it writes itself can be wrong. Your own tests are the best guard.
- **It is slow on a laptop:** about 8-30 tokens a second. The free Kaggle GPU helps, within Kaggle's weekly hours.
- **Small and medium projects only.** It is not built for large codebases.
- **With an 8 GB GPU (or none)** the setup picks the smaller 4B model. The numbers above are for the 9B; the 4B was
  not benchmarked.
- **The margin is wide:** 23 tasks x 3 repeats cannot show small differences.
- **Spreadsheet edit tasks were weak** in the results above (0 of 6 on three of them): unattended builds had no tool to
  run a script. They have one now; whether it helps is not measured yet.

Problems with setup, Ollama, memory or a missing model: [troubleshooting](docs/guide/SETUP.md#troubleshooting) and
[Kaggle problems](docs/guide/KAGGLE.md#problems).

## Guides
| | |
|---|---|
| [Setup in detail](docs/guide/SETUP.md) | what the setup does, doing it by hand, updating, removing, troubleshooting |
| [Using CodeMitra](docs/guide/USING.md) | how it handles a request, commands, keys, modes, what stays on your machine |
| [How it works](docs/FLOWS_AND_TOOLS.md) | every path a request takes, the fixed flows and loops, the tools, the MCP servers |
| [The workflows](docs/WORKFLOWS.md) | the 5 workflows (Chat, Change, Fix, Run, Commands) and the 4 parts they share |
| [The free Kaggle GPU](docs/guide/KAGGLE.md) | account, token, hours, how it switches, privacy |
| [Sharing sessions](docs/guide/SHARING.md) | what is shared and what never is, access, the exit question |

## Why

Coding agents like Claude Code, Codex and OpenCode can talk to local models, but they are built for frontier models:
many tools, strict tool-call formats and a large fixed prompt (2.7K-12.2K tokens before reading any code;
[measured](docs/EVALS.md)). On a 4-9B model they often break. CodeMitra is built the other way round: a small prompt,
few tools, tolerant parsing, and every change checked by your tests. It records every run on your machine so you
can review what happened. Learning from those records is something you start by hand, and it has not yet been
shown to make it better.

> On an 8 GB consumer GPU, how much everyday coding work can a small model do when the agent is built for it?

**Built on [LangChain](https://docs.langchain.com/oss/python/langchain/overview) and
[LangGraph](https://docs.langchain.com/oss/python/langgraph/overview).** The loop is LangChain's `create_agent`, and
community-tested middleware handles step limits, retries, clearing old tool output and summarizing a full context.
CodeMitra adds only what no component does, as its own middleware: a finish gate that accepts "done" only when the
checks pass, handling for tool calls a small model writes as text, a loop guard, and full local records
([how](docs/archive/MIGRATION_LANGCHAIN.md)).

Built in public: the rest of [docs/](docs/) is the build log ([status](docs/STATUS.md),
[decisions](docs/DECISIONS.md), [changelog](CHANGELOG.md)). Starts from
[local-codex](https://github.com/prashanth-ds-ml/local-codex); ideas from deepseek-harness, Google Research
Harness², Uber's Debug Assist, LangChain Deep Agents and langgraph-bigtool ([SCOPE](docs/SCOPE.md)). MIT licence.
