> **Archived 2026-12-10** (done or parked; see [ROADMAP](../ROADMAP.md) and [STATUS](../STATUS.md)).

# A fully local coding agent for 4B-9B models: research and brainstorm (2026-12-04)

**Question (user):** Codex, Claude Code, Gemini CLI, OpenCode and Hermes work well with frontier models and badly with
small local ones. How do we build one that works completely locally on 4B/9B, with no API cost, and improves itself
the way Harness² does?

**Status (2026-12-08):** layers 1-4 are largely built (D-094 to D-103): the stream guard and thinking cap with
carry-over, the fitted output cap, edits refused on a syntax error and no-op edits (`app/core/tools.py`), the failure
capsule, the last 5 outputs kept (`KEEP_OBS`, `app/core/engine_lc.py`), the fix flow (`app/core/solve_flow.py`) and
visible tests. Not built: llama.cpp (layer 0), the MoE trial, best-of-N (layer 5), settings and wording search
(layer 6) and training (layer 7). These are parked by the final plan at the top of [ROADMAP.md](../ROADMAP.md) (D-104).
The text below is the 2026-12-04 research.

**Sources studied** (clones in `references/`): Qwen Code main + 1.0 Preview ([QWEN_CODE_REFERENCE.md](../QWEN_CODE_REFERENCE.md)),
nanocoder, SWE-agent + mini-swe-agent (paper 2405.15793, SWE-smith 2504.21798), little-coder (current + the v0.0.2
paper code), Harness² (arXiv 2610.14224) and related self-improvers (DGM, SICA, ADAS, GEPA, Meta-Harness,
Live-SWE-agent), and a web survey of small-model agent results. Earlier: Gemini CLI, Mingbird, Aider
([HARNESS_RESEARCH.md](HARNESS_RESEARCH.md), [MINGBIRD_REFERENCE.md](../MINGBIRD_REFERENCE.md)).

---

## 1. What the evidence says (strongest first)

1. **The harness matters a lot on a 9B model, and the same 9B as ours has done far better.**
   - little-coder ran Qwen3.5-9B Q4 on Ollama, on an 8 GB laptop, through all 225 Aider Polyglot exercises:
     45.56% (2 runs; 52.9% on Python, 18/34 both runs). Stock Aider on the same model got 19.11%. Our Aider Python
     baseline (6/34) matches theirs.
   - **But that comparison is not like for like (verified in their code):** little-coder kept the real test files in
     the workspace and told the model "implement the solution and run the tests to verify"
     (`benchmarks/aider_polyglot.py` `_copy_exercise` drops only `.meta/`). Aider's official harness hides the tests.
     Our CodeMitra arm hides them too and makes the model write its own.
   - So the 9B solves about half of Python Polyglot **when it can run the real tests.** Our two worst numbers (own
     tests wrong 12/14, false done 7/9) come exactly from the setting where it can't.
2. **The model cannot be trusted to check itself.** 88.9% of errors in model-written tests are wrong expected values
   (arXiv 2510.26423). Patches overfit to the agent's own tests (2511.16858). Self-repair is limited by the model's
   feedback on its own code (2306.09896). Our 12/14 and 7/9 agree. **Real outside signal (tests, compiler, linter)
   is what makes a small model useful.**
3. **Tool design is worth about as much as a bigger model** (SWE-agent ablations, GPT-4 Turbo, SWE-bench Lite):
   - full ACI 18.0% vs shell-only 11.0%;
   - an edit that is **rejected when it breaks the syntax** +3.0;
   - a 100-line file window beat 30 lines (14.3) and the whole file (12.7);
   - search that lists files with match counts beat line-by-line search (18.0 vs 12.0);
   - keeping only the last 5 outputs beat the full history (+3.0).
   - Cascading failed edits caused 23.4% of failures; after one failed edit the success rate fell from 90% to 57%.
