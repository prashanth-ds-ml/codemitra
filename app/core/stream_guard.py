"""D-094 step 1 (E-200): stop a model call while it streams, when its thinking or answer repeats itself (B1) or its
thinking runs past a budget (B2), instead of letting it run to the 8192-token output cap.

In the Polyglot run 13 calls thought until the cap, each one paragraph repeated word for word (1.22 h, 25% of model
time). Normal thinking there: median ~100 tokens, 99th percentile ~3,400. The detector is guards.RepetitionDetector
(Gemini CLI's content-loop rule); closing the stream makes Ollama stop generating.

Two ways in:
- `GuardCallback`: a LangChain callback for a model called through a handler we do not drive (the solve engine's
  create_agent). It raises LoopAbort from on_llm_new_token (raise_error=True), which ends the stream.
- `guard_chunks`: a generator around `.stream()` chunks (the chat drives its own stream).

What happens after an abort (B3) is the caller's: re-ask once with thinking off and ANSWER_NOW_NOTE.
"""
from __future__ import annotations

from typing import Any, Iterable, Iterator

from langchain_core.callbacks import BaseCallbackHandler

# B2: tokens of thinking in one call (one streamed chunk ~ one token). D-095: 4000 -> 2048, little-coder's cap on the
# same qwen3.5 9B (Aider Polyglot 45.6%); what was thought so far goes into the re-ask (CARRY_NOTE), so less is lost.
THINK_BUDGET_TOKENS = 2048
CARRY_CHARS = 2000  # the end of the cut-off thinking kept for the re-ask (little-coder: the last 2000 characters)

# B3: Qwen's thinking-budget recipe ends the thinking and asks for the answer; with Ollama's chat API the closest is a
# second call with thinking off and this note.
ANSWER_NOW_NOTE = (
    "[CodeMitra: your reasoning {why}, so it was stopped. Do not think it through again. Act now: make the one tool "
    "call that moves the task forward, based on what you already know.]"
)


# D-095 (little-coder v0.0.2 providers.py): after a budget stop, the thinking so far is handed back as the model's
# own words, then it is told to answer from it, instead of starting from nothing.
CARRY_NOTE = "Here is my analysis so far:\n{thinking}"
CARRY_ANSWER = ("[CodeMitra: good analysis. Now act on it directly, with no more deliberation: make the one tool call "
                "that moves the task forward.]")


class LoopAbort(Exception):
    """A call stopped by the guard: why = "repetition" | "budget"; part = "thinking" | "answer". `thinking` is the
    end of what was thought before the stop (for a budget stop only: a repeated paragraph is not worth keeping)."""

    def __init__(self, why: str, part: str, tokens: int, detail: str = "", thinking: str = ""):
        super().__init__(f"{part} {why} after {tokens} tokens{': ' + detail if detail else ''}")
        self.why, self.part, self.tokens, self.detail = why, part, tokens, detail
        self.thinking = thinking if why == "budget" else ""

    def note(self) -> str:
        said = "started repeating itself" if self.why == "repetition" else "ran too long"
        return ANSWER_NOW_NOTE.format(why=said)

    def retry_messages(self) -> list:
        """The messages to add for the re-ask: with thinking to carry, it as the model's own analysis plus "act on
        it"; otherwise the answer-now note."""
        from langchain_core.messages import AIMessage, HumanMessage
        if self.thinking.strip():
            return [AIMessage(content=CARRY_NOTE.format(thinking=self.thinking.strip())),
                    HumanMessage(content=CARRY_ANSWER)]
        return [HumanMessage(content=self.note())]


def chunk_parts(chunk: Any) -> tuple[str, str]:
    """(thinking, answer text) of one streamed chunk: an AIMessageChunk or a ChatGenerationChunk."""
    msg = getattr(chunk, "message", chunk)
    extra = getattr(msg, "additional_kwargs", None) or {}
    thinking = extra.get("reasoning_content") or ""
    content = getattr(msg, "content", "")
    return (thinking if isinstance(thinking, str) else ""), (content if isinstance(content, str) else "")


