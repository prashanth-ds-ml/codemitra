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

# B2: tokens of thinking in one call (one streamed chunk ~ one token). Above the 99th percentile of normal calls.
THINK_BUDGET_TOKENS = 4000

# B3: Qwen's thinking-budget recipe ends the thinking and asks for the answer; with Ollama's chat API the closest is a
# second call with thinking off and this note.
ANSWER_NOW_NOTE = (
    "[CodeMitra: your reasoning {why}, so it was stopped. Do not think it through again. Act now: make the one tool "
    "call that moves the task forward, based on what you already know.]"
)


class LoopAbort(Exception):
    """A call stopped by the guard: why = "repetition" | "budget"; part = "thinking" | "answer"."""

    def __init__(self, why: str, part: str, tokens: int, detail: str = ""):
        super().__init__(f"{part} {why} after {tokens} tokens{': ' + detail if detail else ''}")
        self.why, self.part, self.tokens, self.detail = why, part, tokens, detail

    def note(self) -> str:
        said = "started repeating itself" if self.why == "repetition" else "ran too long"
        return ANSWER_NOW_NOTE.format(why=said)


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

    def feed(self, thinking: str, content: str) -> None:
        if thinking or content:
            self.tokens += 1
        if thinking:
            self.think_tokens += 1
            if self.detect and self.thinking.feed(thinking):
                raise LoopAbort("repetition", "thinking", self.think_tokens, self.thinking.detail)
            if self.budget and self.think_tokens > self.budget:
                raise LoopAbort("budget", "thinking", self.think_tokens)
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


def with_guard(model: Any, guard: StreamGuard, *, thinking: bool | None = None) -> Any:
    """A copy of a ChatOllama-like model that streams through `guard`; `thinking` overrides its reasoning setting.
    Models without these fields (test doubles, wrappers) come back unchanged."""
    fields = getattr(type(model), "model_fields", {})
    if "callbacks" not in fields or not (model.callbacks is None or isinstance(model.callbacks, list)):
        return model
    update: dict = {"callbacks": [*(model.callbacks or []), GuardCallback(guard)]}
    if thinking is not None and "reasoning" in fields:
        update["reasoning"] = thinking
    return model.model_copy(update=update)
