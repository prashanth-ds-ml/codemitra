"""D-098 / E-209: CodeMitra learns only from signals you reviewed, and never starts learning by itself.

Live 2026-12-05: leaving the chat started `improve --chat` in the background; it took the newest 12 signals of all
time (only 4 new, all from the calculator session broken by E-208) and proposed "when the user says 'why dont', act
without asking": a rule learned from a bug. These cases are that session's shape."""
import json

from app import main
from app.core import harness as H
from app.core import improve_chat as IC
from app.core import signal_review as SR
from tests.test_improve_chat import BASE, FAILED, Proposer, Scores, _row, _rule, _run


def _rows_to(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return path


def _calculator(tmp_path):
    """Turn 16 ran 7 failing tools (other projects' tests); turn 17's "why dont you..." made it an unhappy signal.
    Turn 3 had a plain /bad with your note and no trouble."""
    return _rows_to(tmp_path / "mitra-try-54b64f" / "chat-20261204.jsonl", [
        {"t": 100.0, "kind": "turn_start", "turn": 3, "user": "can you tell me what is the scope of this calculator"},
        {"t": 101.0, "kind": "turn_end", "turn": 3, "text": "The scope covers basic arithmetic. " * 20},
        {"t": 102.0, "kind": "feedback", "of_turn": 3, "verdict": "bad", "note": "too long, answer in 3 lines"},
        {"t": 200.0, "kind": "turn_start", "turn": 16, "user": "start implementing"},
        *[{"t": 201.0 + i, "kind": "tool", "turn": 16, "name": "run_tests", "ok": False} for i in range(7)],
        {"t": 209.0, "kind": "turn_end", "turn": 16, "text": "The tests are failing because ..."},
        {"t": 300.0, "kind": "turn_start", "turn": 17, "user": "why dont you create a new folder and setup everything"},
        {"t": 300.5, "kind": "signal", "of_turn": 16, "signal": "unhappy", "why": "why dont", "auto": True},
        {"t": 301.0, "kind": "turn_end", "turn": 17, "text": "Good idea. Shall I?"},
    ])


# ── 1. candidates carry what you need to judge them ─────────────────────────────────────────────────────────────

def test_a_signal_after_failing_tools_is_flagged_as_probably_a_bug(tmp_path):
    rec = _calculator(tmp_path)
    by = {c["signal"]: c for c in SR.candidates([rec])}
    assert set(by) == {"bad", "unhappy"}
    assert by["unhappy"]["trouble"] == 7 and "run_tests ×7" in by["unhappy"]["trouble_text"]
    assert by["unhappy"]["detected"] and SR.suggest(by["unhappy"]) == "bug"
    assert by["bad"]["trouble"] == 0 and SR.suggest(by["bad"]) == "learn"       # your own judgement, clean turn
    assert "probably CodeMitra's code" in SR.describe(by["unhappy"])
    clean_guess = {**by["unhappy"], "trouble": 0}
    assert SR.suggest(clean_guess) == "skip"                                       # a regex guessed it: you decide


def test_one_conversation_in_two_places_is_one_signal(tmp_path):
    rec = _calculator(tmp_path)
    copy = _rows_to(tmp_path / "store" / "mitra-try-54b64f" / "chat-20261204.jsonl",
                    [json.loads(x) for x in rec.read_text(encoding="utf-8").splitlines()])
    assert len(SR.candidates([rec, copy])) == 2


# ── 2. a round learns only from what you marked learn, once ─────────────────────────────────────────────────────

def test_an_unreviewed_signal_teaches_nothing(tmp_path):
    rec = _calculator(tmp_path)
    p = Proposer(_rule("When the user says why dont, act without asking."))
    entry = _run(p, Scores(), None, files=[rec], dry_run=True)
    assert entry["result"] == "skipped" and p.seen == []                        # the live round: never proposed


def test_only_learn_reaches_the_proposer_and_a_kept_rule_uses_it_up(tmp_path):
    rec = _calculator(tmp_path)
    by = {c["signal"]: c for c in SR.candidates([rec])}
    SR.mark([by["bad"]["key"]], "learn")
    SR.mark([by["unhappy"]["key"]], "bug")
    p = Proposer(_rule("When the user asks about scope, answer in three lines."))
    entry = _run(p, Scores(BASE, {**BASE, "behaviour": [9, 10]}), _row(BASE, FAILED), files=[rec])
    assert entry["result"] == "kept" and entry["evidence"]["signals"] == 1
    shown = "\n".join(str(m) for m in p.seen)
    assert "too long, answer in 3 lines" in shown and "why dont you create" not in shown   # the bug never shown
    assert entry["used_signals"] == [by["bad"]["key"]]
    assert SR.status(by["bad"]["key"]) == "used" and SR.load_state()[by["bad"]["key"]]["rule_version"] == 1
    assert IC.learnable([rec]) == []                                            # never taught twice
    assert [c["key"] for c in SR.bugs([rec])] == [by["unhappy"]["key"]]


def test_a_dropped_rule_leaves_the_evidence_for_the_next_round(tmp_path):
    rec = _calculator(tmp_path)
    [bad] = [c for c in SR.candidates([rec]) if c["signal"] == "bad"]
    SR.mark([bad["key"]], "learn")
    entry = _run(Proposer(_rule("When asked, be brief.")), Scores(BASE, BASE), _row(BASE, FAILED), files=[rec])
    assert entry["result"] == "dropped" and SR.status(bad["key"]) == "learn"


def test_a_revert_reopens_the_evidence_of_the_rules_it_takes_back(tmp_path):
    rec = _calculator(tmp_path)
    [bad] = [c for c in SR.candidates([rec]) if c["signal"] == "bad"]
    SR.mark([bad["key"]], "learn")
    _run(Proposer(_rule("When asked about scope, answer in three lines.")), Scores(BASE, {**BASE, "behaviour": [9, 10]}),
         _row(BASE, FAILED), files=[rec])
    assert SR.status(bad["key"]) == "used"
    assert SR.reopen_after(1) == 0 and SR.status(bad["key"]) == "used"          # v1 keeps its rule
    assert SR.reopen_after(0) == 1 and SR.status(bad["key"]) == "learn"


def test_the_harness_revert_command_reopens_them(tmp_path, monkeypatch):
    rec = _calculator(tmp_path)
    [bad] = [c for c in SR.candidates([rec]) if c["signal"] == "bad"]
    SR.mark([bad["key"]], "learn")
    _run(Proposer(_rule("When asked about scope, answer in three lines.")), Scores(BASE, {**BASE, "behaviour": [9, 10]}),
         _row(BASE, FAILED), files=[rec])
    said = []
    monkeypatch.setattr(main.console, "print", lambda *a, **k: said.append(" ".join(str(x) for x in a)))
    main.cmd_harness("revert", 0)
    assert H.load().rules == [] and SR.status(bad["key"]) == "learn"
    assert any("1 signal(s) the removed rules learned from are learnable again" in s for s in said)


# ── 3. the review: you decide, quit keeps the rest ──────────────────────────────────────────────────────────────

def test_the_review_records_your_answers_and_quit_keeps_the_rest(tmp_path, monkeypatch):
    rec = _calculator(tmp_path)
    monkeypatch.setattr(main.console, "print", lambda *a, **k: None)
    defaults = []

    def ask(q, default):
        defaults.append(default)
        return "b"                                                              # newest first: the unhappy one
    done = main._review_signals(files=[rec], ask=lambda q, d: ask(q, d) if not defaults else "q")
    assert done == {"learn": 0, "bug": 1, "skip": 0, "left": 1} and defaults == ["bug"]
    [left] = SR.unreviewed([rec])
    assert left["signal"] == "bad"
    done = main._review_signals(files=[rec], ask=lambda q, d: d)               # Enter on each: the suggestion
    assert done["learn"] == 1 and SR.unreviewed([rec]) == [] and len(IC.learnable([rec])) == 1


def test_an_answer_that_is_not_a_choice_is_asked_again(tmp_path, monkeypatch):
    rec = _calculator(tmp_path)
    monkeypatch.setattr(main.console, "print", lambda *a, **k: None)
    answers = iter(["maybe", "", "s", "x", "s"])
    done = main._review_signals(files=[rec], ask=lambda q, d: next(answers))
    assert done["skip"] == 2 and SR.counts([rec])["skip"] == 2


# ── 4. CodeMitra never starts learning by itself ────────────────────────────────────────────────────────────────

def test_nothing_starts_a_round_in_the_background():
    assert not hasattr(IC, "start_auto") and not hasattr(IC, "auto_due") and not hasattr(IC, "auto_running")
    src = open(main.__file__, encoding="utf-8").read()
    assert "start_auto" not in src and '"improve", "--chat"' not in src


def test_the_state_survives_and_a_broken_file_starts_empty(tmp_path):
    SR.mark(["1.0:bad"], "skip")
    assert SR.status("1.0:bad") == "skip" and SR.status("2.0:bad") == "new"
    SR.state_path().write_text("{not json", encoding="utf-8")
    assert SR.load_state() == {} and SR.status("1.0:bad") == "new"
    try:
        SR.mark(["1.0:bad"], "maybe")
    except ValueError as exc:
        assert "status must be one of" in str(exc)
    else:
        raise AssertionError("an unknown status was accepted")
