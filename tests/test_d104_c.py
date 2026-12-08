"""D-104 C (P17): the About-you and mail notes leave the phased chat's system prompt and come with a message that
asks for them, in the decide call and in the phase after it."""
from langchain_core.messages import AIMessage

from app.core import chat as C
from app.core import knowledge as KN
from tests.test_chat_core import tc
from tests.test_phased import Seen, _msgs, _rows, _session


class Watch(Seen):
    """Seen that also keeps every message list it was called with."""

    def __init__(self, *replies):
        super().__init__(*replies)
        self.asked = []

    def stream(self, messages):
        self.asked.append([str(m.content) for m in messages])
        yield from super().stream(messages)


def test_the_phased_prompt_has_the_pointer_not_the_blocks():
    assert KN.ABOUT not in C.PHASED_PROMPT and KN.MAIL not in C.PHASED_PROMPT
    assert "Subject:' line" not in C.PHASED_PROMPT and KN.POINTER in C.PHASED_PROMPT
    assert len(C.PHASED_PROMPT) < len(C.ONE_PROMPT) - 1200          # ~1,700 characters off every phased call
    assert C.ABOUT_CODEMITRA == KN.ABOUT and KN.ABOUT in C.ONE_PROMPT   # `one` (no per-message notes) keeps it


def test_the_notes_are_picked_by_words_and_narrowly():
    assert [n for n, _ in KN.notes_for("what can you do?")] == ["about"]
    assert [n for n, _ in KN.notes_for("tell me about yourself")] == ["about"]
    assert [n for n, _ in KN.notes_for("draft a mail to Ravi about the invoice")] == ["mail"]
    assert [n for n, _ in KN.notes_for("write a whatsapp message to the team")] == ["mail"]
    assert KN.notes_for("can you fix the failing test in game.py") == []   # "can you" alone is not about CodeMitra
    assert KN.notes_for("add a score to the snake game") == []
    assert KN.notes_for("hi mitra") == [] and KN.notes_for("hi codemitra, how is it going") == []   # a name is a greeting
    assert [n for n, _ in KN.notes_for("what is codemitra?")] == ["about"]
    assert KN.notes_for("good what about you") == []                # small talk, not a question about CodeMitra
    assert [n for n, _ in KN.notes_for("do you know about you?")] == ["about"]


def test_a_question_about_codemitra_gets_the_about_note_in_the_decide_call(tmp_path):
    m = Watch(AIMessage(content="I can read and change your code and run the tests."))
    s = _session(tmp_path, m)
    s.phased(_msgs("what can you do?"))
    decide = "\n".join(m.asked[0])
    assert "## About you (CodeMitra)" in decide and "Not built yet" in decide
    assert [r["names"] for r in _rows(s) if r["kind"] == "knowledge"] == [["about"]]


def test_a_mail_request_gets_the_mail_note_and_other_talk_gets_neither(tmp_path):
    m = Watch(AIMessage(content="Subject: Invoice\n\nHi Ravi,"), AIMessage(content="Both work."))
    s = _session(tmp_path, m)
    s.phased(_msgs("draft a mail to Ravi about the invoice"))
    assert "## Drafting a mail or message" in "\n".join(m.asked[0])
    s.phased(_msgs("either the game or a web app"))
    later = "\n".join(m.asked[1])
    assert "## Drafting a mail or message" not in later and "## About you (CodeMitra)" not in later


def test_the_note_also_reaches_the_phase_after_the_decide_call(tmp_path):
    m = Watch(AIMessage(content="", tool_calls=[tc("make_change", 1, what="save the mail to ravi.txt")]),
              AIMessage(content="Saved."))
    s = _session(tmp_path, m)
    s.phased(_msgs("draft a mail to Ravi and save it to ravi.txt"))
    assert len(m.asked) >= 2 and "## Drafting a mail or message" in "\n".join(m.asked[1])
