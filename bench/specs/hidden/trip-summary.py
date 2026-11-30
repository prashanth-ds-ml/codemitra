import csv
import io
import json
import os
import sys
import tempfile

sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "src"), os.path.dirname(os.path.abspath(__file__))]
import trip_original as O  # noqa: E402
from trip_splitter import utils  # noqa: E402

# AC-1
rows = list(csv.reader(io.StringIO(utils.settlements_to_csv([("C", "A", 20), ("D", "A", 10.5)]))))
assert rows == [["from", "to", "amount"], ["C", "A", "20.00"], ["D", "A", "10.50"]], rows
assert list(csv.reader(io.StringIO(utils.settlements_to_csv([])))) == [["from", "to", "amount"]]

# AC-2
people = ["Asha", "Ravi", "Meena"]
expenses = [{"amount": 90, "paid_by": "Asha"}, {"amount": 50, "paid_by": "Ravi", "included": ["Ravi", "Meena"]}]
s = utils.person_summary(expenses, people)
assert [r["name"] for r in s] == people, s
want = {"Asha": (90, 30, 60), "Ravi": (50, 55, -5), "Meena": (0, 55, -55)}
for r in s:
    sp, ow, bal = want[r["name"]]
    assert abs(r["spent"] - sp) < 0.01 and abs(r["owes"] - ow) < 0.01 and abs(r["balance"] - bal) < 0.01, r

# AC-3: the command, through typer's runner
from typer.testing import CliRunner  # noqa: E402

from trip_splitter.cli import app  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    src = os.path.join(tmp, "trip.json")
    out = os.path.join(tmp, "settle.csv")
    with open(src, "w", encoding="utf-8") as f:
        json.dump({"participants": people, "expenses": expenses}, f)
    res = CliRunner().invoke(app, ["summary", src, "--out", out])
    assert res.exit_code == 0, res.output
    for name in people:
        assert name in res.output, res.output
    with open(out, encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["from", "to", "amount"], rows
    assert sorted(rows[1:]) == [["Meena", "Asha", "55.00"], ["Ravi", "Asha", "5.00"]], rows

# nothing else changed
O.same_aggregates(utils.compute_aggregates)
O.same_settlements(utils.optimize_settlements)
assert "run" in [c.name or c.callback.__name__ for c in app.registered_commands], "the run command is gone"
print("ok")
