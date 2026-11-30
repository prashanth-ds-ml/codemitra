import copy
import os
import sys
import tempfile

sys.path.insert(0, os.getcwd())
import scores  # noqa: E402

t = []
for name, s in [("ravi", 500), ("  meena ", 900), ("asha", 700), ("Om", 100), ("kiran", 700), ("zoe", 300),
                ("Lee", 50)]:
    before = copy.deepcopy(t)
    t2 = scores.add_score(t, name, s)
    assert t == before, "the table passed in was changed"
    t = t2
assert t == [{"name": "MEE", "score": 900}, {"name": "ASH", "score": 700}, {"name": "KIR", "score": 700},
             {"name": "RAV", "score": 500}, {"name": "ZOE", "score": 300}], t
assert scores.add_score(t, "x", 10) == t, "a score below the table should not get in"
assert scores.add_score([], "bo", 5) == [{"name": "BO", "score": 5}]

with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "table.json")
    scores.save_table(p, t)
    assert scores.load_table(p) == t
    assert scores.load_table(os.path.join(tmp, "nope.json")) == []
    for junk in ["not json", "{\"a\": 1}", "[1, 2]", ""]:
        with open(p, "w", encoding="utf-8") as f:
            f.write(junk)
        assert scores.load_table(p) == [], junk

assert scores.format_table(t[:2] + [{"name": "BO", "score": 5}]) == ["1. MEE  900", "2. ASH  700", "3. BO   5"], \
    scores.format_table(t[:2] + [{"name": "BO", "score": 5}])
assert scores.format_table([]) == []
print("ok")
