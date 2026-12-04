"""D-094 step 1-2 guards: pure, cheap checks the engine calls while a model streams and after each step.

    RepetitionDetector  B1  the model repeats itself while it streams (thinking or content): abort the call
    ToolCycleDetector   C1  the same tool call, or a cycle of 2-5 calls, again and again
    Progress            C2  model calls since the tests last got better

No model calls, no I/O, no clock: the caller decides what to do (remind, abort, stop) and records it.

RepetitionDetector is a port of Gemini CLI's content loop detector (google-gemini/gemini-cli,
packages/core/src/services/loopDetectionService.ts, Apache-2.0): keep the last `history` characters, slide a
`chunk`-character window over every offset, and call it a loop when one window has been seen `hits` times with an
average gap of at most `max_gap` characters and at most hits // 2 different texts between the occurrences (a list
whose items share a prefix has a different text between every pair; a loop has one, sometimes two). Text inside
``` fences is not analysed (repeated code structure is normal).

Two changes from Gemini, both from the 2026-12-02 Polyglot traces (E-200, 13 runaway thinking blocks):
- Gemini resets its counts at every fence, list item, heading and table. The 9B's loops are whole paragraphs that
  contain list items and code ("Let me try this algorithm:\n1. ...\n2. ..."), so a reset there means they are never
  caught. Here fenced text is only skipped; nothing resets.
- Most of those loops repeat a paragraph of 500-2000 characters, so Gemini's gap of 250 never fires. A second rule
  catches them: `long_span` windows in a row that are each at least the `long_copies`-th copy of themselves in the
  last `long_history` characters (the third verbatim copy of the same 350-character passage). Normal thinking quotes
  a line or two again; it does not write the same passage a third time.
  Measured on the 2026-12-02 traces (tests/test_guards.py): 13/13 runaways caught, median at character 12,272 of
  ~33,000 (max 26,732); 1 flag in 480 normal blocks, a 7,646-token thinking block that ended with no answer at all.
  The 9B paraphrases for a while before it repeats verbatim, so the catch comes late; B2 (a thinking budget) covers
  the rest.

`feed` is amortised O(new characters): each new window is looked at once.
"""
from __future__ import annotations

import json
from collections import deque

FENCE = "```"


class RepetitionDetector:
    """Feed streamed text; `feed` returns True once a loop is seen (and stays True until `reset`)."""

    def __init__(self, chunk: int = 50, hits: int = 10, max_gap: int = 250, history: int = 5000,
                 long_copies: int = 3, long_span: int = 300, long_history: int = 12000):
        self.chunk, self.hits, self.max_gap, self.history = chunk, hits, max_gap, history
        self.long_copies, self.long_span = long_copies, long_span
        self.long_history = max(long_history, history)
        self.reset()

    def reset(self) -> None:
        self.chars = 0              # everything fed, fenced text included
        self.detected = False
        self.detail = ""
        self.offset = -1            # `chars` when the loop was detected
        self.rule = ""              # "short" (Gemini's rule) or "long" (a long passage copied again)
        self._text = ""             # analysed text (outside fences), from absolute offset self._base
        self._base = 0
        self._next = 0              # absolute offset of the next window to look at
        self._seen: dict[str, deque] = {}
        self._order: deque = deque()  # (offset, window) in the order seen, to forget windows that left the history
        self._in_fence = False
        self._ticks = ""            # trailing backticks held back: a fence may arrive split over two tokens
        self._streak = 0            # windows in a row seen long_copies times before

    @property
    def analysed(self) -> int:
        """Characters outside code fences so far."""
        return self._base + len(self._text)

    def feed(self, text: str) -> bool:
        if self.detected or not text:
            return self.detected
        self.chars += len(text)
        text = self._ticks + text
        keep = len(text) - len(text.rstrip("`"))
        keep = min(keep, 2) if keep < 3 else 0  # 3+ trailing ticks are a whole fence; 1-2 may be the start of one
        self._ticks, text = text[len(text) - keep:] if keep else "", text[:len(text) - keep] if keep else text
        out = []
        while text:
            i = text.find(FENCE)
            if i < 0:
                if not self._in_fence:
                    out.append(text)
                break
            if not self._in_fence:
                out.append(text[:i])
            self._in_fence = not self._in_fence
            text = text[i + len(FENCE):]
        new = "".join(out)
        if new:
            self._text += new
            self._scan()
        return self.detected

    def _scan(self) -> None:
        end = self._base + len(self._text)
        c = self.chunk
        while self._next + c <= end:
            pos = self._next
            self._next += 1
            self._forget(pos - self.long_history)
            w = self._text[pos - self._base:pos - self._base + c]
            seen = self._seen.get(w)
            if seen is None:
                seen = self._seen[w] = deque()
            # occurrences inside the short history (Gemini's 5000 chars)
            recent = sum(1 for p in seen if p >= pos - self.history) if len(seen) >= self.hits - 1 else 0
            before = len(seen)
            seen.append(pos)
            self._order.append((pos, w))
            if recent + 1 >= self.hits and self._short_loop(seen, pos):
                return self._hit("short", pos)
            self._streak = self._streak + 1 if before >= self.long_copies - 1 else 0
            if self._streak >= self.long_span:
                return self._hit("long", pos)
        # keep the text buffer bounded (amortised: trim only when it is twice the history)
        if len(self._text) > 2 * self.long_history + c:
            cut = len(self._text) - self.long_history - c
            self._text, self._base = self._text[cut:], self._base + cut

    def _forget(self, before: int) -> None:
        while self._order and self._order[0][0] < before:
            p, w = self._order.popleft()
            q = self._seen.get(w)
            if q is not None:
                q.popleft()
                if not q:
                    del self._seen[w]

    def _short_loop(self, seen: deque, pos: int) -> bool:
        idx = [p for p in seen if p >= pos - self.history][-self.hits:]
        if (idx[-1] - idx[0]) / (self.hits - 1) > self.max_gap:
            return False
        periods = {self._text[a - self._base:b - self._base] for a, b in zip(idx, idx[1:])}
        return len(periods) <= self.hits // 2

    def _hit(self, rule: str, pos: int) -> None:
        self.detected, self.rule, self.offset = True, rule, self.chars
        start = pos - self._base
        what = self._text[max(0, start - 20):start + self.chunk].strip().replace("\n", " ")
        self.detail = (f"{'repeated text' if rule == 'short' else 'a long passage repeated'}: "
                       f"\"{what[:80]}...\"")


