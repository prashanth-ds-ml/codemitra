# Scope: CodeMitra

**v2 agreed:** 2026-11-05 (goal reframed, D-017) · **v1:** 2026-10-24, kept in [archive/SCOPE-v1-2026-10-24.md](archive/SCOPE-v1-2026-10-24.md) ·
**Starting code:** [prashanth-ds-ml/local-codex](https://github.com/prashanth-ds-ml/local-codex)

## The goal
A proper coding assistant for my own projects that runs on my local models: I chat with it in the terminal and it reads,
edits and tests code (like Claude Code, but built for small models). CodeMitra's thinking, planning and building all run on
local models (D-025); for bigger features it writes its own plan and builds it unattended on my GPU while I do other
work. Claude Code is only the fallback when CodeMitra is stuck. The aim is to build more and more complex features locally
and spend far fewer Claude subscription tokens. Practice and test projects live in a separate repo, `codemitra-playground`
(D-027).
Later, CodeMitra's own work becomes the data for a personal coding model fine-tuned to what I build.

## Why a new agent
Today's coding agents (Claude Code, Codex, OpenCode, Aider, Deep Agents) connect to Ollama, but they are built for
frontier models: a large fixed prompt (measured 2026-10-26 with clean configs: 2.7K-12.2K tokens; reports with user
plugins and MCP servers cite 20-33K), many tools, strict tool-call formats and no retry on a malformed call. On a small
model on a laptop GPU they break. Small models also struggle to design a complex system, so CodeMitra plans in small tested
steps, uses the 9B with thinking on for planning, and climbs a difficulty ladder of practice projects to find (and push)
its limit.

## The questions
1. Given a feature split into small tested tasks, how many does a local model finish unattended?
2. How far up the playground ladder (snake game -> portfolio site -> API + database -> AI app -> full system) can CodeMitra
   go with local models only, and what share of my real tasks can I hand it?
3. Does CodeMitra get better with use (lessons, Harness² tuning, later a fine-tune)?

The answers are published either way.

## How it works
**Everyday work:** run `codemitra` in a project and ask in plain words ("add a test for X", "why does Y fail?"). It finds
the code, shows each diff, asks before edits and commands, and runs the tests.

**Bigger features:**
1. **Plan (CodeMitra, local 9B with thinking).** I describe a feature. CodeMitra writes a plan: design, then small tasks, each with the files,
   the expected behaviour and the test that proves it is done.
2. **Build (CodeMitra, unattended).** CodeMitra works through the tasks on a feature branch, one commit per task. It uses its own
   tools plus MCP tools (Serena for code navigation, Context7 for library docs). A task is done only when its test passes.
3. **Stuck → needs help.** A task that keeps failing gets a short brief (failing output, `file:line`, what was tried) and
   CodeMitra moves on.
4. **Report.** When I come back: done, failed, diffs, time.
5. **Review (me; Claude Code only as fallback).** I check the diffs; stuck tasks I split for CodeMitra or hand to
   Claude Code.
6. **Lessons.** Review comments and failure analysis become lessons in CodeMitra's skills file, kept only if they make more tuning tasks pass.
7. **Data.** Every run is saved with who wrote each part, for the fine-tune later.

## In scope
| Part | What it is |
|---|---|
| Benchmark | Single tasks (planted bugs, small features) on the demo service + a public-benchmark slice, and **feature tasks** (a plan + tests) from the demo service and my own projects; visible and hidden tests; tuning and held-out halves |
| Baselines | Stock agents on the same model, context and machine (M0) |
| `codemitra solve` | One task: prompt + tools under ~3K tokens, 5 built-in tools, tolerant tool-call parsing, fresh rounds, rollback |
| Terminal assistant | `codemitra`: chat in the terminal, diffs shown and approved, slash commands, resumable sessions; reuses local-codex's terminal app (D-023) |
| Plan + runner | Plan format CodeMitra writes (`/plan`, local); `codemitra run` works through it unattended on a branch, with a RAM guard and a report |
| MCP | General MCP client (stdio + HTTP, standard `mcpServers` config, approvals for write tools) in M2 with Git, Context7, AWS Documentation; tool registry + Serena, GitHub, SQLite/Postgres, Docker, AWS, Research Desk server and an ops sandbox in M4 (D-028) |
| Model settings | Context 32K / 64K / 128K (with Ollama KV-cache `q8_0`), thinking off / on with a budget; picked by measurement |
| Harness² tuning | Per-model prompt and skill tuning on the tuning half, reported on the held-out half |
| Review + lessons | Batch review by me (Claude Code only as fallback); lessons capped at ~1K tokens, kept only if they help |
| Meter | Share of tasks and features done fully locally, Claude tokens spent on fallbacks, local tokens, wall time; GPU Wh as a side note |
| Playground | Separate repo `codemitra-playground`: a ladder of practice projects (level 07 = ops sandbox for MCP), each with a plan and tests; AI apps there may call OpenRouter / NVIDIA APIs at runtime (D-026, D-027) |
| Training log + fine-tune | CodeMitra-only passing runs + licensed public data → QLoRA fine-tune of the small model, kept only if it wins on held-out tasks |

## Training data rules (D-022)
- Only CodeMitra's own passing code and steps, plus public coding data with a clear licence. **No Claude fixes or responses.**
- A task description written by Claude is kept as the input only; the model trains on CodeMitra's code and steps.
- Every run records who wrote each part (CodeMitra, Claude, me). A task Claude fixed is left out.
- OpenRouter / NVIDIA model outputs (from the playground apps) are not training data.
- `.env` files, keys and personal data are scrubbed before anything is saved for training.
- Fine-tune only after a few hundred passing runs, and keep it only if it beats base model + lessons on held-out tasks.

## Kill rule
- M0: if stock agents already pass most tasks on the small model, the best one becomes the engine behind CodeMitra's
  terminal app, plan runner, review and lessons.
- M4: if CodeMitra's loop does not clearly beat stock agents, same.

## Ideas to test (D-011)
New ideas land here first, with a one-line impact guess. They move into PLAN.md only after we agree.
- **I-4 deepseek-harness as a baseline agent** (custom OpenAI-compatible routes). Impact: one more data point; developer
  preview, setup may cost time.
- **I-5 Bigger mixture-of-experts model overnight** (partly on CPU, 8 GB GPU + 24 GB RAM). Impact: may handle harder
  tasks; slow and RAM-tight. Test after the baselines.
- **I-6 Dashboard: sessions, tools, self-improvement, training data** ([DASHBOARD_PLAN.md](archive/DASHBOARD_PLAN.md)).
  Impact: shows whether CodeMitra really improves and starts saving full traces for the fine-tune (PLAN M1 "every run
  saved"); central never-delete store + 6 small steps, static page auto-rebuilt, no new dependency. Built
  2026-11-07 (D-041), in PLAN.md.
- **I-7 Session gains: write in parts, check before run, /good /bad, adaptive thinking**
  ([SESSION_GAINS_PLAN.md](archive/SESSION_GAINS_PLAN.md)). Impact: fewer broken long writes (E-044) and start crashes
  (run_command 19/20 failed), your judgment as a signal, faster 9B steps. Planned 2026-11-07; built (PLAN items 1-5; append_file, crash hint, /good /bad, prompt timing), adaptive thinking as the solve think policy (D-094 B4).
- **I-8 One explore sub-agent** (same model, one at a time, its own small context; returns a short summary). No
  parallel or second-model sub-agents on this machine: Ollama runs one request at a time and the 9B + 4B do not fit
  together. Only after I-7's prompt-processing measure shows re-reading the history is cheap (Ollama keeps one
  prompt cache, so a sub-agent call makes the main chat re-process its history). Test: a playground level with vs
  without; kept only if faster or more tests pass. Agreed as the order 2026-11-07.
- **I-9 Handoff report + "start fresh" pop-up** ([HANDOFF_VAULT_PLAN.md](archive/HANDOFF_VAULT_PLAN.md)). Impact: no
  more summaries of summaries; a long session continues in a clean, small context from a fact-based report.
- **I-10 Obsidian vault as the center of CodeMitra's memory and context** (same plan, D-043). Impact: projects,
  sessions, compaction summaries, handoffs, plans and lessons in one linked vault (`MitraVault`), with recall /
  remember tools; `.codemitra/` is hidden from Obsidian today. Code stays in the projects. Plan agreed, build pending go.
- **I-11 Tools that fix what we saw** (2026-11-07): `check_code` (lint before run: most of run_command's 19/20
  failures were undefined names / unbound locals), `run_tests(path / -k)`, `start_program` / `stop_program`,
  `setup_env` (uv venv), `http_request` (localhost), `sql` (project SQLite), `screenshot` (Playwright + qwen3.5
  vision); tool sets by project type (bigtool idea: core always, game / web / db sets on demand) and BM25 for
  `mcp_find` (keyword today; no embeddings: a second model would push the 9B out of memory). In PLAN "Next up".
  (2026-12-06, D-101: `mcp_find` / `mcp_call` removed, never used; MCP tools reach the model by trigger later.)
- **I-12 CodeMitra plans and builds games, sites, DB designs and web apps by itself** (2026-11-07): `/plan` with a test
  per task, red-then-green plan check, unattended runner, one ladder level per kind (new DB-design level) with
  hidden tests, overnight self-improvement on them; real projects of a kind only after its level passes. Honest
  limit: bigger web apps will finish only partly at first ("needs help" briefs). In PLAN "Next up".
- **I-13 Experience recall** (2026-11-07): for a task like one solved before (tests passed or 👍, not corrected), a
  short "how it was solved" note goes into the prompt; learning from examples without training, via the vault.
  Impact: better first attempts on repeat kinds of work; costs prompt tokens. See SELF_IMPROVEMENT.md section 9.
- **I-14 Data from other users (a friend first)** (brainstorm 2026-11-07): his CodeMitra records locally as yours does;
  `codemitra share-data` exports a file (he picks projects and dates, secrets scrubbed again, summary shown first);
  `codemitra import-data` puts it in your store under `data/runs/<contributor>/`; dashboard filter by contributor.
  Explicit opt-in, incl. whether it may be used for training (his code is in the traces). No automatic sync for
  now (needs a server and breaks "nothing leaves the machine"). Item 0 helps: version + machine on every turn.
- **I-15 Shared knowledge base** (brainstorm 2026-11-07): a git repo of general lessons (benchmark-passed rules,
  Windows/tooling know-how, plan templates per kind, generalized recall notes; never code, paths or project facts),
  pulled into `MitraVault/CodeMitra/shared/` and read by `recall`; new entries as pull requests you review and that
  must pass the benchmark (same gate as the harness), undo per rule. After the vault (B) and a few proven rules.
- **I-16 Overnight mode: PRD → running app on localhost, unattended** ([OVERNIGHT_MODE.md](archive/OVERNIGHT_MODE.md),
  brainstorm 2026-11-07): `/prd`, full access inside the project only (branch, commit per task, project venv, no push,
  kill switch), keep-awake, models decided by an A/B of two nights (A: 9B only; B: 9B plans + 4B builds; both at
  256K, D-048; memory checked before you leave), deploy + health check, morning report; 3-4 h ≈ 120-200 model steps = a small-to-medium
  project. Completes M3 / the C block.
- **I-17 Models per role** and **I-18 the missing pieces** (reviewer, clarifying questions, decision notes, runtime
  logs, project docs, review-and-merge, energy per night), together as **phases and roles**
  ([PHASES_AND_ROLES.md](archive/PHASES_AND_ROLES.md), 2026-11-08): one loop moving through planner → tester → builder →
  debugger → reviewer → deployer → reporter, each with its own prompt, tools, MCP servers and model; tests read-only to
  the builder; new tools `inspect`, `diff`, `app_logs`; filesystem MCP off. Model shortlist to screen: mimo-v2.6:9b,
  ornith-1.5:9b / 35b, deepseek-r1:14b (tev1 only as a possible router later; granite4.2, qwen2.5-coder, llama3.1
  skipped).
- **I-19 Pipelines with LangGraph + bigtool** ([PIPELINES.md](archive/PIPELINES.md), plan 2026-11-08): the outer pipeline
  (build-from-PRD, fix, review, improve, experiment) as LangGraph graphs with code-decided edges, SQLite checkpoints
  (resume a night after a crash) and an approval interrupt; CodeMitra's inner tool loop kept as a node; bigtool registry
  with BM25 retrieval (no embeddings) for MCP tools and later tool sets. Decided by experiment 12.
- **I-20 Experiments registry + dashboard section** ([EXPERIMENTS.md](archive/EXPERIMENTS.md), plan 2026-11-08): one result
  file per experiment run (question, setup, numbers, verdict, decision), written by `codemitra night`, a new
  `codemitra judge`, the screen and level runs; an Experiments section with comparisons and "what chose this default".

- **I-21 `/free`: make room for the model — BUILT 2026-11-10 (D-059)** (user, 2026-11-10; RAM was 3.7 GB free, mimo 128K needs ~5.2 GB):
  shows need vs free, a tick list of programs (grouped, never-close list and CodeMitra's own terminal excluded, biggest
  pre-ticked by `fit.pick_to_close`), closes the ticked ones politely (like ✕; force only on a second yes), offers
  to unload other Ollama models and the smaller options, then re-checks. Offered at start (⚠/✗), before `/run`,
  in `/doctor`. Builds on `app/fit.py`. Impact: every session while RAM is tight; small. Waiting: name + when.
- **I-22 Magnitude inference engine trial — DROPPED 2026-11-10 (user: "we can leave about magnitude")** (user asked 2026-11-10; magnitude.dev, Apache 2.0, Windows native,
  RTX 5050 supported, OpenAI-compatible API on :10100, claims ~2x Ollama decode): same model (qwen3.5:4b) on both
  with `bench/model_screen.py`: tok/s, prompt speed, native tool calls. Gaps: no mimo-v2.6 / deepseek-r1 in its
  catalog, tool calling and thinking undocumented, 9B Q4 (8.4 GB) > 8 GB VRAM. If faster with working tools: an
  optional second provider, Ollama stays. Install (`irm .../install.ps1 | iex`) needs the user's go. The other
  Magnitude (browser-agent, vision UI tests) needs a 72B vision model or Claude: no fit; Playwright stays (M4).
- **I-23 Kaggle GPU as a remote Ollama — BUILT 2026-11-10 (D-060)** (user): ~30 GPU h/week, 2x T4 16 GB, 12 h sessions; mimo at 256K fully on GPU there. First experiment: the same brick-breaker plan on the laptop (128K) vs Kaggle T4 (256K) vs a bigger model on both T4s; speed, tasks passed, hidden judge.
- **I-24 Modal as a second free GPU — CHOSEN for a later phase (user 2026-11-10, D-063)** (research 2026-11-10): $30/month credits refill (~180 T4 h), started
  from code, serves a port itself (no tunnel), official Ollama example. Lightning AI possible (one-time
  credits). Colab free: no (its FAQ bans bypassing the notebook UI and remote proxies); HF ZeroGPU: no.
- **I-25 Kaggle AI credits: a Kaggle Community Benchmark of CodeMitra's coding tasks** (research 2026-11-10):
  the credits are $10/day ($100/month) of Kaggle Benchmarks Model Proxy spend for frontier models
  (Claude, Gemini, DeepSeek, ...), meant for benchmarks. Legit use: publish CodeMitra's tasks as a benchmark and
  score frontier vs small open models, with an LLM judge. NOT as CodeMitra's chat backend (scoped to benchmark
  development; risky for the account).
