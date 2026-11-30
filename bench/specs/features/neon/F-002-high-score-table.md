# Feature F-002: a top-5 high score table
Status: not started

## Goal
The game keeps only one high score. Keep the five best, with names, in a file, so a title screen can show them.

## Out of scope
- drawing the table on screen and the game loop
- any new library

## Criteria
- AC-1: `add_score(table, name, score)` in a new `scores.py` returns a new list of `{"name": ..., "score": ...}` dicts, best first, at most 5; a score equal to one already in the table goes below it; the name is stripped, upper-cased and cut to 3 letters; the given table is not changed · check: `python -m pytest -q tests/test_ac1_add_score.py`
- AC-2: `load_table(path)` returns the table saved by `save_table(path, table)` (JSON); a missing file, or a file that does not hold such a table, gives `[]` · check: `python -m pytest -q tests/test_ac2_score_file.py`
- AC-3: `format_table(table)` in `scores.py` returns one line per entry like `1. ASH  1200`: the rank, a dot and a space, the name padded with spaces to 3 letters, two spaces, the score · check: `python -m pytest -q tests/test_ac3_format_table.py`

## Needs
- none

## Tasks

### T1: add a score
- Files: `tests/test_ac1_add_score.py`, `scores.py`
- Criteria: AC-1
- Do: first write the test (six scores keep the best five, best first; a tie goes below the older score; " asha " becomes "ASH"; the table passed in is unchanged), then write `scores.py` with `add_score`.
- Done when: `python -m pytest -q tests/test_ac1_add_score.py` passes
- Needs: -

### T2: the score file
- Files: `tests/test_ac2_score_file.py`, `scores.py`
- Criteria: AC-2
- Do: first write the test with pytest's `tmp_path` (save then load gives the same table; a missing file and a file with "not json" each give `[]`), then add `save_table` and `load_table`.
- Done when: `python -m pytest -q tests/test_ac2_score_file.py` passes
- Needs: T1

### T3: the table as text
- Files: `tests/test_ac3_format_table.py`, `scores.py`
- Criteria: AC-3
- Do: first write the test (`[{"name": "ASH", "score": 1200}, {"name": "AL", "score": 900}]` gives `["1. ASH  1200", "2. AL   900"]`; an empty table gives `[]`), then add `format_table`.
- Done when: `python -m pytest -q tests/test_ac3_format_table.py` passes
- Needs: T1
