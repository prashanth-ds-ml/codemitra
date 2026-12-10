"""Audit 2026-12-10, core fixes (app/core, app/memory.py, app/agents/reviewer.py): one regression test per fix."""
from app.core import loop as L
from app.core import tools as T


# ── #2: a flow's write must be undoable (/undo skipped entries with no `kind`) ─────────────────────────────────────

def test_flow_write_is_undone_by_undo(tmp_path):
    from app import memory
    from app.agents import filesystem
    from app.core import solve_flow as F

    (tmp_path / "calc.py").write_text("old\n", encoding="utf-8")
    ws = T.Workspace(tmp_path)
    ws.journal = []
    run = F.FlowRun("t", ws, object(), L.Recorder(None), lambda e: None, num_ctx=4096, call_timeout=5)
    run.write("calc.py", "new\n")
    run.write("added.py", "x = 1\n")
    memory.record_last_change_set(str(tmp_path), {"entries": list(ws.journal)})  # what main does after a turn
    filesystem.undo_last_change_set(str(tmp_path))
    assert (tmp_path / "calc.py").read_text(encoding="utf-8") == "old\n"
    assert not (tmp_path / "added.py").exists()


# ── #4: a plan stopped mid-task must give the chat its own test command back ─────────────────────────────────────

PLAN_ONE = """# Plan

## Tasks

### T1: add
Write add.
Done when: `python -m pytest -q tests/test_add.py`
"""


def test_plan_restores_the_chat_test_command_after_a_crash(tmp_path, monkeypatch):
    import pytest
    from app.core import plan_lc as P

    ws = T.Workspace(tmp_path, test_command="python -m pytest -q")

    def boom(*a, **k):
        assert ws.test_command == "python -m pytest -q tests/test_add.py"
        raise KeyboardInterrupt
    monkeypatch.setattr(L, "solve", boom)
    with pytest.raises(KeyboardInterrupt):
        P.run_plan(PLAN_ONE, ws, object(), full_test_command="python -m pytest -q tests", git=False)
    assert ws.test_command == "python -m pytest -q"


# ── #5: the one-call reply keeps its answer in the history also when the claim note is added ──────────────────────

def test_reply_keeps_the_answer_when_the_claim_note_follows(tmp_path):
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    from app.core import chat as C
    from tests.test_chat_core import Model, fake_hooks

    s = C.ChatSession(workspace=tmp_path, llm=Model(), hooks=fake_hooks()[0])
    messages = [SystemMessage(content="sys"), HumanMessage(content="what is LoRA?")]
    s.reply(messages, "general", Model(AIMessage(content="I fixed the bug in utils.py.")))
    kinds = [type(m).__name__ for m in messages]
    assert kinds[:3] == ["SystemMessage", "HumanMessage", "AIMessage"]
    assert messages[2].content == "I fixed the bug in utils.py."
    assert kinds == ["SystemMessage", "HumanMessage", "AIMessage", "HumanMessage"]  # E-126: the note after it
    assert messages[3].content.startswith("[CodeMitra: your last answer said")
    assert all(not (isinstance(m, SystemMessage) and m.content != "sys") for m in messages)  # no instruction kept


# ── #9: scrub (records, remote calls) knows every key format share.py knew, from one list ────────────────────────

KEYS = ["KGAT_" + "a1b2c3d4e5f6a7b8", "hf_" + "A" * 30, "AIza" + "B" * 35, "xoxb-" + "1234567890-abcdef",
        "ghu_" + "C" * 36, "ghr_" + "D" * 36]


def test_scrub_masks_every_known_key_format():
    from app.core import scrub

    for k in KEYS:
        out = scrub.scrub(f"the key is {k} ok")
        assert k not in out and scrub.MASK in out, k
        assert [s["value"] for s in scrub.secret_spans(f"sent {k}")] == [k], k


def test_share_uses_the_scrub_list():
    from app.core import scrub, share

    assert all(rx in share._SECRETS for rx in scrub.TOKEN_PATTERNS)
    clean = share.scrubber(user="nobody", home="/no/such/home")
    for k in KEYS:
        assert k not in clean(f"x {k} y"), k


# ── #8: the Kaggle URL (token in its path) never reaches a command the model runs ───────────────────────────────

def test_child_env_drops_an_ollama_host_with_a_token_path():
    from app.core import scrub

    env = scrub.child_env({"OLLAMA_HOST": "https://x.trycloudflare.com/s3cr3tT0ken", "PATH": "p"})
    assert "OLLAMA_HOST" not in env and env["PATH"] == "p"
    for plain in ("http://127.0.0.1:11434", "127.0.0.1:11434", "http://localhost:11434/"):
        assert scrub.child_env({"OLLAMA_HOST": plain})["OLLAMA_HOST"] == plain