class StreamGuard:
    """Per call: one detector for thinking, one for the answer, and the thinking budget."""

    def __init__(self, budget: int | None = THINK_BUDGET_TOKENS, detect: bool = True):
        from app.core.guards import RepetitionDetector
        self.budget = budget
        self.detect = detect
        self.thinking = RepetitionDetector()
        self.answer = RepetitionDetector()
        self.think_tokens = 0
        self.tokens = 0
        self.think_tail = ""  # the last CARRY_CHARS of thinking, for the re-ask

    def feed(self, thinking: str, content: str) -> None:
        if thinking or content:
            self.tokens += 1
        if thinking:
            self.think_tokens += 1
            self.think_tail = (self.think_tail + thinking)[-CARRY_CHARS:]
            if self.detect and self.thinking.feed(thinking):
                raise LoopAbort("repetition", "thinking", self.think_tokens, self.thinking.detail)
            if self.budget and self.think_tokens > self.budget:
                raise LoopAbort("budget", "thinking", self.think_tokens, thinking=self.think_tail)
        if content and self.detect and self.answer.feed(content):
            raise LoopAbort("repetition", "answer", self.tokens, self.answer.detail)


class GuardCallback(BaseCallbackHandler):
    """Feeds every streamed chunk to a StreamGuard; the LoopAbort it raises ends the model call."""
    raise_error = True

    def __init__(self, guard: StreamGuard):
        super().__init__()
        self.guard = guard

    def on_llm_new_token(self, token: str, *, chunk: Any = None, **kwargs: Any) -> None:
        if chunk is not None:
            self.guard.feed(*chunk_parts(chunk))
        elif token:
            self.guard.feed("", token)


def guard_chunks(chunks: Iterable, guard: StreamGuard) -> Iterator:
    """Pass chunks through; raise LoopAbort (and close the stream, so Ollama stops) when the guard trips."""
    try:
        for c in chunks:
            guard.feed(*chunk_parts(c))
            yield c
    finally:
        close = getattr(chunks, "close", None)
        if callable(close):
            close()


def with_guard(model: Any, guard: StreamGuard, *, thinking: bool | None = None,
               num_predict: int | None = None) -> Any:
    """A copy of a ChatOllama-like model that streams through `guard`; `thinking` overrides its reasoning setting,
    `num_predict` its output cap (D-095: fitted to the room left in the context). Models without these fields (test
    doubles, wrappers) come back unchanged."""
    fields = getattr(type(model), "model_fields", {})
    if "callbacks" not in fields or not (model.callbacks is None or isinstance(model.callbacks, list)):
        return model
    update: dict = {"callbacks": [*(model.callbacks or []), GuardCallback(guard)]}
    if thinking is not None and "reasoning" in fields:
        update["reasoning"] = thinking
    if num_predict is not None and "num_predict" in fields:
        update["num_predict"] = num_predict
    return model.model_copy(update=update)


MIN_OUTPUT_TOKENS = 1024


def fitted_output(prompt_tokens: int, num_ctx: int, cap: int | None) -> int | None:
    """D-095 (Qwen Code's clampOutputTokensToWindow): an output cap that keeps prompt + answer inside num_ctx, with a
    margin of max(1024, 5%) for the token estimate; never below MIN_OUTPUT_TOKENS. None = keep the model's own cap
    (it already fits, or there is none to lower). Without this, ~24K of prompt (old output is cleared only at 75% of a
    32K window) plus an 8192-token answer ran past the window, and Ollama silently drops the start (L-001)."""
    if not cap or not num_ctx:
        return None
    room = num_ctx - prompt_tokens - max(1024, num_ctx // 20)
    fitted = max(MIN_OUTPUT_TOKENS, min(cap, room))
    return fitted if fitted < cap else None