- **I-26 A Claude Code-style screen: the input box and status line stay on screen while CodeMitra works** (user,
  2026-11-11: "the bottom lines disappear when we start a discussion"). Today the box exists only while CodeMitra waits
  (prompt_toolkit), the answer streams through Rich; v0.6.4 adds a working footer (machine + speed) instead. The
  real thing = one prompt_toolkit application for the whole session, output drawn above it, type-ahead visible.
  Several days; risks menus, esc to stop, paste folding and Windows quirks. Impact score before it is planned.

- **I-27 Keep passing tests passing ("test anchors", AlphaCodium paper 2024)** (brainstorm 2026-11-11): before a
  fix, note which tests pass; a fix that breaks one of them is rolled back, never accepted. Candidate for step 5 (the
  small-change path: no false "done"). Cost: one test run per fix. A harness switch, so `codemitra improve` can A/B it.
- **I-28 Restate the task in bullets before coding** (AlphaCodium "problem reflection"): goal, inputs, outputs,
  rules, edge cases as bullets, then code. One cheap call at the start of the change / plan phase; the paper's main
  failure is the model ignoring small details. Candidate for step 5, judged on the `small` score. A harness switch.
- **I-29 A fresh round starts from the best attempt, not the last** (AlphaCodium "closest output" base): when solve
  starts a fresh round, roll back to the state with the most tests passing. Candidate for step 5. A harness switch.
