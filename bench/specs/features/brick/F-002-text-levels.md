# Feature F-002: levels drawn as text
Status: not started

## Goal
The only level is a full 5 x 9 wall built in code. Let a level be drawn as text, with stronger bricks that need more hits.

## Out of scope
- `create_bricks`, drawing and the game loop in `brick_breaker.py` stay as they are
- any new library

## Criteria
- AC-1: `parse_level(text)` in a new `levels.py` reads lines of `.` (no brick) and `1` to `3` (a brick that needs that many hits), ignoring blank lines at the start and the end, and returns a list of `(row, col, hits)` in reading order; any other character, or a line longer than `BRICK_COLS`, raises `ValueError` · check: `python -m pytest -q tests/test_ac1_parse_level.py`
- AC-2: `build_bricks(text)` in `levels.py` returns a list of `Brick`s from `brick_breaker.py`, placed the way `create_bricks` places them (x = `BRICK_OFFSET_LEFT + col * (BRICK_WIDTH + 5)`, y = `BRICK_OFFSET_TOP + row * (BRICK_HEIGHT + 5)`), each with `health` set to its hits and the colour GREEN for 1, BLUE for 2, RED for 3 · check: `python -m pytest -q tests/test_ac2_build_bricks.py`
- AC-3: `levels.py` shows an example level in its docstring · check: you check

## Needs
- none

## Tasks

### T1: read a level
- Files: `tests/test_ac1_parse_level.py`, `levels.py`
- Criteria: AC-1
- Do: first write the test (`"1.2\n..3"` gives `[(0, 0, 1), (0, 2, 2), (1, 2, 3)]`; blank lines around it change nothing; `"1x"` and a line of 10 bricks raise `ValueError`), then write `levels.py` with `parse_level`.
- Done when: `python -m pytest -q tests/test_ac1_parse_level.py` passes
- Needs: -

### T2: bricks from a level
- Files: `tests/test_ac2_build_bricks.py`, `levels.py`
- Criteria: AC-2
- Do: first write the test (for `"1.2\n..3"`: three bricks, the first at `BRICK_OFFSET_LEFT, BRICK_OFFSET_TOP` with health 1 and GREEN, the last at column 2 of row 1 with health 3 and RED), then add `build_bricks`, importing `Brick` and the constants from `brick_breaker`.
- Done when: `python -m pytest -q tests/test_ac2_build_bricks.py` passes
- Needs: T1
