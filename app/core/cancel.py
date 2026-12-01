"""Model calls with a timeout that really stop (E-193).

A call run in a worker thread and abandoned on timeout (`pool.shutdown(wait=False)`) kept streaming: Ollama went on
generating on the one GPU and the retry queued behind it, so a retry after a timeout usually timed out as well.
`call()` runs the model call with a LangChain callback (added through the official configure hook, so it reaches every
model call inside, also inside create_agent) that raises at the next token once the caller has given up. The stream is
then closed, and Ollama stops generating when its client goes away.
"""
from __future__ import annotations

import concurrent.futures
import contextvars
import threading
from typing import Any, Callable

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.tracers.context import register_configure_hook


class CallCancelled(RuntimeError):
    """Raised inside an abandoned model call so its stream is closed."""


class _StopAfterTimeout(BaseCallbackHandler):
    raise_error = True  # LangChain swallows handler errors unless this is set

    def __init__(self, event: threading.Event):
        self.event = event

    def on_llm_new_token(self, token: str, **kwargs: Any) -> None:
        if self.event.is_set():
            raise CallCancelled("the caller stopped waiting for this model call")


_HANDLER: contextvars.ContextVar = contextvars.ContextVar("codemitra_cancel_handler", default=None)
register_configure_hook(_HANDLER, inheritable=True)


def call(fn: Callable[..., Any], *args: Any, timeout: float, what: str = "the model") -> Any:
    """`fn(*args)` in a worker thread (the caller's contextvars carried over); after `timeout` seconds raise
    TimeoutError and make the call stop at its next token instead of running on."""
    stop = threading.Event()
    ctx = contextvars.copy_context()

    def work():
        _HANDLER.set(_StopAfterTimeout(stop))
        return fn(*args)

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(ctx.run, work)
    try:
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            raise TimeoutError(f"{what} did not answer within {timeout:.0f}s") from None
    finally:
        if not future.done():  # timed out, or the user pressed ctrl+c: the call stops at its next token
            stop.set()
        pool.shutdown(wait=False, cancel_futures=True)
