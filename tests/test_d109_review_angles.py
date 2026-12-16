"""D-109 C3 (Qwen Code Q17): /review walks three angles, one call each, every finding with a failure scenario, and
says which angles it walked."""
from types import SimpleNamespace

from app.agents import reviewer as R
from app.prompts import REVIEWER_SYSTEM_PROMPT


class Angles:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    def invoke(self, messages):
        self.seen.append(messages[-1].content)
        return SimpleNamespace(content=self.replies.pop(0), usage_metadata={"input_tokens": 10, "output_tokens": 2})


DIFF = "--- a/pay.py\n+++ b/pay.py\n-    if amount <= 0:\n-        raise ValueError\n+    return amount * rate\n"


def test_three_angles_one_call_each_and_the_walked_line():
    llm = Angles(["`pay.py`: `rate` may be None → TypeError on `pay(5)`.", R.NO_ISSUES,
                  R.NO_ISSUES])
    res = R.run(llm, "Review the current changes", DIFF, source="current git diff")
    assert len(llm.seen) == 3 and res.ok
    assert [a for a, _ in R.ANGLES] == ["Line by line", "Removed behaviour", "Python pitfalls"]
    for (angle, _), prompt in zip(R.ANGLES, llm.seen):
        assert f"Review angle: {angle}." in prompt and DIFF in prompt
    assert "### Line by line\n`pay.py`" in res.summary and "### Removed behaviour" not in res.summary  # clean: no section
    assert res.summary.endswith("Angles walked: Line by line, Removed behaviour, Python pitfalls.")
    assert (res.tokens_in, res.tokens_out) == (30, 6)
    assert "failure scenario" in REVIEWER_SYSTEM_PROMPT


def test_an_angle_with_no_answer_is_named_and_the_review_is_not_ok():
    res = R.run(Angles(["x breaks on empty input → IndexError.", "", R.NO_ISSUES]), "r", DIFF)
    assert not res.ok and "### Removed behaviour\n✗ no answer" in res.summary
    assert "Angles walked: Line by line, Python pitfalls. Not walked (no answer): Removed behaviour" in res.summary
    empty = R.run(Angles(["", "", ""]), "r", DIFF)
    assert not empty.ok and empty.summary.startswith("✗ The reviewer gave no answer")
