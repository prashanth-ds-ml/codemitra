import os
import sys

sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "src"), os.path.dirname(os.path.abspath(__file__))]
import trip_original as O  # noqa: E402
from trip_splitter import utils  # noqa: E402

people = ["Asha", "Ravi", "Meena"]
good = [{"amount": 12.5, "paid_by": "Asha"}, {"amount": 300, "paid_by": "Meena", "included": ["Ravi", "Meena"]},
        {"amount": 1, "paid_by": "Ravi", "included": ["Ravi"], "category": "Tea"}]
for e in good:
    assert utils.validate_expense(e, people) == [], (e, utils.validate_expense(e, people))

bad = [{"amount": 0, "paid_by": "Asha"}, {"amount": -0.5, "paid_by": "Asha"}, {"amount": "abc", "paid_by": "Asha"},
       {"amount": None, "paid_by": "Asha"}, {"amount": 10, "paid_by": "Kiran"},
       {"amount": 10, "paid_by": "Asha", "included": []}, {"amount": 10, "paid_by": "Asha", "included": ["Asha", "Zoe"]}]
for e in bad:
    errs = utils.validate_expense(e, people)
    assert isinstance(errs, list) and errs and all(isinstance(m, str) and m for m in errs), (e, errs)

for e in bad:
    for fn in (utils.compute_aggregates, utils.compute_balances):
        try:
            fn(good + [e], people)
        except ValueError as exc:
            assert str(exc) == utils.validate_expense(e, people)[0], (e, str(exc))
        else:
            raise AssertionError(f"{fn.__name__} accepted {e}")

O.same_aggregates(utils.compute_aggregates)
O.same_settlements(utils.optimize_settlements)
print("ok")
