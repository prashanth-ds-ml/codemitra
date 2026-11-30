import os
import sys

sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "src"), os.path.dirname(os.path.abspath(__file__))]
import trip_original as O  # noqa: E402
from trip_splitter import utils  # noqa: E402

people = ["A", "B", "C"]
_, _, owes, _ = utils.compute_aggregates([{"amount": 120, "paid_by": "C", "shares": {"A": 3, "B": 1}}], people)
assert abs(owes.get("A", 0) - 90) < 1e-6 and abs(owes.get("B", 0) - 30) < 1e-6 and abs(owes.get("C", 0)) < 1e-6, owes
_, bal, _, _, _ = utils.compute_balances([{"amount": 10, "paid_by": "A", "shares": {"A": 0.5, "B": 0.25, "C": 0.25}},
                                          {"amount": 30, "paid_by": "B", "included": ["B", "C"]}], people)
assert bal == {"A": 5.0, "B": 12.5, "C": -17.5}, bal

for amount, shares, want in [(1, {"X": 1, "Y": 1, "Z": 1}, [0.34, 0.33, 0.33]), (50, {"P": 1, "Q": 1}, [25.0, 25.0]),
                             (99.99, {"M": 2, "N": 1}, [66.66, 33.33]), (7, {"K": 1, "L": 5, "J": 1}, [1.0, 5.0, 1.0])]:
    got = utils.split_amount(amount, shares)
    assert list(got) == list(shares), (shares, got)
    assert all(abs(g - w) < 1e-9 for g, w in zip(got.values(), want)), (amount, shares, got, want)
    assert abs(sum(got.values()) - round(amount, 2)) < 1e-9, (amount, got)

O.same_aggregates(utils.compute_aggregates)
O.same_settlements(utils.optimize_settlements)
print("ok")
