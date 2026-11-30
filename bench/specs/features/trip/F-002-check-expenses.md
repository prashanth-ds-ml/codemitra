# Feature F-002: check expenses before they are counted
Status: not started

## Goal
A wrong expense (a negative amount, a payer who is not on the trip) is reported with a clear message instead of silently skewing everyone's balance.

## Out of scope
- changes to the Streamlit app or the database code
- any new library

## Criteria
- AC-1: `validate_expense(expense, participants)` in `src/trip_splitter/utils.py` returns a list of error messages, empty for a good expense: `amount` must be an int or float above 0, `paid_by` must be one of the participants, and `included`, when it is given, must be a non-empty list of participants · check: `python -m pytest -q tests/test_ac1_validate_expense.py`
- AC-2: `compute_aggregates` (and so `compute_balances`) raises `ValueError` with the first message from `validate_expense` as its text when an expense is not valid; good expenses give the same results as before · check: `python -m pytest -q tests/test_ac2_aggregates_validate.py`
- AC-3: each message says which field is wrong · check: you check

## Needs
- none

## Tasks

### T1: check one expense
- Files: `tests/test_ac1_validate_expense.py`, `src/trip_splitter/utils.py`
- Criteria: AC-1
- Do: first write the test (a good expense gives `[]`; amount 0, amount -5, amount "abc", a payer who is not on the trip, an empty `included` and an `included` with an unknown name each give at least one message), then add `validate_expense`.
- Done when: `python -m pytest -q tests/test_ac1_validate_expense.py` passes
- Needs: -

### T2: refuse bad expenses in compute_aggregates
- Files: `tests/test_ac2_aggregates_validate.py`, `src/trip_splitter/utils.py`
- Criteria: AC-2
- Do: first write the test (a negative amount makes `compute_aggregates` raise `ValueError`; a list of good expenses gives the same totals as before), then make `compute_aggregates` call `validate_expense` on each expense before it counts it.
- Done when: `python -m pytest -q tests/test_ac2_aggregates_validate.py` passes
- Needs: T1
