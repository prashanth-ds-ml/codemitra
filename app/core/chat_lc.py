"""The chat turn on LangChain / LangGraph (D-086 phase 2, docs/MIGRATION_LANGCHAIN.md).

Same contract as `ChatSession._turn` (same arguments, same TurnResult, same record rows, `messages` changed in place):
the turn runs as a `langchain.agents.create_agent` graph, and every step of the classic loop is a middleware hook:

    before_model     the turn was cancelled; the step budget is spent (wrap-up)
    wrap_model_call  one model call, streamed to your screen (esc stops it), with the classic retries: runaway
                     thinking, the Kaggle tunnel's 524, a remote blip, a stalled stream, Ollama restarting, a tool
                     call Ollama could not read; tool calls written as text; empty answers; the last step without
                     tools; the finish gate in the change phase
    after_model      the tool calls, one at a time, in order, on the main thread (your approvals and ctrl+c need it;
                     LangGraph's tool node runs tools in a worker thread); the loop guard ladder; phase switches;
                     the tests after every change

The chat binds and streams the model itself (the screen shows every token), so LangChain's model-call middleware
(retry, limits) is not used here: its retries are the chat's own, which know about Kaggle. The only chat turn since
D-090.
"""
from __future__ import annotations

import json
import time
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain.agents.middleware import AgentMiddleware, ModelResponse, hook_config

from app.core import chat as C
from app.core import harness as H
from app.core import stream_guard as SG
from app.core.argfix import coerce

ENGINE = "langgraph"


class _Turn:
    """Per-turn state (a run object, not module globals)."""

    def __init__(self, s, res, max_steps: int):
        self.s, self.res, self.max_steps = s, res, max_steps
        s.approve_all = False
        s.ws.journal = res.journal
        s.ws.before_write = s._before_write
        specs = H.apply_tools(C.tool_specs(s.mode), s.harness)
        if s.allowed_tools is not None:  # the role's tool set (routing)
            specs = [x for x in specs if x["name"] in s.allowed_tools]
            if (s.path == "phased" and s.last_phase in ("look_at_code", "look_up")
                    and C.asks_change(s._prev_user_full)):  # E-126: the way out of a look, offered as a tool
                specs += [x for x in C.PHASE_SPECS if x["name"] == "make_change"]
        if s.deciding:  # D-071 phased: talk, or pick a phase; no real tools yet
            specs = list(C.PHASE_SPECS)
        self.specs = specs
        # D-086 #3: the tools are bound per call by create_agent's model handler (_ScreenModel.bind_tools)
        self.guard = C.LoopGuard(max_repeats=s.harness.limit("max_repeats"),
                                 max_failures=s.harness.limit("max_failures"))
        self.guard.snapshot = lambda: C.progress_snapshot(sorted(set(s._turn_changed(res))),
                                                        res.last_test_summary if res.tests_run else "")  # D-102 P9
        self.bad_calls = 0
        self.conn_retried = self.slow_retried = self.runaway_retried = self.empty_nudged = False
        self.step = 0
        self.next = ""            # after the model call: "model" (again), "end", or "tools"
        self.wrap_reason = ""     # the turn ends with a wrap-up call (after the graph)
        self.last = False
        self.streamed = None      # what the last model call streamed (set by _ScreenModel)


