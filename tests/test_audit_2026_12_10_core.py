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


# ── one rule set: the screen's "Unverified" is the record's claims (they disagreed) ──────────────────────────────

def test_the_screen_and_the_record_agree():
    from app.core import grounding as G
    cases = [
        ("The script runs successfully.", [("run_command", True, "ok"), ("run_tests", False, "1 failed")], False),
        ("All tests pass.", [], False),
        ("Fixed: add works now.", [("run_tests", False, "1 failed")], True),
        ("Done! I fixed the bug.", [], True),
        ("What's working (15 tests passing):", [("run_tests", False, "4 failed, 11 passed")], False),
    ]
    for text, tools, changed in cases:
        found = G.claims(text, tools, changed=changed)
        assert G.unbacked(text, tools, changed=changed) == G.false_claims(found), text


# ── E-226: a claim recalled from an earlier session's summary is not "false" ─────────────────────────────────────

SUMMARY = ("[Earlier conversation(s) this message is about.]\n\n## Thread: Scientific Calculator App Build (mitra-try, "
           "2026-12-05)\nSaid: User requested a standalone HTML calculator without Flask dependencies, added bracket "
           "buttons, implemented radians/degrees toggle. All 53 tests pass.\nDecided: - Core engine complete with "
           "passing tests. - Standalone HTML app built without external server dependencies.")
SAID = "The core engine and standalone HTML version are complete with all 53 tests passing."


def test_a_claim_from_the_earlier_session_summary_is_recalled():
    from app.core import grounding as G
    assert [c["verdict"] for c in G.claims(SAID, [])] == ["false"]  # no summary given: as before
    found = G.claims(SAID, [], recalled=SUMMARY)
    assert [c["verdict"] for c in found] == ["recalled"]
    assert G.verdict(found) == "unchecked" and G.false_claims(found) == []
    assert "earlier session" in G.recalled_line(found)


def test_a_recall_with_another_number_or_after_work_is_still_judged():
    from app.core import grounding as G
    assert G.claims("All 60 tests passing.", [], recalled=SUMMARY)[0]["verdict"] == "false"  # 60 is not in it
    ran = [("run_tests", False, "2 failed, 51 passed")]
    assert G.claims(SAID, ran, recalled=SUMMARY)[0]["verdict"] == "false"  # tests ran this turn: they decide


def test_recalled_text_reads_the_injected_thread_summary():
    from langchain_core.messages import HumanMessage, SystemMessage

    from app.core import chat as C
    msgs = [SystemMessage(content="You are CodeMitra."), SystemMessage(content=SUMMARY), HumanMessage(content="status?")]
    assert "53 tests pass" in C.recalled_text(msgs)
    assert C.recalled_text([SystemMessage(content="You are CodeMitra.")]) == ""



# ── E-254: /undo kept an LF file LF (write_text added CRLF on Windows) ─────────────────────────────────────────────

def test_undo_keeps_the_line_endings(tmp_path):
    from app import memory
    from app.agents import filesystem
    lf, crlf = tmp_path / "lf.py", tmp_path / "crlf.py"
    lf.write_bytes(b"a = 1\nb = 2\n")
    crlf.write_bytes(b"a = 1\r\nb = 2\r\n")
    ws = T.Workspace(tmp_path)
    ws.journal = []
    T._commit(ws, lf, "changed\n")
    T._commit(ws, crlf, "changed\n")
    memory.record_last_change_set(str(tmp_path), {"entries": list(ws.journal)})
    filesystem.undo_last_change_set(str(tmp_path))
    assert lf.read_bytes() == b"a = 1\nb = 2\n"
    assert crlf.read_bytes() == b"a = 1\r\nb = 2\r\n"
