"""bench/report_g1.py: the README numbers come from the raw rows, counted the way specbench counts them."""
import json

from bench import report_g1 as R
from bench import specbench as S


def _row(item, repeat, passed, claimed, **kw):
    return {"item": item, "split": "learn", "kind": "skill", "repeat": repeat, "passed": passed,
            "claimed": claimed, "seconds": 60.0 * (repeat + 1), "tokens": 1000 * (repeat + 1), **kw}


def _arm(tmp_path, name, rows):
    f = tmp_path / f"{name}.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows) + json.dumps({"summary": {}}) + "\n", encoding="utf-8")
    return S.read_rows(f)


def test_wilson_matches_known_values():
    lo, hi = R.wilson(5, 10)
    assert round(lo, 3) == 0.237 and round(hi, 3) == 0.763
    assert R.wilson(0, 0) == (0.0, 0.0)
    assert R.wilson(0, 10)[0] == 0.0 and round(R.wilson(10, 10)[1], 9) == 1.0


def test_sign_test_two_sided():
    assert R.sign_test(0, 0) == 1.0
    assert round(R.sign_test(5, 4), 2) == 1.0
    assert round(R.sign_test(8, 0), 4) == round(2 / 256, 4)


def test_arm_numbers_from_a_tiny_fixture(tmp_path):
    rows = _arm(tmp_path, "a", [
        _row("x", 1, True, True), _row("x", 2, True, True), _row("x", 3, False, True),    # one false done
        _row("y", 1, False, False), _row("y", 2, False, False),
        _row("y", 3, False, True, infra=True),        # a network-broken build is not counted
        _row("y", 3, True, False, ws="old"), _row("y", 3, False, False),   # a rebuilt build: the newest row counts
    ])
    s = R.arm_stats(rows)
    assert (s["items"], s["builds"], s["passed"]) == (2, 6, 2)
    assert round(s["pass1"], 3) == 0.333
    assert s["pass_at_k"] == 0.5 and s["pass_all_k"] == 0.0 and s["k"] == 3
    assert (s["claims"], s["false_done"]) == (3, 1)
    assert s["median_s"] == 180.0 and s["median_tokens"] == 3000
    lo, hi = s["cluster"]
    assert 0.0 <= lo <= s["pass1"] <= hi <= 1.0
    # the same builds and passes as specbench's own summary
    sm = S.summarize(rows)
    assert sm["runs"] == s["builds"] and sm["false_done"] == s["false_done"] and sm["claimed"] == s["claims"]


def test_paired_counts_wins_losses_ties(tmp_path):
    a = _arm(tmp_path, "a", [_row("x", 1, True, True), _row("y", 1, False, False), _row("z", 1, True, True)])
    b = _arm(tmp_path, "b", [_row("x", 1, False, True), _row("y", 1, True, True), _row("z", 1, True, True)])
    p = R.paired(a, b)
    assert (p["b_better"], p["a_better"], p["ties"]) == (1, 1, 1)
    text = R.report(a, b)
    assert "better on 1" in text and "pass@1" in text
