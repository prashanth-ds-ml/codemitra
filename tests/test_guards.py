"""D-094 B1/C1/C2: the guards in app/core/guards.py, checked on the real runaway thinking of the 2026-12-02 Polyglot
run (E-200) and on normal thinking from the same run."""
import json
import time
from pathlib import Path

import pytest

from app.core.guards import Progress, RepetitionDetector, ToolCycleDetector, canonical_call

FIX = Path(__file__).parent / "fixtures" / "guards"
WORK = Path(__file__).resolve().parents[2] / ".polyglot-work-codemitra"


def _rows(name: str) -> list[dict]:
    return [json.loads(x) for x in (FIX / name).read_text(encoding="utf-8").splitlines() if x.strip()]


def _stream(text: str, step: int = 4, det: RepetitionDetector | None = None) -> RepetitionDetector:
    """Feed as a model streams: a few characters at a time."""
    d = det or RepetitionDetector()
    for i in range(0, len(text), step):
        if d.feed(text[i:i + step]):
            break
    return d


# ── B1 on real data ──────────────────────────────────────────────────────────────────────────────────────────

def test_every_runaway_thinking_block_is_caught_before_it_ends():
    rows = _rows("runaways.jsonl")
    assert len(rows) == 13 and all(r["gen_tokens"] >= 8192 for r in rows)
    at = []
    for r in rows:
        d = _stream(r["thinking"])
        assert d.detected, f"{r['exercise']} {r['try']} call {r['call']} not caught"
        assert d.offset == r["detected_at"] and d.offset < r["full_chars"]
        assert d.detail and len(d.detail) < 150
        at.append(d.offset)
    at.sort()
    assert at[len(at) // 2] <= 13000 and at[-1] <= 27000  # median 12,272; max 26,732 of ~33,000 chars


@pytest.mark.parametrize("step", [1, 7, 64])
def test_detection_does_not_depend_on_how_the_text_is_split(step):
    r = _rows("runaways.jsonl")[1]  # book-store: the same "Let me try this algorithm: 1. ... 2. ..." again and again
    assert _stream(r["thinking"], step=step).offset == pytest.approx(r["detected_at"], abs=64)


def test_no_false_alarm_on_normal_thinking_and_answers_with_code_and_lists():
    rows = _rows("normal.jsonl")
    thinking = [r for r in rows if r["kind"] == "thinking"]
    assert len(thinking) >= 30 and sum("```" in r["text"] for r in rows) >= 15
    for r in rows:
        d = _stream(r["text"])
        assert not d.detected, f"{r['exercise']} {r['try']} call {r['call']}: {d.detail}"


@pytest.mark.skipif(not WORK.is_dir(), reason="the 2026-12-02 Polyglot workspaces are not on this machine")
def test_all_normal_thinking_in_the_run_at_most_one_flag():
    """480 normal thinking blocks; the one flag is forth try2 call 30: 7,646 tokens of thinking, no answer, no tool
    call (a runaway that stopped just under the cap)."""
    flags = []
    for f in sorted(WORK.glob("codemitra-*/.codemitra/traces/try*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r.get("kind") != "call" or (r.get("gen_tokens") or 0) >= 8192:
                continue
            if _stream(r["reply"].get("thinking") or "", step=16).detected:
                flags.append((f.parts[-4], f.stem, r.get("id"), r.get("gen_tokens"), r["reply"].get("content")))
    assert len(flags) <= 1, flags
    for _, _, _, gen, content in flags:
        assert gen > 7000 and not content


# ── B1 rules ────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_short_chant_is_caught_by_geminis_rule():
    d = _stream("I will check the tests first. " + "Wait, let me re-read the test. " * 30)
    assert d.detected and d.rule == "short" and "re-read the test" in d.detail
    assert d.chars == d.offset and d.chars < 31 * 31


def test_a_long_paragraph_copied_a_third_time_is_caught_by_the_long_rule():
    para = ("Let me think about the scoring again. A strike scores ten plus the next two rolls, and a spare scores ten "
            "plus the next roll; the tenth frame may have one or two bonus rolls depending on what happened, and "
            "validation must not reject a bonus roll that is legal. I keep getting this wrong, so I will trace the "
            "test case by hand once more before I change the code. ")
    assert len(para) > 300
    d = _stream("Start. " + para + para)
    assert not d.detected, "a second copy is allowed (quoting)"
    d = _stream("Start. " + para * 3)
    assert d.detected and d.rule == "long"


def test_a_list_whose_items_share_a_prefix_is_not_a_loop():
    text = "".join(f"- assert evaluate(['1 2 3 4 5 +']) == [{i}, {i + 1}, {i * 7 % 13}, {i * i}]\n"
                   for i in range(60))
    assert not _stream("The tests are:\n" + text).detected


def test_repeated_code_inside_fences_is_not_analysed():
    block = "```python\n" + "    if frame == 10:\n        score += roll\n" * 40 + "```\n"
    d = _stream(("Here is the loop:\n" + block + "Now the next part. ") * 3)
    assert not d.detected and d.analysed < 200


def test_a_fence_split_over_two_tokens_still_opens_and_closes():
    d = RepetitionDetector()
    for piece in ["Code: `", "`", "`py\n", "x = 1\n" * 200, "``", "`\nDone."]:
        d.feed(piece)
    assert not d.detected and d.analysed == len("Code: ") + len("\nDone.")


def test_reset_clears_everything_and_chars_counts_all_fed_text():
    d = _stream("again and again " * 100)
    assert d.detected and d.feed("more") is True
    d.reset()
    assert not d.detected and d.chars == 0 and d.detail == "" and d.analysed == 0
    d.feed("```x``` hello")
    assert d.chars == 13 and d.analysed == len(" hello")


def test_it_is_cheap_enough_to_call_on_every_token():
    text = "".join(f"Line {i}: the value is {i * 37 % 101} and the note is {i * 13 % 17}.\n" for i in range(3000))
    t0 = time.perf_counter()
    d = _stream(text, step=3)
    took = time.perf_counter() - t0
    assert not d.detected and len(text) > 100_000 and took < 5, took  # ~8 us a character here


# ── C1 ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_same_call_counts_up_and_a_different_call_resets_it():
    t = ToolCycleDetector()
    assert [t.add("run_tests", {}) for _ in range(3)] == [1, 2, 3]
    assert t.add("read_file", {"path": "a.py"}) == 1
    assert t.add("read_file", {"path": "b.py"}) == 1, "other arguments are another call"


def test_a_cycle_of_two_to_five_calls_counts_its_repeats():
    t = ToolCycleDetector()
    seq = [("read_file", {"path": "x.py", "start": 1}), ("run_tests", {})] * 3
    assert [t.add(n, a) for n, a in seq] == [1, 1, 1, 2, 2, 3]
    assert t.detail == "read_file -> run_tests repeated 3 times"
    t = ToolCycleDetector()
    abc = [("a", {}), ("b", {}), ("c", {"k": [1, 2]})] * 2
    assert [t.add(n, a) for n, a in abc][-1] == 2
    t = ToolCycleDetector(max_cycle=2)
    assert [t.add(n, a) for n, a in abc][-1] == 1, "a cycle longer than max_cycle is not counted"


def test_argument_order_does_not_matter_and_the_window_limits_the_count():
    assert canonical_call("f", {"a": 1, "b": 2}) == canonical_call("f", {"b": 2, "a": 1})
    t = ToolCycleDetector(window=4)
    assert [t.add("ls", None) for _ in range(6)][-1] == 4
    t.reset()
    assert t.add("ls", None) == 1 and t.detail == ""


# ── C2 ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_progress_is_a_new_best_passed_or_a_new_lowest_failed():
    p = Progress()
    p.note_call()
    p.note_call()
    assert p.calls_since_progress == 2
    assert p.note_tests(3, 4) and p.calls_since_progress == 0
    p.note_call()
    assert not p.note_tests(3, 4) and p.calls_since_progress == 1
    p.note_call()
    assert not p.note_tests(2, 5), "worse is not progress"
    assert p.calls_since_progress == 2
    assert p.note_tests(None, 3) and p.calls_since_progress == 0, "fewer failures alone is progress"
    p.note_call()
    assert p.note_tests(4, None) and p.calls_since_progress == 0
    assert not p.note_tests(None, None)
