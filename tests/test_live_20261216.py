"""The user's live session 2026-12-16 (mitra-try): E-271 look-up answered without searching; E-272 / E-273 a musing
and a question about CodeMitra itself were sent to the planner."""
import json

from langchain_core.messages import AIMessage, ToolMessage

from app.core import intent as I
from tests.test_chat_core import fake_hooks, tc
from tests.test_phased import Seen, _msgs
from tests.test_backend_chat import harness  # noqa: F401 - the driven chat fixture
from app.core import chat as C

ASK = "can you pull all the recent work on harness, self improving agents, etc etc "


RESULT = "- Harness2: an agent that tunes its own harness from runs (github.com/example/harness2)"


def _hooks():
    hooks, shown = fake_hooks()
    hooks.web_search = lambda q: f"# Web results for '{q}'\n{RESULT}"
    return hooks, shown


class Keep(Seen):
    """Also keeps the messages of each call."""

    def __init__(self, *replies):
        super().__init__(*replies)
        self.prompts = []

    def stream(self, messages):
        self.prompts.append(list(messages))
        yield from super().stream(messages)


# ── E-271: the look-up phase always searches ──────────────────────────────────

def test_the_look_up_phase_searches_even_when_the_model_answers_straight_away(tmp_path):
    """Live: look_up -> "ok: look up" -> an answer from memory ("I searched ... here's what I found")."""
    m = Keep(AIMessage(content="", tool_calls=[tc("look_up", 1, what="self-improving AI agents")]),
             AIMessage(content="I searched for recent work on self-improving AI agents."))
    hooks, shown = _hooks()
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=hooks)
    s.phased(_msgs(ASK))
    assert ("web_search", True, f"# Web results for 'self-improving AI agents'\n{RESULT}") in shown
    tool_msgs = [x for x in m.prompts[-1] if isinstance(x, ToolMessage)]
    assert tool_msgs and tool_msgs[-1].content.startswith("# Web results for 'self-improving AI agents'")
    assert "ok: look up" not in [x.content for x in tool_msgs]           # the switch's "ok" was replaced
    rows = [json.loads(x) for x in s.rec.path.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert any(r.get("kind") == "tool" and r.get("name") == "web_search" for r in rows)
    claims = [r for r in rows if r.get("kind") == "claim"]
    assert claims and claims[-1]["verdict"] != "false"                   # "I searched" is now true


def test_without_the_search_the_same_answer_is_still_marked_false(tmp_path, monkeypatch):
    """The claim check stays the second line of defence: the answer is false when no search ran."""
    monkeypatch.setattr(C.ChatSession, "_search_first", lambda self, messages, user: None)
    m = Keep(AIMessage(content="", tool_calls=[tc("look_up", 1, what="self-improving AI agents")]),
             AIMessage(content="I searched for recent work on self-improving AI agents."))
    hooks, shown = _hooks()
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=hooks)
    s.phased(_msgs(ASK))
    rows = [json.loads(x) for x in s.rec.path.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert [r for r in rows if r.get("kind") == "claim"][-1]["verdict"] == "false"


def test_an_offered_look_up_with_no_call_id_searches_your_words(tmp_path):
    m = Keep(AIMessage(content="", tool_calls=[tc("look_up", 1)]), AIMessage(content="Found it."))
    hooks, shown = fake_hooks()
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=hooks)
    s.phased(_msgs("look up the latest ollama version"))
    assert shown[0][0] == "web_search" and "latest ollama version" in shown[0][2]


def test_a_web_tool_named_in_the_decide_step_still_runs_once(tmp_path):
    m = Seen(AIMessage(content="", tool_calls=[tc("web_search", 1, query="ollama 0.40")]), AIMessage(content="Found."))
    hooks, shown = fake_hooks()
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=hooks)
    s.phased(_msgs("look up the latest ollama version"))
    assert [n for n, _, _ in shown].count("web_search") == 1             # E-109's run, not a second search


# ── E-272 / E-273: only an instruction goes straight to the planner ──────────

MUSING = ("i am just thinking if you can install and setup obsidian vault or memeory graphs for effective retrival and "
          "information storage.....just thiking can you do that , i mean for codemitra for you itself where you can "
          "eventually make our working brain or the brain of the projects we work in together")