class ChatStep(AgentMiddleware):
    def __init__(self, t: _Turn):
        super().__init__()
        self.t = t

    # ── a new step ─────────────────────────────────────────────────────────────────────────────────────────
    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime) -> dict | None:
        t, s, res = self.t, self.t.s, self.t.res
        if t.step >= t.max_steps + (1 if s.deciding and t.empty_nudged else 0):  # audit B3 #1: the nudge's call
            t.wrap_reason = f"step limit ({t.max_steps} model calls)"
            return {"jump_to": "end"}
        if s.cancelled:
            res.stopped, res.stop_reason = True, "cancelled (timed out)"
            return {"jump_to": "end"}
        return None

    # ── the model call ────────────────────────────────────────────────────────────────────────────────────
    def wrap_model_call(self, request, handler):
        t, s, res = self.t, self.t.s, self.t.res
        t.step += 1
        step = t.step
        res.steps = step
        out: list = []           # what this step adds to the history
        messages = list(request.messages)
        t.next = "end"
        t.last = last = s.answer_on_last_step and step == t.max_steps and step > 1
        if last:  # D-068 step 2: no tools on the last step, so the turn ends with an answer
            note = C.HumanMessage(content=s.last_step_note)
            out.append(note)
            messages.append(note)
        if s.backend_kind != "remote":  # E-141: a long silent tool call is normal at this machine's speed
            s.stall_s = C.stall_for(s.gen_tps)
            C.set_stall(s.llm, s.stall_s)
        try:
            # D-086 #3: the call goes through create_agent's model handler (it binds the turn's tools, or none on
            # the last step); the model it calls is _ScreenModel, which streams to your screen as before
            req = request.override(messages=C.for_model(messages), **({"tools": []} if last else {}))
            t.streamed = None
            handler(req)
            streamed = t.streamed
        except C.Runaway as exc:  # E-100: invisible thinking until the cap; stop, nudge, one more try
            s.rec.write("runaway", turn=s.turn_no, step=step, error=str(exc), retry=not t.runaway_retried)
            if t.runaway_retried:
                res.stopped, res.stop_reason = True, "the model kept generating without answering"
                return self._done(out)
            t.runaway_retried = True
            note = getattr(exc, "note", "")  # D-097: the stream guard's stop says what really happened
            s.hooks.show("retry", {}, (f"{exc}; asking it to answer now" if note else
                                       "the model was generating without answering; asking it to answer now"), False)
            out.append(C.HumanMessage(content=note or C.RUNAWAY_NOTE))
            return self._again(out)
        except Exception as exc:
            return self._model_error(exc, messages, out, step)
        s._trace(messages, streamed, t.specs, step)
        timing = C.runinfo.ollama_timings(getattr(streamed, "message", None))
        if timing.get("gen_tokens", 0) >= 20 and timing.get("gen_s"):  # E-141: speed for the next stall limit
            s.gen_tps = timing["gen_tokens"] / timing["gen_s"]
        if step == 1:
            res.first_s = getattr(streamed, "first_s", None)
        if streamed.stopped:
            out.append(C.AIMessage(content=streamed.text))
            res.text, res.stopped, res.stop_reason = streamed.text, True, "stopped by you (esc)"
            s.signal("interrupt", steps=res.steps, how="esc")
            return self._done(out)
        reply = streamed.message
        if reply is None:
            res.stopped, res.stop_reason = True, "the model returned nothing"
            return self._done(out)
        meta = getattr(reply, "usage_metadata", None) or {}
        s.rec.write("model", turn=s.turn_no, step=step, text=streamed.text[:4000], tool_calls=reply.tool_calls,
                    tokens_in=meta.get("input_tokens", 0), tokens_out=meta.get("output_tokens", 0))
        res.tokens_in += int(meta.get("input_tokens", 0) or 0)
        res.tokens_out += int(meta.get("output_tokens", 0) or 0)
        res.ctx_used = int(meta.get("input_tokens", 0) or 0) or res.ctx_used
        s._note_speed(getattr(reply, "response_metadata", None) or {})
        thought = getattr(streamed, "thinking", "") or ""
        if not reply.tool_calls and (streamed.text or thought) and not last:
            known = {x["name"] for x in t.specs}
            calls, parse_error = C.text_tool_calls(streamed.text, known) if streamed.text else ([], "")
            where = "text"
            if not calls and not parse_error and thought and (
                    not (streamed.text or "").strip() or C.promises_action(streamed.text)):
                calls, _ = C.text_tool_calls(thought, known)  # E-133: the call was written in the thinking only
                where = "thinking"
            if calls or parse_error:
                s.rec.write("text_tool_calls", turn=s.turn_no, calls=calls, error=parse_error, where=where)
            if calls:  # the model wrote the call as text: run it as a real call
                reply = C.AIMessage(content=reply.content, tool_calls=calls,
                                    usage_metadata=getattr(reply, "usage_metadata", None))
            elif parse_error:
                out += [reply, C.HumanMessage(content=parse_error)]
                return self._again(out)
        if last and reply.tool_calls:  # asked for a tool anyway: keep only its words as the answer
            if not (reply.content or streamed.text):
                t.wrap_reason = f"step limit ({t.max_steps} steps)"
                return self._done(out)
            reply = C.AIMessage(content=reply.content or streamed.text or "")
        if not reply.tool_calls and not (streamed.text or "").strip() and not t.empty_nudged \
                and (step < t.max_steps or s.deciding) and not last:
            t.empty_nudged = True  # an empty answer is never accepted (non-negotiable): ask once for one
            s.rec.write("empty_answer", turn=s.turn_no, step=step)
            out.append(C.HumanMessage(content=C.EMPTY_ANSWER_NOTE))
            return self._again(out)
        if (not reply.tool_calls and not s.deciding and not last and step < t.max_steps
                and s.last_phase == "make_change"):
            refused = s._finish_gate(streamed.text or "", res, step)
            if refused:  # Stage 2.4: one gate, checks in order, each once, every refusal names the next action
                out += [C.AIMessage(content=reply.content or streamed.text or ""), C.HumanMessage(content=refused)]
                return self._again(out)
        out.append(reply)
        if not reply.tool_calls:
            res.text = streamed.text
            res.empty = not (streamed.text or "").strip()  # audit B3 #1: an empty answer is an error, never a pass
            return self._done(out)
        if s.deciding:  # the model chose a phase: record it, answer the switch, and hand back
            tc = reply.tool_calls[0]
            s.phase_request = {"name": tc["name"], "args": tc.get("args") or {}, "id": tc["id"]}
            s.rec.write("phase", turn=s.turn_no, step=step, name=tc["name"], args=tc.get("args") or {})
            for x in reply.tool_calls:
                # E-109: a real tool named here is not run by the switch; "ok" made the model think it was
                said = (f"ok: {x['name'].replace('_', ' ')}" if x["name"] in C.PHASES
                        else f"Not run yet: {x['name']} has not been run. Call it in the next step.")
                out.append(C.ToolMessage(content=said, tool_call_id=x["id"]))
            return self._done(out)
        t.next = "tools"
        return ModelResponse(result=out)

    def _again(self, out: list):
        self.t.next = "model"
        return ModelResponse(result=out)

    def _done(self, out: list):
        self.t.next = "end"
        return ModelResponse(result=out)

    def _model_error(self, exc, messages, out, step):
        """The classic loop's handling of a failed model call, branch for branch."""
        t, s, res = self.t, self.t.s, self.t.res
        if s.backend_kind == "remote" and C.is_remote_slow(exc):
            # E-126: Cloudflare's 524 = it reached Kaggle, which sent nothing for 120 s (one long tool call)
            s.rec.write("model_error", turn=s.turn_no, step=step, error=str(exc)[:500], slow=True,
                        retry=not t.slow_retried, remote=True)
            if not t.slow_retried:
                t.slow_retried = True
                s.hooks.show("retry", {}, "one model call took over 120 s through the Kaggle tunnel; "
                             "asking for a smaller step", False)
                out.append(C.HumanMessage(content=C.SLOW_NOTE))
                return self._again(out)
            t.wrap_reason = ("a model call took over 120 s twice (the Kaggle tunnel's limit); Kaggle itself is "
                             "still running")
            return self._done(out)
        if s.backend_kind == "remote" and C.is_remote_down(exc):  # D-062 B3: a tunnel blip, or gone
            s.rec.write("model_error", turn=s.turn_no, step=step, error=str(exc)[:500],
                        retry=not t.conn_retried, remote=True)
            if not t.conn_retried:
                t.conn_retried = True
                s.hooks.show("retry", {}, f"the remote GPU did not answer ({str(exc)[:120]}); trying once more", False)
                time.sleep(5)
                return self._again(out)
            raise C.RemoteGone(str(exc)[:300]) from exc
        if s.backend_kind != "remote" and C.is_stalled(exc):  # E-081: no byte for 5 min; never wait forever
            s.rec.write("model_error", turn=s.turn_no, step=step, error=str(exc)[:500], stalled=True,
                        retry=not t.slow_retried)
            if not t.slow_retried:  # E-141: most often one huge silent tool call (a whole file): smaller steps
                t.slow_retried = True
                s.hooks.show("retry", {}, f"the model wrote for {s.stall_s // 60} min without finishing one step "
                             "(a whole file at once?); asking for it in smaller parts", False)
                out.append(C.HumanMessage(content=C.SLOW_NOTE))
                return self._again(out)
            res.stopped = True
            res.stop_reason = C.STALL_STOP.format(min=s.stall_s // 60)
            return self._done(out)
        if C.is_connection_error(exc) and not t.conn_retried:  # Ollama restarted (E-047): wait, retry once
            t.conn_retried = True
            s.rec.write("model_error", turn=s.turn_no, step=step, error=str(exc)[:500], retry=True)
            s.hooks.show("retry", {}, f"lost Ollama ({exc}); waiting for it to come back", False)
            if C.wait_for_ollama(getattr(s.llm, "base_url", None)):
                return self._again(out)
            raise exc
        if not C.is_tool_call_parse_error(exc) or t.bad_calls >= C.MAX_BAD_TOOL_CALLS:
            raise exc
        t.bad_calls += 1
        s.rec.write("bad_tool_call", turn=s.turn_no, step=step, error=str(exc)[:500])
        s.rec.trace(messages, None, tools=t.specs, model=str(getattr(s.llm, "model", "") or ""),
                    num_ctx=s.num_ctx, turn=s.turn_no, step=step, purpose="failed",
                    error=str(exc)[:500], harness_version=s.harness.version)
        s.hooks.show("retry", {}, f"tool call cut off ({exc}); asking for smaller parts", False)
        out.append(C.HumanMessage(content=C.BAD_TOOL_CALL_NOTE.format(error=exc)))
        return self._again(out)

    # ── the tools ─────────────────────────────────────────────────────────────────────────────────────────
    @hook_config(can_jump_to=["model", "end"])
    def after_model(self, state, runtime) -> dict | None:
        t = self.t
        if t.next == "model":
            return {"jump_to": "model"}
        if t.next != "tools":
            return {"jump_to": "end"}
        reply = state["messages"][-1]
        added, end = self._tools(reply)
        return {"messages": added, "jump_to": "end" if end else "model"}

    def _tools(self, reply) -> tuple[list, bool]:
        """The reply's tool calls, one at a time, in order (the classic loop's tool block). Returns the messages to
        add and whether the turn ends here."""
        t, s, res = self.t, self.t.s, self.t.res
        step, guard, added = t.step, t.guard, []
        stop, changed_now, switch_to = "", False, ""
        for tc in reply.tool_calls:
            if stop:  # every tool call gets a result, even when the turn is stopping
                added.append(C.ToolMessage(content="✗ Not run: the turn was stopped.", tool_call_id=tc["id"]))
                continue
            name, args = tc["name"], tc.get("args") or {}
            schema = next((x.get("parameters") for x in t.specs if x["name"] == name), None)
            fixed, notes = coerce(args, schema or {})
            if notes:  # D-104 B3: "5" for an integer and the like, fixed before the call runs
                args = fixed
                s.rec.write("arg_fix", turn=s.turn_no, step=step, tool=name, notes=notes)
            if name in ("write_file", "edit_file", "append_file") and str(args.get("path", "")).endswith(".py"):
                s._unrun_script = str(args.get("path"))   # E-145: written, not run yet (whole turn)
            elif name in ("run_command", "run_tests"):
                s._unrun_script = ""
            if s.cancelled:
                added.append(C.ToolMessage(content="✗ Not run: the turn was cancelled.", tool_call_id=tc["id"]))
                stop = "cancelled (timed out)"
                continue
            refused = guard.before(name, args)
            if refused and guard.last:  # Stage 2.5: a turned-off tool or a re-reading loop
                s.rec.write("loop_guard", turn=s.turn_no, step=step, check=guard.last, tool=name)
            s._last_tool_s = 0.0
            ran = False  # audit B3 #6: a refused run_tests never ran, so it is no (failed) test run
            if name in C.PHASE_NEXT.get(s.last_phase or "", ()) and s.path == "phased" and not refused:
                switch_to = name  # E-114: a phase switch called inside a phase
                out, ok = f"ok: switching to the {name.replace('_', ' ')} phase; its tools come next.", True
            elif (s.path == "phased" and s.last_phase in ("look_at_code", "look_up") and not refused
                  and name in C.CHANGE_TOOLS + ("make_dir", "delete_file", "run_command") and s.mode not in ("plan", "read-only")
                  and s.may_change()):
                switch_to = "make_change"  # E-126: a change tool called in the look phase
                if str(args.get("path", "")).lower().endswith(C.NO_TEST_EXT):
                    s._doc_direct = True
                if name == "delete_file":
                    s._delete_direct = True  # D-121: asked on its own, not planned
                if s._edit_route("make_change", s._prev_user_full) == "make_change":
                    # E-338 (live 2026-12-24): it wrote 22,000 characters four times and each was refused: the write
                    # it has in hand runs now (you are asked as for every change), nothing is written twice
                    s.last_phase, s.allowed_tools = "make_change", C.PHASES["make_change"]["tools"]
                    out, ok = s._run(name, args, s._run_plan)
                    if ok:
                        s._touch_project(name, args)
                else:
                    out, ok = "Not run yet: this change is planned first.", False
            elif refused:
                out, ok = refused, False
            elif name == "run_tests" and not args and s._last_auto is not None:
                # D-078 #2: nothing changed since the tests ran after the last change: the same result, at once
                out, ok = s._last_auto[0] + "\n(The same run as after your last change: nothing changed since.)", \
                    s._last_auto[1]
                ran = True
            else:
                if name == "run_tests" and s.focus and "folder" not in args:
                    args = {**args, "folder": s.focus}  # E-126: this project's tests, not every project's
                out, ok = s._run(name, args, s._run_plan)
                ran = not out.startswith(f"✗ {name} is not ")  # not refused by the mode, role or phase
                if ok:
                    s._touch_project(name, args)
            if name == "run_tests" and ran:
                res.tests_run += 1
                res.last_test_ok = ok
                res.last_test_summary = (out.strip().splitlines() or [""])[0][:200]
                s._note_tests(args, ok, res.last_test_summary)
            s.hooks.show(name, args, out, ok)
            s.turn_tools.append((name, ok, out))
            s._tool_row(step, name, args, ok, out)
            ladder = guard.hint(name, args, out, ok)  # Stage 2.5: the ladder's next-step hint, if one fired
            if ladder:
                s.rec.write("loop_guard", turn=s.turn_no, step=step, check=guard.last, tool=name,
                            path=str(args.get("path", ""))[:200])
            added.append(C.ToolMessage(content=out + s._deep_progress(name, ok) + s._nothing_to_read(name, out)
                                       + ladder, tool_call_id=tc["id"]))
            if ok and name in C.CHANGE_TOOLS:
                s._held_write = False
                s._last_auto = None  # something changed: the next run_tests really runs
                if not str(args.get("path", "")).lower().endswith(C.NO_TEST_EXT):
                    changed_now = True
            stop = guard.after(name, out, ok) or ""
        if stop:
            t.wrap_reason = stop
            return added, True
        if changed_now:  # D-078 #2: the tests run after every change, and the model sees the result
            note = s._test_after_change(res, step)
            if res.last_test_ok:
                guard.tests_passed()  # Stage 2.5: progress: the edit counts start again
            if note:
                added.append(C.HumanMessage(content=note))
            if res.give_up:  # E-324: stopped by code, not by asking the model to stop
                s.rec.write("loop_guard", turn=s.turn_no, step=step, check="no_progress", tool="run_tests")
                t.wrap_reason = res.give_up
                return added, True
        if switch_to:  # E-114: the next phase runs with its own tools, note and budget (_phased_body)
            res.switch_to = switch_to
            return added, True
        left = t.max_steps - step
        if 1 < left <= CALLS_LEFT_AT and not s.deciding:  # D-102 P4: only near the end (D-097: a turn is short)
            i = max(i for i, m in enumerate(added) if isinstance(m, C.ToolMessage))
            added[i] = C.ToolMessage(content=str(added[i].content) + CALLS_LEFT_NOTE.format(n=left),
                                     tool_call_id=added[i].tool_call_id)
            s.rec.write("calls_left", turn=s.turn_no, step=step, left=left)
        return added, False


CALLS_LEFT_AT = 5
CALLS_LEFT_NOTE = ("\n[CodeMitra: {n} model calls left in this turn. Do not start work that cannot be finished in them; "
                   "finish what you started, or say plainly what is left.]")


class _ScreenModel(BaseChatModel):
    """The chat's model as create_agent sees it: `bind_tools` binds the turn's CodeMitra specs (the same JSON as the
    classic loop, tested) to the real model, and a call streams it to your screen through the chat's hooks (esc,
    the runaway guard, timing). What was streamed is kept on the turn, so the turn reads the same fields as before."""
    session: Any
    turn: Any
    bound: Any = None

    @property
    def _llm_type(self) -> str:
        return "codemitra-screen"

    specs: list = []

    def bind_tools(self, tools, **kwargs):
        names = {getattr(x, "name", None) or (x.get("name") if isinstance(x, dict) else None) for x in tools}
        specs = [x for x in self.turn.specs if x["name"] in names]
        llm = self.session.llm
        return _ScreenModel(session=self.session, turn=self.turn, specs=specs,
                            bound=llm.bind_tools(specs) if specs else llm)

    def _fitted(self, messages):
        """D-097: the model for this call with its output cap fitted to the room left in the context (as solve,
        D-095); the bound model unchanged when the cap already fits or cannot be set."""
        s = self.session
        llm = s.llm
        cap = getattr(llm, "num_predict", None)
        if not isinstance(cap, int) or "num_predict" not in getattr(type(llm), "model_fields", {}):
            return self.bound if self.bound is not None else llm
        from langchain_core.messages.utils import count_tokens_approximately
        prompt = count_tokens_approximately(list(messages)) + len(json.dumps(self.specs)) // 4
        fitted = SG.fitted_output(prompt, int(getattr(s, "num_ctx", 0) or 0), cap)
        if fitted is None:
            return self.bound if self.bound is not None else llm
        s.rec.write("output_cap", turn=getattr(s, "turn_no", 0), step=self.turn.step, prompt_tokens=prompt,
                    num_ctx=s.num_ctx, cap=cap, fitted=fitted)
        small = llm.model_copy(update={"num_predict": fitted})
        return small.bind_tools(self.specs) if self.specs else small

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        s, t = self.session, self.turn
        chunks = guarded(self._fitted(messages).stream(list(messages)))  # D-097: the stream guard in the chat too
        streamed = s._stream(chunks if s.thinking else C.guard_runaway(chunks), t.step)
        t.streamed = streamed
        msg = streamed.message if streamed.message is not None else C.AIMessage(content=streamed.text or "")
        return ChatResult(generations=[ChatGeneration(message=msg)])


def guarded(chunks):
    """D-097: the chat's stream through the solve engine's guard (D-094: repetition in the thinking or the answer, a
    thinking budget). A stop becomes the chat's Runaway, so the existing nudge-and-retry (E-100) handles it. Before
    this the chat had only the hidden-chunks check, and none at all with thinking on."""
    try:
        # repetition only: a chat question may need long thinking, and the chat's retry keeps thinking on
        yield from SG.guard_chunks(chunks, SG.StreamGuard(budget=None))
    except SG.LoopAbort as exc:
        stop = C.Runaway(f"the model's {exc.part} started repeating itself ({exc.tokens} tokens)")
        stop.note = exc.note()  # the retry says what happened, not "nothing visible"
        raise stop from exc


def _stub_tools(specs: list[dict]) -> list:
    """The turn's tools for create_agent: their names and schemas are bound to the model; the chat runs them itself
    in after_model (main thread), so these are never called by the graph."""
    from langchain_core.tools import StructuredTool

    def make(spec):
        def never(**_kw):
            raise RuntimeError("the chat runs its tools in after_model")
        return StructuredTool.from_function(func=never, name=spec["name"], description=spec.get("description", ""),
                                            args_schema=spec.get("parameters") or {"type": "object", "properties": {}})
    return [make(x) for x in specs]


def turn(s, messages: list, res, max_steps: int):
    """`ChatSession._turn` on a LangGraph graph. `messages` is changed in place, also when the turn is interrupted."""
    t = _Turn(s, res, max_steps)
    from app.core.engine_lc import is_remote, secret_guard
    guard = [secret_guard()] if (s.backend_kind == "remote" or is_remote(s.llm)) else []  # D-086 #9
    agent = create_agent(_ScreenModel(session=s, turn=t), tools=_stub_tools(t.specs),
                         middleware=[ChatStep(t), *guard])
    last = None
    try:
        for chunk in agent.stream({"messages": messages}, config={"recursion_limit": max_steps * 6 + 20},
                                  stream_mode="values"):
            last = chunk.get("messages", last)
    finally:
        if last is not None:  # the history as far as it got (the classic loop appended in place)
            messages[:] = list(last)
    if t.wrap_reason:
        return s._wrap_up(messages, res, t.wrap_reason)
    return res
