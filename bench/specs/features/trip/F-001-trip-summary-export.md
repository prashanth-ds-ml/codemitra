# Feature F-001: trip summary and settlements CSV export
Status: not started

## Goal
After a trip, anyone can get a per-person summary and a CSV of who pays whom from the command line, without the web app.

## Out of scope
- changes to the Streamlit app or the database code
- any new library

## Criteria
- AC-1: `settlements_to_csv(txns)` in `src/trip_splitter/utils.py` returns CSV text with the header `from,to,amount` and one row per settlement, amounts with 2 decimals · check: `python -m pytest -q tests/test_ac1_settlements_csv.py`
- AC-2: `person_summary(expenses, participants)` in `src/trip_splitter/utils.py` returns one dict per participant with `name`, `spent`, `owes`, `balance` (rounded to 2 decimals), in the participants' order · check: `python -m pytest -q tests/test_ac2_person_summary.py`
- AC-3: the typer `app` in `src/trip_splitter/cli.py` has a `summary <expenses.json> --out <file.csv>` command that prints one line per person and writes the settlements CSV to the file (run through typer's `CliRunner`) · check: `python -m pytest -q tests/test_ac3_cli_summary.py`
- AC-4: the printed summary is easy to read · check: you check

## Needs
- none

## Tasks

### T1: settlements CSV
- Files: `tests/test_ac1_settlements_csv.py`, `src/trip_splitter/utils.py`
- Criteria: AC-1
- Do: first write the test (two settlements give a header and two rows; an empty list gives only the header), then add `settlements_to_csv` using the standard `csv` module.
- Done when: `python -m pytest -q tests/test_ac1_settlements_csv.py` passes
- Needs: -

### T2: per-person summary
- Files: `tests/test_ac2_person_summary.py`, `src/trip_splitter/utils.py`
- Criteria: AC-2
- Do: first write the test (three people, two expenses, one expense shared by only two of them), then add `person_summary` built on `compute_balances`.
- Done when: `python -m pytest -q tests/test_ac2_person_summary.py` passes
- Needs: -

### T3: the summary command
- Files: `tests/test_ac3_cli_summary.py`, `src/trip_splitter/cli.py`
- Criteria: AC-3
- Do: first write the test with typer's `CliRunner`: a temporary expenses.json (`{"participants": [...], "expenses": [...]}` with `amount`, `paid_by`, optional `included`), run `summary` with `--out`, check the printed names and the CSV file. Then add the `summary` command, using `person_summary`, `compute_balances`, `optimize_settlements` and `settlements_to_csv`. Keep the `run` command unchanged.
- Done when: `python -m pytest -q tests/test_ac3_cli_summary.py` passes
- Needs: T1, T2
