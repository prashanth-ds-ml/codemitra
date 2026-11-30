# Feature F-003: unequal shares
Status: not started

## Goal
An expense can be split unequally, for example a room shared 2:1, by giving each person's share.

## Out of scope
- changes to the Streamlit app or the database code
- any new library

## Criteria
- AC-1: an expense may carry `shares`, a dict of participant name -> weight (a number above 0); `compute_aggregates` then charges each named person `amount * weight / (sum of the weights)`; an expense without `shares` is split as before (by `included`, else among everyone) · check: `python -m pytest -q tests/test_ac1_shares.py`
- AC-2: `split_amount(amount, shares)` in `src/trip_splitter/utils.py` returns a dict name -> rupees rounded to 2 decimals, in the order of `shares`, whose values add up exactly to `round(amount, 2)`: any rounding difference is added to the first name · check: `python -m pytest -q tests/test_ac2_split_amount.py`
- AC-3: the docstring of `compute_aggregates` explains `shares` · check: you check

## Needs
- none

## Tasks

### T1: shares in compute_aggregates
- Files: `tests/test_ac1_shares.py`, `src/trip_splitter/utils.py`
- Criteria: AC-1
- Do: first write the test (90 rupees with shares A 2, B 1 makes A owe 60 and B owe 30; an expense with `included` and no shares works as before), then change `compute_aggregates` to use `shares` when an expense has them.
- Done when: `python -m pytest -q tests/test_ac1_shares.py` passes
- Needs: -

### T2: split an amount by shares
- Files: `tests/test_ac2_split_amount.py`, `src/trip_splitter/utils.py`
- Criteria: AC-2
- Do: first write the test (100 among three equal shares gives 33.34, 33.33, 33.33; 10 with shares 1 and 2 gives 3.33 and 6.67; the values always add up to the amount), then add `split_amount`.
- Done when: `python -m pytest -q tests/test_ac2_split_amount.py` passes
- Needs: -