def canonical_call(name: str, args: dict | None) -> str:
    try:
        a = json.dumps(args or {}, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        a = repr(args)
    return f"{name}:{a}"


class ToolCycleDetector:
    """`add(name, args)` returns how many times in a row the most recent cycle of 1..max_cycle calls has repeated
    (1 = no repeat). Same call three times -> 3; A, B, A, B, A, B -> 3."""

    def __init__(self, window: int = 25, max_cycle: int = 5):
        self.window, self.max_cycle = window, max_cycle
        self.reset()

    def reset(self) -> None:
        self._calls: deque = deque(maxlen=self.window)
        self.cycle: list[str] = []   # the calls of the repeating cycle, oldest first
        self.count = 1

    def add(self, name: str, args: dict | None = None) -> int:
        self._calls.append(canonical_call(name, args))
        calls = list(self._calls)
        best, cycle = 1, [calls[-1]]
        for n in range(1, self.max_cycle + 1):
            if 2 * n > len(calls):
                break
            last = calls[-n:]
            reps = 1
            while (reps + 1) * n <= len(calls) and calls[-(reps + 1) * n:-reps * n] == last:
                reps += 1
            if reps > best:
                best, cycle = reps, last
        self.count, self.cycle = best, cycle
        return best

    @property
    def detail(self) -> str:
        names = [c.split(":", 1)[0] for c in self.cycle]
        return f"{' -> '.join(names)} repeated {self.count} times" if self.count > 1 else ""


class Progress:
    """Model calls since the tests last got better: a new best passed count or a new lowest failed count."""

    def __init__(self):
        self.calls = 0
        self.best_passed: int | None = None
        self.least_failed: int | None = None
        self._last_progress = 0

    def note_call(self) -> None:
        self.calls += 1

    def note_tests(self, passed: int | None, failed: int | None) -> bool:
        """Record a test run; True when it is progress."""
        better = False
        if passed is not None and (self.best_passed is None or passed > self.best_passed):
            self.best_passed, better = passed, True
        if failed is not None and (self.least_failed is None or failed < self.least_failed):
            self.least_failed, better = failed, True
        if better:
            self._last_progress = self.calls
        return better

    @property
    def calls_since_progress(self) -> int:
        return self.calls - self._last_progress