ABOUT_ME = "i want you to go look at yourself and tell me what you would like to have that would make you complete"


def test_the_live_musing_and_question_are_talked_through_not_planned():
    assert I.classify(MUSING, previous="general") == "general"     # live: "big" -> planner, 2 tasks built
    assert I.classify(ABOUT_ME, previous="question") == "general"  # live: "big" -> planner, cancelled after 4 min
    assert I.is_idea(MUSING, "general")                           # sized like a build: a yes then plans it
    assert not I.is_idea("what is the difference between lora and qlora", "general")


def test_instructions_still_go_to_the_planner():
    for ask in ("build a pac-man game with tests", "can you build a snake game with a score and levels",
                "could you refactor the whole backend", "please create a full website for my portfolio",
                "i want you to build a dashboard for the trip splitter", "i need a login page with signup and reset",
                "lets build a full todo app", "Implement a REST API with auth, users and posts"):
        assert I.classify(ask) == "big", ask
    assert not I.is_idea("build a pac-man game with tests", "big")


def test_wanting_or_wondering_is_not_an_instruction():
    for said in ("i want to build a web app for expense tracking", "i was wondering if we could build a whole app",
                 "maybe a dashboard with charts and a backend would help", "what if we rewrite the entire frontend"):
        assert not I.instructs(" ".join(said.split())), said
        assert I.classify(said) in ("general", "question"), said


def test_a_yes_to_the_offer_after_an_idea_plans_it_with_the_talk(harness, monkeypatch):  # noqa: F811
    from tests.test_backend_chat import Inputs
    from tests.test_chat_core import Model
    from app import main

    state, ws = harness
    (ws / "codemitra.toml").write_text('architecture = "phased"\n', encoding="utf-8")
    offer = ("A memory graph could store notes as linked nodes and find them by following links. "
             "Want me to plan and build this?")

    def fake_llm(model, temperature=0.2, *, base_url=None, num_ctx=None, **kw):
        m = Model(AIMessage(content=offer), *[AIMessage(content=f"answer {i}") for i in range(20)])
        m.base_url, m.model = base_url, model
        return m

    monkeypatch.setattr(main, "get_local_llm", fake_llm)
    made = []
    from app.core import planner
    from tests.test_s22_specs import SPEC
    monkeypatch.setattr(planner, "make_spec", lambda llm, task, pack, **k: made.append(task) or (SPEC, ""))
    monkeypatch.setattr(main.ui.menu, "choose", lambda *a, **k: "save")
    Inputs.script = [MUSING, "yes", "exit"]
    main._chat()
    rows = [json.loads(x) for f in (ws / ".codemitra" / "runs").glob("chat-*.jsonl")
            for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    starts = [(r["path"], r.get("request_kind")) for r in rows if r["kind"] == "turn_start"]
    assert starts[0][0] == "phased" and starts[0][1] in ("general", "question")  # talked through first
    assert [r["path"] for r in rows if r["kind"] == "turn_start"][1] == "plan_first"   # the yes plans it
    assert made and made[0].startswith("Plan and build this: ") and "obsidian vault" in made[0]        # with what was talked about


def test_ok_after_an_answer_that_offered_nothing_does_not_plan(harness, monkeypatch):  # noqa: F811
    from tests.test_backend_chat import Inputs
    from tests.test_chat_core import Model
    from app import main

    state, ws = harness
    (ws / "codemitra.toml").write_text('architecture = "phased"\n', encoding="utf-8")

    def fake_llm(model, temperature=0.2, *, base_url=None, num_ctx=None, **kw):
        m = Model(*[AIMessage(content=f"A memory graph links notes. answer {i}.") for i in range(20)])
        m.base_url, m.model = base_url, model
        return m

    monkeypatch.setattr(main, "get_local_llm", fake_llm)
    made = []
    from app.core import planner
    monkeypatch.setattr(planner, "make_spec", lambda *a, **k: made.append(a) or ("", "no"))
    Inputs.script = [MUSING, "ok", "exit"]
    main._chat()
    assert made == []