4. **Edit format:** at 7-14B, whole file or search/replace; never unified diff. Qwen2.5-Coder-7B: full file 57.1,
   search/replace 55.9, unified diff 33.2 (AdaEdit 2604.27296). Aider: Qwen2.5-Coder-32B whole 16.4% vs diff 8.0%.
5. **More attempts beat longer conversations.**
   - The retry with fresh context and the real test output was worth +8 points for little-coder (the only
     counterfactual it measured).
   - Sampling N answers and picking by tests: Qwen2.5-7B + S* beats Qwen2.5-32B by 10.7 points on LiveCodeBench
     (2502.14382).
   - Test-time scaling + a verifier added about 7 points on 8B SWE agents.
   - Failed runs cost far more than successes (SWE-Effi 2509.09853).
6. **Thinking must be capped.** Overthinking correlates with failure (2502.08235). little-coder caps thinking at
   2,048 tokens, then asks again with thinking off, keeping the last 2,000 chars of the thinking ("Good analysis. Now
   produce the final answer directly"). It fired 0.9 times per exercise. Qwen says Qwen3.5 needs ≥128K context to
   "preserve thinking"; we run 32K.
7. **Runtime bugs can look like model weakness.**
   - Ollama issue #14493 (open; local Ollama is 0.40.19) says its Go runner for Qwen 3.5 **silently ignores
     presence/repeat penalties** (Qwen's own fix for loops) and renders the wrong tool-call format.
   - little-coder lost about 20 points when an Ollama runner was replaced mid-run.
   - The same Qwen3-8B scored 7.6% or 0.7% on SWE-bench Verified in two harnesses.
   - "The deployment recipe is the unit of compatibility" (2610.34241).
8. **A fixed workflow can beat a free loop.** Agentless 48% vs OpenHands 34% vs SWE-agent 28% on the same Qwen3-32B
   (SWE-Effi). Shown at 32B, not yet at 9B.
9. **Bash-only minimal agents need a trained model.** mini-swe-agent: Qwen3-4B 4.0%, Qwen2.5-Coder-32B 9.0% with 48
   calls. The same 4B after training on 400K trajectories (mini-coder-4B): 26.8%.
10. **Fine-tuning works at 8B, but at datacenter scale.** Qwen3-8B goes from 7.6% to 39-43% on SWE-bench Verified
    after training on 14-18K trajectories from a stronger model, with full fine-tuning (SWE-Lego, SWE-Fuse). LoRA at 7B
    was "near-zero" (2607.17205). No consumer-GPU recipe with good results was found.
11. **Self-improving harnesses so far all used a frontier proposer.** Harness² used Opus as editor, DGM, SICA, ADAS and
    Meta-Harness all used frontier models; none used a small model as the editor. The one method with small-model
    evidence is **GEPA**: prompt evolution by reflection on traces, target Qwen3-8B, up to +20% over GRPO with up to
    35× fewer rollouts.
12. **4B is much weaker than 8-9B at multi-step tool use.** simonpcouch: three 4B-class models 0/10 vs an 8B 8/10 on
    a refactor; SWE-agent-type results agree.

## 2. What is realistic (the honest frame)

- **The model sets the ceiling; the harness decides how close we get.** At 9B: about half of small, well-defined
  exercises when real tests exist; much less on open-ended multi-file work (Qwen3.5-9B on Terminal-Bench 2.0: 9.2%).
- **A small model is a good worker with a strict foreman, not an architect.** It succeeds when the task is small, the
  check is outside the model (tests, compiler), feedback is short and exact, and it gets a few fresh attempts.
- **4B:** useful for chat, explanations and one-step edits; multi-step agent work needs 8-9B, or a fine-tuned 4B
  later.
- **Self-improvement:** the strongest local win is tuning settings and wording against real tests. A 9B rewriting its
  own harness code is unproven.

## 3. The design (brainstorm): "verified small steps"

**One idea runs through everything: the model writes, the harness checks, and only outside signals count.**

### Layer 0: runtime (a 2-hour experiment, possibly the biggest cheap win)
- R1. Run the quick set on **llama.cpp `llama-server`** with Qwen's official template next to Ollama. That checks
  whether presence_penalty really works (Ollama #14493), whether tool calls are formatted right, and whether thinking
  is closed properly between turns. If llama.cpp wins, CodeMitra supports both backends (OpenAI-compatible API).
- R2. `keep_alive=-1` during runs, check `num_ctx` before each run, and detect a runner restart (it ruins runs).
- R3. Later: **Qwen3.6-35B-A3B MoE on 8 GB VRAM**, with the experts in RAM and attention on the GPU (little-coder:
  78.67% Polyglot on an 8 GB laptop with 32 GB RAM). We have 24 GB RAM, so it is tight. Still zero API cost; worth one
  trial as a "big local" model for planning, hard repairs, or proposing harness changes.

### Layer 1: model calls
- Thinking: cap at about 2K tokens, **keep the partial thinking** when asking again without thinking (little-coder).
  We drop it today. A/B: thinking on every call (capped) vs our current "first call and after failure".
- Sampling A/B: our coding profile (presence 0) vs temperature 0.3 + presence 1.5, where the backend applies it.
- Output cap fitted to the room left in `num_ctx` (Q8).

### Layer 2: tools (the ACI, from SWE-agent, nanocoder, Qwen Code, little-coder)
- **Edit rejected if it adds a syntax or undefined-name error**: show before/after, "not applied, don't repeat the
  same edit" (SWE-agent +3.0). We write the edit and only warn today.
- **No-op edit error** (Q1); **edit miss returns the closest 1-2 candidates with the real text** and never applies a
  guess (nanocoder).
- **Write refused on an existing file** → use edit, with a ready template (little-coder; fired on 72% of Python
  exercises).
- **pytest failure capsule**: failing test, file:line, the assert diff, then re-run that one test alone (nanocoder;
  their version has no pytest parser, we'd write one).
- Read: about 100-line windows for large files (SWE-agent); search lists files with counts first.
- History: keep the last ~5 tool outputs, replace older ones with "[old output cleared]" (SWE-agent +3.0; Q11).
- Keep failed-format turns out of the history; retry ≤3 (SWE-agent).

### Layer 3: control
- **Two shapes:**
  - `solve` = fixed flow: read → write → check → real tests → repair ≤ N.
  - chat = free loop with guards.
- **A tight visible budget**: about 12 calls on try 1 and 8 on try 2, shown to the model ("N calls left").
  little-coder's passes took about 10 calls; failures never turned into passes late.
- **Retry with fresh context + the real failure output** (proven +8).
- Stuck stop with a report (built, C1-C5).
- Possibly remove some of our extra control: fresh rounds that wipe history after 3 failing test runs, and step-back
  notes. little-coder used none of this and did better. A/B them off.

### Layer 4: verification (the core of honest done)
- **Real tests first.** If the project has tests, the agent runs them, and done means they pass, re-run by the
  harness (F1).
- **No tests:** write them only from examples quoted in the task (anchors, E1). They must **fail before the change**
  (fail-first, Q10), the model never edits them after a failure (E3), and everything else is labelled "not verified".
- Done is decided by code from fresh tool results; the model's own text never counts (Q9, Goal-verifier rules).
- Pyright or pyflakes after each write (cheap outside signal).

### Layer 5: spend compute on attempts, not on long chats
- Instead of one 35-call conversation: **N short attempts (2-4) in fresh copies, keep the one that passes the real
  tests** (S*, test-time scaling). Unattended runs (overnight, `solve --plan`) suit this best; the chat stays
  single-attempt.

### Layer 6: self-improvement, Harness²-style but local

Our advantage over Harness²: we have ground truth (tests), so we can use an offline search with a train/held-out
split (as Meta-Harness, DGM and GEPA do) instead of Harness²'s blind per-task selector.

- **6a. Settings search, no model needed (cheapest, start here).**
  - What it searches: thinking cap, call budget, guard thresholds, sampling, flow switches (thinking per step, whole
    file vs edit, number of repairs).
  - How: random search or successive halving on a **train half of Polyglot Python (17)**, checked on the **held-out
    17** + the spec set.
- **6b. Wording search, GEPA-style, with the same 9B.**
  - Input: one failed trace at a time, condensed by code (error, last 3 calls, guard events).
  - The 9B proposes one scoped edit (a prompt sentence, a tool description, a skill note), or KEEP_BASE.
  - From Harness²: separate roles for procedure vs knowledge; "always-on prose is the expensive option"; a library of
    lessons, each backed by evidence.
  - Acceptance: a targeted probe (the 2-3 exercises that motivated it, must flip in 2 of 2 runs), then the train
    slice (no regressions, tokens ≤ +20%), held-out only weekly.
- **6c. The proposer question (needs your decision).**
  - The evidence is all frontier proposers.
  - Options:
    - (i) the 9B only (pure, unproven);
    - (ii) the local 35B-A3B MoE as proposer (still zero API cost, if it runs);
    - (iii) a frontier model diagnoses only, the local model writes the change, local tests decide (fits D-082).
- **Budget, honestly:**
  - Laptop overnight: about 3-5 probes + 1-2 acceptance runs per night.
  - Kaggle: about 6-8 candidates a week.
  - Expected yield: about one kept change a week.
- **Biggest risk:** noise. At 17 tasks and a 20-30% pass rate a single run moves ±1.8 tasks. We need paired probes,
  "flips 2 of 2", 3 runs before claiming anything (Qwen Code: pass@3 vs pass^3 differ by about 19 points).

### Layer 7: learning in the weights (later, only with data)
- Record each call in the exact prompt format the model saw (mini-swe-agent trajectories = training data); exit
  status per run.
- Keep only harness-verified passing runs, at most 3 per task (SWE-smith).
- Small LoRA on Kaggle to fix *behaviour* (format, stopping, no loops) rather than skill. Large skill gains need
  thousands of trajectories (mini-coder: 400K; SWE-Lego: 18K).
- A local teacher (35B-A3B) could generate them without API cost.

## 4. The benchmark has to say what it measures
- **Arm A, Aider protocol (tests hidden):** comparable to stock Aider (6/34). Measures working from a description.
- **Arm B, real-project protocol (tests visible, the agent runs them):** comparable to little-coder (18/34 Python).
  Measures what a user with tests gets.
- Report both, 2-3 runs each, pass@k and pass^k. Our quick set (running now) is arm A.

## 5. Suggested order (cheap and high-signal first; GPU time in brackets)
1. Finish the D-094 quick set (running) → what A-G changed.
2. **Arm B on the quick set** (~1 h): is CodeMitra near little-coder when tests are visible? If yes, our
   problem is verification, not the loop.
3. **R1 llama.cpp vs Ollama** on the quick set (~2 h): the runtime question.
4. Tier 1 batch (Q1-Q8) + Layer 2 tools (edit rejected on syntax errors, write guard, candidates, pytest capsule) +
   partial-thinking carry-over + the 12+8 budget, then the quick set A and B again.
5. Full 34 × 2 runs, both arms, vs Aider (Kaggle).
6. Layer 5 (N attempts) for unattended runs.
7. Layer 6a settings search overnight; then 6b once 6a shows the evaluator is stable.
8. Layer 7 only after months of records.

## 6. Decisions for you
1. Is arm B (tests visible) a fair headline for CodeMitra, next to arm A? (My view: yes, labelled; it matches real
   use on projects with tests.)
2. Try llama.cpp as a second backend? (Cheap; it could fix loops we blame on the model.)
3. Self-improvement proposer: 9B only, a local 35B-A3B, or a frontier diagnoser under D-082?
4. 4B: support it for chat and simple edits only, and say so?
