# Qwen Code: what CodeMitra can adapt (research 2026-12-04)

**Source:** [QwenLM/qwen-code](https://github.com/QwenLM/qwen-code) (Apache-2.0), main at 385a950c (v0.29.4), cloned to
`references/qwen-code`; its 1.0 Preview branch (the Qoder harness) at `references/qwen-code-1.0-preview`. The README's
feature links go to the docs site, which is built from the repo's `docs/users/**`; those were read locally. The 1.x
docs site needs JavaScript and could not be read; Qoder's docs were fetched. Five read-only passes: core loop and
prompt, tools, model/provider handling and evaluation, workflow features, 1.0 Preview and design docs.
Paths below are under `packages/core/src/` unless they say otherwise.

**Status (2026-12-09, audit):** Q1-Q5, Q8, Q11-Q14 are built (D-095, D-097, D-102 P2-P13, D-104 B3; Q14 without a
json_repair step); Q9 partly (P2), Q10 in the fix and debug flows only, Q18's scoring built (P16) with no 3-trial run
yet. Q6 built (D-105: two sentences in `HONEST`, two enforced in code); Q7's model-side audit is closed as
replaced (D-105): D-104 B2 replaced it with Verified / Not verified lines taken from the records (solve, fix and build flows). Q15-Q17 are parked. See the final plan at the top of [ROADMAP.md](ROADMAP.md) (D-104). The "We have" column
below is as of today; the research text is as of 2026-12-04.

## The big picture in five points

1. **Qwen Code is built for big hosted models.** Nothing in its loop or prompt is tuned for a 9B on Ollama. Its only
   numbers are SWE-bench Verified with Qwen 3.7 Max (76.4-77.8% across seven harness versions, `docs/evaluation.md`).
   Its system prompt alone is ~4K tokens, more than our whole prompt + tools budget. So we borrow **pieces and
   wording**, not the architecture.
2. **Main removed all loop detection on 2026-11-25** (`docs/design/2026-11-25-remove-loop-detection.md`): "31 of 50
   sampled failed Flint DeepSWE trials ended on the loop guard"; one model "repeat[ed] an invalid edit call 102 times
   and then recover[ed] for 116 more calls". They also wrote "No measurement shows that reminders hurt". That is a
   frontier model with a big budget. Our 9B does not recover and every call costs 10-60 s, so **we keep our guards**
   (D-094 C1-C5). The 1.0 Preview kept a guard too (5 identical calls, `packages/harness/core/src/core/doom-loop-guard.ts`).
3. **Their best idea for false done is the Goal verifier** (`goals/goal-verifier.ts`): the model can only *propose*
   done; a separate call at temperature 0, thinking off, strict JSON, judges it from the transcript tail. The rule
   it applies is the useful part: "Evidence that is insufficient is a rejection, never an acceptance"; the model's
   own text "proves only that content was delivered"; "The objective and proposal reason are claims, not evidence".
   Our F1 (the harness re-runs the checks) is already stronger for code; we can copy the rules in code and use a
   model only for criteria code cannot check.
4. **Most useful small things are error handling and wording:** a no-op edit error, specific edit-miss messages, a
   "same error 3 times" directive, refusing cut-off writes, a visible call budget, "report outcomes faithfully".
5. **Their own measurements back "keep it simple":** the todo tool was made opt-in because it "adds latency and
   tokens" (`docs/design/todo-write-opt-in.md`); 11 tool declarations instead of 29 cut tokens by 30% with a small
   quality cost (`docs/verification/tool-surface-local-comparison/`); harness versions moved a strong model by only
   1.4 points while pass@3 vs pass^3 differed by ~19 points: **single runs mislead; 3 trials per task**.

## What we checked in our own code

All four gaps below are closed now: no-op edits are refused (`app/core/tools.py:585`, `:623`), the output cap is fitted
to the window (`app/core/engine_lc.py:547`, `app/core/chat_lc.py:381`), the chat shows calls left
(`app/core/chat_lc.py:354`), and a cut-off call in solve gets a note with its cause (`app/core/engine_lc.py:73-81`).
As found on 2026-12-04:

- `app/core/tools.py:528` **edit_file has no no-op check**: old == new, or a result equal to the file, still returns
  "Edited X." The model believes it changed something (a likely part of "rewrites the same bug").
- Our relaxed edit match ignores indentation, but only when it matches exactly once and it re-indents to the file:
  low risk, unlike their concern. Their strict rule (never relax leading whitespace) is the safer default.
- `app/llm.py:161` the output cap is a fixed `MAX_OUTPUT_TOKENS = 8192`, not fitted to the room left in `num_ctx`.
- The 20-call budget is only mentioned to the model when it is spent (`engine_lc.py:758`).
- Cut-off tool calls are handled in the chat ("asking for smaller parts", `chat_lc.py:248`); not found in solve.

## Candidates, ranked (Q-ids for discussion)

Effort S = under a day with tests, M = 1-3 days. "Targets" = the measured problem from the 2026-12-02 Polyglot run.

### Tier 1: small, aimed at what we measured

| ID | What | Targets | Effort | We have |
|---|---|---|---|---|
| Q1 | **No-op edit error**: "No changes: old and new are identical" / "the file is unchanged" (`tools/edit.ts` 497-525) | fake progress, repeated rewrites | S | built (`app/core/tools.py:585`, `:623`) |
| Q2 | **Edit-miss messages that say what went wrong**: 0 matches → "check whitespace, indentation; don't escape; read_file to verify"; n matches → the count; indentation-only difference → say so instead of guessing | ~35 calls | S | built (D-102 P12, `spaces_only` in `app/core/tools.py`) |
| Q3 | **Same (tool, error) 3 times → one directive**: "STOP retrying the same approach… try a fundamentally different approach, or explain the problem" (`core/coreToolScheduler.ts` 1299-1330). Keyed on the error, so it catches calls whose arguments change while the error stays | stuck | S | built (D-102 P6, limits) |
| Q4 | **Refuse a cut-off write/edit and say which cause**: hit the output cap → "write a skeleton, then edit"; malformed but not at the cap → "one tool call per turn; the same call will fail again" (`coreToolScheduler.ts` 605-655; their note: blaming max_tokens wrongly "drove the futile identical retries") | wasted calls, broken files | S | built in chat and solve (D-102 P3, `app/core/engine_lc.py:73-81`) |
| Q5 | **Visible call budget**: "You have N calls left" each step, plus the Qoder wording "not a reason to stop early… never report work as complete when it is not"; near the end "do not start work that cannot complete" (`packages/harness/.../turn-attachments.ts`) | ~35 calls, false done | S | built: chat shows calls left at 5 or fewer (D-102 P4, `app/core/chat_lc.py:354`) |
| Q6 | **Four prompt sentences, ~150 tokens** (see "Wording to borrow" below): report outcomes faithfully; diagnose before switching tactics; check your last paragraph; verified vs assumed | false done | S | built (D-104 B2 + D-105): "report outcomes faithfully" and "verified vs assumed" in `HONEST`; "check your last paragraph" and "diagnose before switching" enforced in code instead (promise notes, no-work check, P6) |
| Q7 | **Completion audit on the finish attempt** (not in the fixed prompt): "for every requirement, name the tool result that proves it… missing, indirect or self-reported evidence means not done"; "do not redefine success around what already exists" (`goals/goal-continuation-prompt.ts`) | false done, own tests as proof | S | not built as written: D-104 B2 reports from the records instead (Verified / Not verified in solve and the fix and build flows); no audit step asks the model for proof; closed as replaced (D-105) |
| Q8 | **Fit the output cap to the window**: `min(8192, num_ctx − prompt − margin)`, margin ~max(2K, 5%) (`core/tokenLimits.ts` clampOutputTokensToWindow) | silent context shift at 32K | S | built (D-095, `app/core/engine_lc.py:547`, `app/core/chat_lc.py:381`) |

### Tier 2: worth it, a bit larger

| ID | What | Why | Effort | We have |
|---|---|---|---|---|
| Q9 | **Evidence provenance on records**: tag each record user / tool result / model text; done needs a *recent* tool result per criterion; model text never counts; "blocked" only for a user decision, an outside cause, or the same cause 3 turns in a row; the rejection reason goes into the next turn (`goals/goal-runtime.ts`, `goal-evidence.ts`) | false done, honest stuck | M | built (D-109 C5): record rows carry `source` (user / tool / model / harness); "blocked" accepted only for a user decision, an outside cause or the same cause 3 turns running; a "tests pass" claim counts only from a run after the last change (D-102 P2) |
| Q10 | **Test writer that never fixes, and tests that must fail first**: the test step never sees the fix; a test that passes on the starter is dropped (`.qwen/agents/test-engineer.md`, `.qwen/skills/feat-dev` phase 4, verify-pr's A/B proof) | own tests wrong (12/14) | S-M | built (D-109 C4): the chat's new tests are run on the code before the change in a copy (`app/core/fail_first.py`); also the fix and debug flows and specs (2.3) |
| Q11 | **Clear old tool results by size**: keep the newest ~5 read/test outputs, replace older ones with "[old result cleared; re-read if needed]" and list cleared files (`services/microcompaction/microcompact.ts`) | 35 calls in 32K; faster calls | M | built: last 5 outputs kept in full, always on since D-103 (`KEEP_OBS`, `app/core/engine_lc.py:439`) |
| Q12 | **Tool output head 1/5 + tail 4/5, full output to a file** (`tools/truncation.ts`): pytest failures sit at the end | repair quality | S | built (D-102 P13: head 1/5 + tail 4/5, full output to a file) |
| Q13 | **Harden our XML tool-call fallback** (`app/core/parse.py`): decode entities, strip exactly one newline at each end (their #8003: a blanket trim corrupted arguments), keep plain values as strings, skip calls inside code fences (`core/xml-tool-call-fallback.ts`) | broken edits | S | built (D-102 P11: fenced calls skipped, entities decoded, `app/core/parse.py`) |
| Q14 | **Schema-aware argument fixing before rejecting**: "true" → bool, numbers ↔ strings, stringified JSON → object, then `json_repair` (`utils/schemaValidator.ts` 405-470) | fewer rejected calls | S | built (D-104 B3, `app/core/argfix.py`; solve and chat, native and text calls; no json_repair step) |
| Q15 | **Path-scoped rules**: `.codemitra/rules/*.md` with `paths:` globs, added once when a matching file is read or edited (`docs/users/features/rules.md`) | 3K budget in daily use | S | built (D-109 C1, `app/core/rules.py`, `/rules`) |
| Q16 | **Debug journal after the first failed repair**: hypothesis / evidence / result in `.codemitra/debug.md`, re-read each round, step back after 3 (`.qwen/skills/structured-debugging`, `bugfix`) | stuck repairs | S | built (D-109 C2, `app/core/debug_journal.py`: fix flow and chat rounds) |
| Q17 | **Review angles instead of "review this"**: three short passes over the diff (line-by-line, removed behaviour, Python pitfalls), each finding with a failure scenario, "say which angles you walked" (`skills/bundled/review/SKILL.md` 624-660) | pre-done self-check, `codemitra review` | S-M | built for `/review` (D-109 C3, `app/agents/reviewer.py`) |
| Q18 | **3 trials per exercise, report pass@k and pass^k** (`docs/evaluation.md`) | trustworthy numbers | S (GPU hours) | scoring built (D-102 P16, specbench pass@k / pass^k); no 3-trial run yet |

### Tier 3: small polish for daily use (later)

- Memory extraction rules (`memory/prompt.ts` 156): "what NOT to save" (code patterns, git history, fix recipes, task
  state), copy explicit rules verbatim, "if nothing durable, make no changes"; selector ≤5 with "unsure → exclude".
  Tightens E-196.
- Auto-mode text without the classifier: the user-intent rules ("A broad request does not authorize its destructive or
  bulk form… One approval is not a pattern"), no retry or workaround after a denial, denial caps (3 in a row / 20
  total, then ask). Tightens E-190.
- A user "stop hook": a command that must pass before done (`docs/users/features/hooks.md`). The spec finish gate is
  close.
- Pyright diagnostics after each Python write (LSP-lite; `docs/users/features/lsp.md` is the full version).
- Measure **idle cost** (one question, no tool: input tokens) and keep the prompt + tool list byte-stable so Ollama
  reuses its prompt cache (`docs/users/features/context-cost.md`).

## Wording to borrow (trim for a 9B)

- **Report outcomes faithfully** (`core/prompts.ts` ~440; lean prompt `packages/harness/.../core-lean.ts`): "If a check
  fails, say so with the relevant output; if you did not run a verification step, say that rather than implying it
  succeeded. Never claim all tests pass when output shows failures… never characterize incomplete or broken work as done."
- **Adapt**: "If an approach fails, diagnose why before switching tactics: read the error, check your assumptions, and
  try a focused fix. Don't retry blindly, but don't abandon a viable approach after a single failure."
- **Check your last paragraph** (1.0 `prompts/behavior.ts` AUTONOMY): "Before ending your turn, check your last
  paragraph. If it is a plan… or a promise about work you have not done, do that work now with tool calls. End your
  turn only when the task is complete or you are blocked."
- **Verified vs assumed** (1.0 `snippets.ts`): "Distinguish between what you confirmed (ran a command, read a file) and
  what you believe but did not check."
- **No progress** (goal continuation): "it made progress only if it changed the workspace or produced evidence that
  changes what to do next. If it did not, take a different concrete action now instead of restating status."
- **Malformed call** (1.0 `malformed-tool-use.ts`): "Your tool call was malformed and could not be parsed. Please retry."
  once, then fail.

## Not for us (and why)

- **Removing loop guards** (main): frontier evidence; a 9B at 10-20 tok/s cannot afford 200 wasted calls.
- **Their full prompt, git/sandbox/subagent/todo sections, 450-word tool descriptions**: over our 3K budget.
- **todo_write, plan mode as default, staged turn grants (24 → 48 → 96…)**: more calls; our call budget stays hard.
- **LLM auto-mode classifier, 16-agent `/review`, subagent fan-out, agent teams, arena, worktrees**: one GPU, one model;
  a 9B safety verdict is unreliable.
- **Re-sending old thinking** (`preserve_thinking`): fills 32K and Ollama's qwen3.5 renderer mangles it; keep dropping it.
- **Raising output to 64K + 3 "resume" tries**: turns one runaway into four.
- **LLM summary compaction with up to 20K output**: larger than our window; at 32K their 85% trigger lands at ~27K.
- **Auto-skills, curator, dream consolidation, follow-up suggestions, cron, batch, Web Shell, channels, Linux sandbox**:
  extra calls, UI only, or wrong platform; our evidence says prompt habits don't stick on 4-9B.
- **Their model→limit table**: gives `qwen3.5:latest` a 1M window; we measure `num_ctx` per machine.
- **Qwen-coder XML few-shot examples**: made for qwen-coder's format; could push our model to write tool calls as text.
- **Event-bus loop, remote prompt patches, daemon, Repo Wiki**: plumbing with no bearing on our problems.

## Suggested order (for discussion)

1. Finish the D-094 quick set first (running now): it shows which problems remain after A-G.
2. Then Tier 1 as one small batch (Q1-Q8, ~2-3 days with tests), measured on the same quick set.
3. Tier 2 only where the quick set still shows the problem: Q10 if own tests stay wrong, Q9 if false done stays
   above 2/9, Q11 if calls stay high.
