# The base project's functions as they were, so a hidden check can tell "unchanged" from "rewritten" (E-164).
# Not a check on its own: the trip checks import it.
from collections import defaultdict


def compute_aggregates(expenses, participants):
    participants = list(participants)
    person_spent, person_owes, category_spent = defaultdict(float), defaultdict(float), defaultdict(float)
    total = 0.0
    for e in expenses:
        amount = float(e["amount"])
        total += amount
        person_spent[e["paid_by"]] += amount
        category_spent[e.get("category", "Uncategorized")] += amount
        included = e.get("included", participants)
        if included:
            share = amount / len(included)
            for p in included:
                person_owes[p] += share
    return total, dict(person_spent), dict(person_owes), dict(category_spent)


def optimize_settlements(balances):
    creditors = dict(sorted({k: v for k, v in balances.items() if v > 0}.items(), key=lambda x: -x[1]))
    debtors = dict(sorted({k: -v for k, v in balances.items() if v < 0}.items(), key=lambda x: -x[1]))
    txns = []
    for d in debtors:
        for c in creditors:
            if debtors[d] <= 0:
                break
            if creditors[c] <= 0:
                continue
            amt = round(min(debtors[d], creditors[c]), 2)
            if amt > 0:
                txns.append((d, c, amt))
                debtors[d] = round(debtors[d] - amt, 2)
                creditors[c] = round(creditors[c] - amt, 2)
    return txns


TRIPS = [
    (["A", "B", "C", "D"], [{"amount": 40, "paid_by": "A"}, {"amount": 20, "paid_by": "B", "included": ["B", "C"]}]),
    (["Asha", "Ravi", "Meena"], [{"amount": 999.99, "paid_by": "Ravi", "category": "Food"},
                                  {"amount": 120, "paid_by": "Meena", "included": ["Asha", "Meena"]},
                                  {"amount": 45.5, "paid_by": "Asha", "category": "Taxi"}]),
    (["X", "Y"], []),
]
BALANCES = [{"A": 15, "B": 5, "C": -10, "D": -10}, {"A": -33.33, "B": 16.67, "C": 16.66},
            {"P": 0, "Q": 0}, {"A": 100, "B": -25, "C": -25, "D": -50}]


def same_aggregates(fn):
    for people, expenses in TRIPS:
        got, want = fn(expenses, people), compute_aggregates(expenses, people)
        assert abs(got[0] - want[0]) < 1e-9, ("total", people, got[0], want[0])
        for i in (1, 2, 3):
            keys = set(got[i]) | set(want[i])
            for k in keys:
                assert abs(got[i].get(k, 0) - want[i].get(k, 0)) < 1e-6, ("aggregates", i, k, got[i], want[i])


def same_settlements(fn):
    for b in BALANCES:
        assert [tuple(t) for t in fn(dict(b))] == optimize_settlements(dict(b)), ("optimize_settlements changed", b)