- **I-30 Tests first: generating tests is easier than code** (AlphaCodium's key observation): supports the
  tester / builder split (B5); I-27 protects against a wrong model-written test. Their negative results also back the
  small fix prompt: adding the run trace, the last K failed tries or the last diff gave no gain (keep it out).
- **I-31 Prove self-improvement with a learning curve** (user, 2026-11-15: "how we can show its self improving,
  without that i feel their is no value"). Today: harness v0, no rule ever kept; every gain so far came from code
  fixes. Claim to prove: same model and weights, no stronger model's help, more *held-out* practice tasks solved
  after learning from its own runs, beyond the noise, and the gain gone when the learning is removed. How: 52+
  held-out tasks x 2-3 repeats, paired per task (margin ~+-8 points, was +-32 on 9); generations gen0 -> learn on the
  learn split -> gen1 ... (3-4); a frozen control arm; an ablation; every run kept in `results/learning_curve.jsonl`
  and a README chart. Lever: verified lessons memory (ReMe-style, a lesson kept only if a re-run with it passes),
  then best-of-N with tests as judge, later RFT LoRA. Cost ~1-1.5 Kaggle h per generation. Exit rule: no gain after 4
  generations -> say so publicly, move to fine-tuning. Until a gain: README says "built to improve itself; measured
  gain so far: none yet". Impact: high (the project's main claim). Waiting for the user's go.
- **I-32 Task records with verified outcomes** (user, 2026-11-16: "we need to have proper way to record a task ...
  how we are going to verify"). A task = one request until done or dropped (follow-ups on the same files / thread
  join it; `/new`, another project, `/done`, `/bad`, 24 h idle end it; shown as `task 3 · "..." · 4 turns`,
  correctable with `/task new|same`). Kinds: change (existing project), new from scratch, question, run/setup.
  Labels from the strongest evidence: ✓ by you (`/done`, `/good`); ✓ by checks (tests that existed BEFORE, or the
  plan's "Done when" checks agreed BEFORE coding, pass, and you did not undo or rewrite >=50% of its lines within a
  day: `user_edit`); ✗ failed (`/bad`, tests failing at the end, stopped, undone / rewritten, asked again);
  ? unverified (never counted as success); "kept, unchecked" shown apart. Model-written tests after the code are
  weak evidence only. From scratch: "Done when" checks written and shown before any code (D-065). Validation before
  any number is public: unit tests per rule; practice tasks through the chat with hidden tests (target 0 false
  "verified"); 50 real tasks hand-labelled by the user and Claude (target >= 90% agreement). Headline split by kind;
  real use describes, the fixed practice set (I-31) proves improvement. ~1-2 days. Impact: high (needed by I-33 and
  I-31).
- **I-33 Usage report: tasks, tokens, time, cost** (user, 2026-11-16). `codemitra stats` + a dashboard section +
  a generated README block from `results/`: tasks verified / failed / unverified (I-32), local vs Kaggle (GPU hours),
  tokens in/out, median and total time, cost per verified task vs a paid API at typical tokens (labelled estimate),
  local electricity as watts x time (estimate, never claimed as measured), by version. No "time saved" claim (not
  measurable) unless tasks are timed by hand. Data already logged per turn (tokens_in/out, seconds, backend, outcome,
  verdict, tests_passed, user_edit). ~0.5 day after I-32. Impact: medium-high (evidence for friends and posts).
- **I-34 Guided Kaggle setup with a live checklist** — BUILT 2026-11-17 as v0.8.8 (E-139/F-131); the chat answering setup questions from the guide is still an idea. (user, 2026-11-17, after issue #13: "we have to guide the users
  directly in codemitra"; "if any of the steps are already completed we need to show or tell they are completed").
  One checklist, every step checked live, done ones shown as done (✓ + what was found), the first open one guided:
  1 account (named from the key), 2 API key (where), 3 phone verified = notebook internet (probe: a tiny CPU-only
  notebook that only curls, ~1 min, no GPU hours; remembered once it passes), 4 GPU hours left, 5 a GPU run that
  reached ready. Shown by `codemitra setup`, `kaggle setup` (also when a key exists: today that path skips the phone
  note, likely saran's case), `kaggle status`, `/kaggle`. Open step → say what to do, offer to open the page, wait
  for "done", check again, continue; still failing → Kaggle may need time. A `/kaggle start` that hits no internet
  runs the same guide. Later: the chat answers setup questions from docs/guide + the live checklist. Unproven: the
  CPU-only probe (push with no accelerator + internet on). ~0.5 day + tests. Impact: high (every new user hits it).
- **I-35 Replay set from real failures** (2026-11-17): a failed task (I-32) becomes a frozen case (snapshot + request + check); every version re-runs them: fixed since, broke again, tokens and time per case. One plan with I-31, I-32, I-33: [SELF_IMPROVEMENT.md §15](archive/SELF_IMPROVEMENT.md) (evidence → learning → proof, with tokens and time in every level). Waiting for the user's go.
- **I-36 Document skills: Excel, PDF, Word** (user, 2026-11-17: "lets add excel, pdf, doc making skill to
  codemitra"). Today none of the three exist: the 23 skills in `skills/` are coding playbooks; `pdf-ingestion` only
  reads PDFs, `markdown` only writes .md; `~/.codemitra/skills` is empty. Also: `skills/` is not in the wheel and is
  found only when the workspace has a `skills/` folder, so in a user's own project CodeMitra sees no repo skills.
  What: three short SKILL.md (`xlsx`, `pdf`, `docx`) for a 4-9B model: step by step, one library each (openpyxl,
  reportlab, python-docx), one small example script, and a last step that opens the produced file and checks it
  (sheet names + cell values, page count + text via pypdf, paragraphs + headings). Libraries go in with `pip
  install`, which E-128 already runs as the project's Python (or a new `.venv`). Claude's own skills: `skills import
  claude` does not find them (they sit in `~/.claude/skills/synced/<id>/<name>`, three levels down; import looks two
  down) and they do not fit: written for Claude (8-10K chars each, docx uses Node docx-js, xlsx needs LibreOffice for
  formula recalculation); Apache-2.0, so ideas can be borrowed with attribution, but ours are written fresh. Ship:
  as built-in skills (bundled, or copied to `~/.codemitra/skills` by setup), else nobody outside this repo sees them.
  Prompt cost: one index line each, but the index is capped at 800 chars and already ends in "… N more" with 23
  skills, so these three must be listed first or matched by request. Test: 3 practice tasks per format through the
  chat with a hidden check that opens the file; unit tests for the bundling. ~1 day. Impact: medium (a common
  non-coding ask from friends; first skills that make files, not code). Waiting for the user's go.
- **I-38 Embedded C** (a friend of the user, 2026-11-18: "if it can do embedded C it has real potential to sell").
  Today: no C checks (run_tests / has_tests / check_code are Python-only), no gcc on the laptop, never measured. Idea:
  a 1-2 h probe (5 host-testable tasks: ring buffer, CRC16, debounce, UART frame parser, GPIO driver on mock
  registers; hidden Unity-style tests with gcc + cppcheck; qwen3.5:9b, 3 tries), and a language-neutral finish gate in
  Stage 2 (spec checks are commands: make test, ceedling, cppcheck). PARKED for discussion (user, 2026-11-18).
- **I-39 Hybrid benchmark: a personal layer to improve, a public layer to show** (user, 2026-11-24 brainstorm: "hybrid";
  "i want to market it and make my work visible"). Personal layer (the keep/drop exam of Stage 5): the Stage 3 spec
  items plus tasks generated from the user's own repos (break a working function, hide its tests, CodeMitra finds and
  fixes it; SWE-smith idea): fresh every round, unseen by the model, fixed learn / held-out split. Public layer (once
  per release, for posts): Aider Polyglot, Python part first, run as stock Aider + qwen3.5 9B and CodeMitra + the same
  9B, which also closes PLAN M0 "baseline runs" and kill check 1 (D-003: a stock-agent win is published too); later a
  small SWE-bench Lite subset on Kaggle (needs Docker on Linux). Report pass rate and false "done" rate side by side.
  Keep rule: a change must help the personal held-out set and not drop the public score. Other candidates noted:
  EvalPlus (stronger hidden tests; likely in the training data), LiveCodeBench (problems after the cutoff; self-repair
  track), SWT-bench / TestGenEval (agent-written tests), public agent trajectories (mine the step before a false
  finish). To check before any run: current version, license, how it runs on Windows / Kaggle. Impact: high
  (visibility + an exam that cannot be memorised). **Status 2026-11-26:**
  - Public layer: the stock Aider arm ran (6/34). The CodeMitra arm is built (`bench/polyglot.py --arm codemitra`, `bench/configs/codemitra-polyglot.toml`) but not run yet.
  - Personal layer: built (`bench/personal.py make|run|report`). The first round on trip gave 2 tasks, but it ran with the E-184 bytecode-cache bug (same-size bugs dropped as "not caught"); to be made again (EVALS).
- **I-37 Spec-driven development** (user, 2026-11-17: features, their test cases and must-haves written down, and counted: "how many features, how many tasks"). Plan: [SPEC_DRIVEN.md](archive/SPEC_DRIVEN.md). S0 first: the D-065 planner and step runner are reached only by `/plan` since v0.7.0 (0 uses in real logs); a bigger build in the default chat gets a chat-text plan and "yes" starts the free-form change phase (E-125/E-126's path). Then a spec layer (features, acceptance criteria with checks, stable IDs), linked task records (replaces the separate I-32 estimate, §15 Phase 1), `codemitra status`, reading Spec Kit / Kiro files, measured with §15. ~5-7 days. Impact: high (small models do best on one feature, one task, its checks). Built as ROADMAP Stage 2 (S0, S1, S2, S4); S3-S6 parked.
- **I-40 One behaviour contract for the chat and the solve loop** (user, 2026-11-30, after a live chat on the
  installed 0.8.9: 5 practice problems "solved, 0 errors, all tests passed", but only problem 1 had a test; it asked
  questions after "yes"; small talk and emojis). The contract: (1) evidence before claims: "passed" only when a test
  covers the changed file; (2) coding work in the chat goes through the strict path (planner, checks, finish gate);
  (3) multi-step work becomes a plan with a tracker built from the records, never counts the model makes up; (4) act,
  don't ask, once a plan is agreed; (5) short, plain, engineer tone; (6) say limits up front (RAM, no tests, unsure).
  Much of it exists since Stage 2 (2.1 planner routing, 2.6 evidence report, 1.5 claim verdicts); the plan is to
  measure the baseline on a fixed chat scenario (the 12-problem practice file) first, then close the gaps one at a
  time, each measured. Design note: [ONE_AGENT.md](archive/ONE_AGENT.md) (one agent, two modes; no phases; todo list from the records; MCP tools direct). The coverage gap (a changed code file no test imports counts as tested) is a bug in the
  baseline too: `chat._test_after_change` and `evidence.not_checked`. Waiting for the user's go.
- **I-41 Context size from free memory** (built 2026-12-06, E-221) (2026-12-05, from the calculator session's 25-48 min turns at 128K split
  GPU+CPU). At start, pick the largest context whose fit is "ok" and say it in one line; a `/context` choice is kept
  and only warned about. First fix `fit.estimate`: 192K is estimated above the 256K measurement (interpolate between
  measured points). Impact: fewer CPU-spill turns. Built (E-221); the D-095 run it waited for was deferred by D-103.
- **I-42 Kaggle start: stage timings, then a cache** (2026-12-05; timings built 2026-12-06, E-222: `~/.codemitra/kaggle-starts.jsonl`; the cache waits for a few real starts and the user's go). Every start downloads Ollama (1.5 GB), the whole
  model, SearXNG and cloudflared, and keeps no timings. First record each stage's seconds; then keep Ollama + the model
  in a private Kaggle Dataset attached to the notebook; SearXNG only when web search is on. Impact: minutes per start.
- **I-43 Intents from data** (2026-12-05): count past prompts by intent (review, explain, refactor, setup, commit,
  continue, ...) before adding any more fixed paths; one is added only when the logs show it often. Today's paths:
  [FLOWS_AND_TOOLS.md](FLOWS_AND_TOOLS.md).
- **I-44 MCP tools by trigger, or no role MCP at all** (2026-12-06, after D-101). **Role MCP removed (E-216);** the trigger half stays an idea. `roles.MCP` / `chat.allowed_mcp`
  and `/role`'s "MCP servers" wording do nothing now. Either remove them, or build ROADMAP 4.1's second half (a
  server's 2-4 tools shown to the model only when a trigger or the spec needs them), kept only if the score rises.

## Later (not milestones)
Data pack, CodeMitra as an MCP server, debug-brief experiment, escalation ladder,
`codemitra doctor`, usage audit.

## Out of scope
Client or company offer (for now), web chat UI, IDE plugin (maybe after v1.0), API key for a frontier model inside CodeMitra, PDF app, email writing, project scaffolding, web agent.

## Honest limits
- Small models are weak at designing complex systems; local planning is the riskiest part. Expect about half the
  planned tasks done at first, and lower rungs of the ladder before higher ones.
- Long context helps small models less than it seems (they lose the middle); thinking costs time (8K thinking tokens
  ≈ 1.5 min per step on the 4B, ≈ 7 min on the 9B).
- RAM: the 9B realistically runs only when the laptop is idle (overnight).
- Projects with few tests get less out of CodeMitra: the test is the safety net.
- A fine-tune may not beat base model + good harness; the held-out test decides.
- Our own benchmark will be questioned: publish every config and include a public-benchmark slice.

## Where ideas come from
| Source | What we take |
|---|---|
| local-codex | Fix-loop shape, safe `execute()`, change sets with before/after, `.env` blocking |
| deepseek-harness (used) | `str_replace` editor; read-before-edit with stale-file check; repeat-tool reminder; bounded model retry; fresh rounds with a bounded handoff (`tool-ralph`); spill full output to a file + head/tail; AGENTS.md byte budget; stable prefix for KV-cache reuse; "what the model sees" docs per feature; record/replay and fault-injection test servers |
| deepseek-harness (skipped) | Plan mode (needs a human each time), auto-review (experimental, costs tokens), summarizing compaction (an extra model call; fresh rounds do the job), agent teams, worktrees (a temp copy is enough), Windows ACL sandbox (reference for E-003 only) |
| Harness² (used) | Tuning / held-out split; one-change-at-a-time tuning kept only if more tasks pass; procedure vs knowledge split (INV/DOM); preflight before runs; run completion marker + config fingerprint; infra failures kept apart from agent failures; trajectories saved for failure analysis; tuning loop run in WSL in M4 (Codex executor pointed at local Ollama) |
| Harness² (skipped) | Blind selector (our tests decide), full budget ledger (overkill at our scale) |
| Serena, Context7 (MCP) | Code navigation by symbol and up-to-date library docs, so the small model reads less and guesses less |
| Uber Debug Assist | Collect evidence with code before the first model call (the "needs help" brief) |
| LangChain Deep Agents | Filesystem offload, summarization and subagent middleware, with our own short prompts |
| langgraph-bigtool | Tool registry: retrieve the tool, don't list them all |
