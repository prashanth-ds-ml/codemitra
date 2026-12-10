> **Archived 2026-12-10** (done or parked; see [ROADMAP](../ROADMAP.md) and [STATUS](../STATUS.md)).

# Harness research: why the Polyglot run was slow, and what other harnesses do (2026-12-03)

Plan that follows from it: [ROADMAP.md](../ROADMAP.md) "Harness fixes (D-094)". Errors: E-200, E-201, E-202.

## 1. Root cause, measured (14 exercises, 493 model calls, 2026-12-02/03 runs)

Source: `../.polyglot-work-codemitra/codemitra-*/.codemitra/traces/try*.jsonl` (per-call `prompt_s`, `gen_s`,
`load_s`, thinking text) and CodeMitra's own `tests/` run against each exercise's `.meta/example.py`.

| Where the time went | Hours | Share |
|---|---|---|
| Generating tokens (24.5 tok/s, 19% of the model on the CPU at 32K) | 4.74 | 97% |
| Prompt reading (Ollama's cache works) | 0.09 | 2% |
| Model loads | 0.04 | 1% |
| Tools and tests | ~0 | — |

- 418K output tokens, ~290K of them thinking (Aider: 272K for all 34 exercises).
- **13 calls hit the 8192 cap, all pure thinking with no answer, all a verbatim repeated paragraph** = 1.22 h, 25% of
  model time (E-200). Context was small (2K-17K tokens), so length is not the cause. Most followed a failing test or
  re-reading its own test file. CodeMitra calls at `temperature 0.2`; Ollama's stored qwen3.5 settings are
  `temperature 1, top_p 0.95, top_k 20, presence_penalty 1.5`. Aider (temperature 0) hit the cap 6 times in 34.
- **12 of 14 self-written test sets fail against the reference solution** (E-201): connect, food-chain, grep all fail;
  forth 19/22, book-store 9/10, bowling 9/12; only beer-song and bottle-song are right. The instructions do not fix
  the interface (food-chain's stub is `recite(start_verse, end_verse)`, nothing says list or string); the model guessed,
  then bent correct code to its wrong tests. This also explains false done 7/9.
- ~35 model calls per exercise vs Aider's 1-2; no stop when stuck: forth and go-counting burned the 3600 s cap (E-202).
- Checked and fine: every call used qwen3.5:latest (9.7B); thinking is sent back within the current task and dropped at
  the next user message (`parse.for_model`), as Qwen's template expects.

## 2. What other harnesses do (six research passes, 2026-12-03)

Labels: [V] read in source / model card / paper; [I] inference.

### Google Gemini CLI (`packages/core/src/services/loopDetectionService.ts`, `core/client.ts`)
- [V] Content loop detector while streaming: last 5000 chars, a 50-char window hashed at every offset; a loop = one
  chunk seen 10 times with average gap <= 250 chars and <= 5 distinct texts between them; resets on code fences, lists,
  tables, headings. It checks content only, not thoughts.
- [V] Tool-call loop: SHA-256 of `name:args`, last 25 calls, a cycle of length 1-5 repeated 5 times.
- [V] First detection: abort the stream, inject "Potential loop detected... take a step back..."; second: stop the turn.
  `MAX_TURNS=100`. An LLM loop judge after 30 turns (extra calls; not for a 9B).
- [V] Main model at temperature 1, top_p 0.95, top_k 64. Edit matcher: exact, whitespace-trimmed, token regex,
  fuzzy (Levenshtein 0.1), then one LLM fixer. Tool output over 40K chars: first 20% + last 80% + file pointer.
- [V] No programmatic done check; prompt only ("Validation is the only path to finality").

### Qwen (Qwen3.5-9B card, Qwen Code, Qwen-Agent)
- [V] Qwen3.5-9B "Best Practices": thinking, precise coding = `temperature 0.6, top_p 0.95, top_k 20, min_p 0,
  presence_penalty 0, repetition_penalty 1.0`; thinking, general = temperature 1.0 + presence_penalty 1.5. Qwen3 card:
  "DO NOT use greedy decoding, as it can lead to performance degradation and endless repetitions."
- [V] Ollama 0.40 forwards presence_penalty to llama-server, but `repeat_last_n` defaults to 64 tokens, so it cannot
  see a repeated paragraph.
- [V] Thinking budget recipe (qwen.readthedocs.io quickstart): stop at the budget, append "Considering the limited time
  by the user, I have to give the solution based on the thinking directly now.\n</think>\n\n", let it continue.
- [V] Qwen-Agent `MAX_LLM_CALL_PER_RUN = 20`. Qwen Code doom-loop guard: 5 identical consecutive tool calls -> ask the
  user; hook example: remind at 3, end at 6. Qwen Code removed its content loop detector (PR #18418, evidence from big
  models; [I] still worth it for a 9B that burns 8192 tokens per loop).
- [V] Chat template keeps thinking only after the last user message (CodeMitra already does this).

### DeepSeek (V3.1/V3.2/V4 reports, API docs, R1 card)
- [V] No public coding harness. API loop: call, append the full assistant message incl. reasoning, run tools, repeat;
  reasoning kept within a task, dropped at a new user message.
- [V] R1: "temperature within 0.5-0.7 (0.6 recommended) to prevent endless repetitions".
- [V] V3.1 example agent: two tools (bash, str_replace_editor), one call per turn, never modifies tests; ends with a
  compile check. The agent does not write test suites.
- [V] V3.2 search agent: at 80% context, "discard-all" earlier tool history scored 67.6 vs summary 60.2 vs none 51.4.

### LangChain / LangGraph / deepagents (installed langchain 1.4.2, langgraph 1.2.12)
- [V] Not used yet and useful: `ToolCallLimitMiddleware(tool_name=..., run_limit=..., exit_behavior=...)`,
  `langgraph.types.interrupt()` / `HumanInTheLoopMiddleware` (hand-off), `StateGraph` with `add_conditional_edges`
  for a fixed flow, `response_format` for typed results.
- [V] `references/mistral-cookbook-langgraph-code-assistant`: generate -> deterministic code check -> regenerate,
  `max_iterations = 3`. [V] `references/how_to_fix_your_context`: context quarantine, pass state fields, not history.
- Avoid for a 9B [V/I]: LLMToolSelector (an extra call per turn), deepagents (thousands of prompt tokens, subagents),
  TodoList (skip under ~3 steps), ToolRetry for test failures, LLM critique nodes.

### Harness² (`references/harness2`, arXiv 2610.14224, Google Research)
- [V] Propose-Probe-Compose per task, no ground truth: k base runs, 2k proposer sessions, probes, k composers; a blind
  selector; per-domain library + EXPERIENCE.md lessons. Cost 4k executions + 3k improver sessions per task; improver
  = Claude Opus. Gains up to +11.5 points; tool calls did not fall.
- [V] Effective edits were code, not prose: a hook preventing exit before a deliverable exists, a plugin warning after
  N calls without an artifact, a script that reopens and checks outputs, "one bounded fallback and a stop condition;
  never prescribe blind repetition". Editors prefer skill > script > hook > always-on prose.
- [V] Honesty rules: cite the trajectory moment, KEEP_BASE allowed, `confounded` when one rollout is the only evidence,
  at most one lesson per task, re-verify reused lessons.
- [I] Full method unaffordable on one laptop GPU (k=1 on 14 exercises ~56 executions, 15-55 h). A lite version after
  the fixes: 2 base runs + 1 candidate + 1 probe overnight, Claude as improver.

### Small-model evidence
- [V] Fixed pipelines beat free loops at this size: Agentless (localize, repair, validate) 32.0% SWE-bench Lite;
  SWE-smith 7B 15.2% vs 32B 40.2% Verified; Aider: "whole" is the easiest edit format; Mingbird: "small models can't
  self-debug", the harness runs the tests.
- [V] Model-written tests: 80-91% of failing LLM tests had a wrong oracle (arXiv 2510.26423); oracles copy actual
  rather than intended behaviour (2410.21136); generators that "fix" failing tests lock in bugs (2412.14137).
  AlphaCodium test anchors (fix the code, not the test; 19% -> 44%); CodeT dual agreement (47.0% -> 65.8%).
- [V] "Wait, Wait, Wait... Why Do Reasoning Models Loop?" (arXiv 2512.12895): all open reasoning models loop at low
  temperature, smaller ones more; higher temperature reduces it.
- [V] Budgets in practice: Aider 2 tries; mini-swe-agent step_limit 250 for SWE-bench; Mingbird 200 iterations +
  anti-loop ladder at 2 repeats + delivery self-check.

## 3. Sources
- Qwen3.5-9B card https://huggingface.co/Qwen/Qwen3.5-9B · Qwen3-8B card https://huggingface.co/Qwen/Qwen3-8B ·
  https://qwen.readthedocs.io · ollama/ollama#14493
- https://github.com/google-gemini/gemini-cli (paths above) · https://github.com/QwenLM/qwen-code ·
  https://github.com/QwenLM/Qwen-Agent
- https://api-docs.deepseek.com/guides/thinking_mode · https://arxiv.org/abs/2512.02556 ·
  https://huggingface.co/deepseek-ai/DeepSeek-R1
- https://arxiv.org/abs/2407.01489 (Agentless) · https://arxiv.org/abs/2504.21798 (SWE-smith) ·
  https://arxiv.org/abs/2401.08500 (AlphaCodium) · https://arxiv.org/abs/2207.10397 (CodeT) ·
  https://arxiv.org/abs/2510.26423 · https://arxiv.org/abs/2410.21136 · https://arxiv.org/abs/2412.14137 ·
  https://arxiv.org/abs/2512.12895 · https://github.com/SWE-agent/mini-swe-agent
- `references/harness2`, https://arxiv.org/abs/2610.14224 · `references/mistral-cookbook-langgraph-code-assistant` ·
  `references/how_to_fix_your_context` · `references/Mingbird-agent` · `references/aider-v0.86.2`
