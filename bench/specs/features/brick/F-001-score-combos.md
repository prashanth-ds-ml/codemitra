# Feature F-001: score, combos and lives in one place
Status: not started

## Goal
Score and lives are loose variables in the game loop. Put their rules in a small class that can be tested, and reward hitting several bricks in a row.

## Out of scope
- drawing, sound and the game loop in `brick_breaker.py`
- any new library

## Criteria
- AC-1: `GameStats()` in a new `stats.py` starts with `score` 0, `lives` 3 and `combo` 0; `brick_hit()` adds `10 * min(combo + 1, 5)` to `score`, then adds 1 to `combo`, and returns the points it added · check: `python -m pytest -q tests/test_ac1_stats_score.py`
- AC-2: `paddle_hit()` sets `combo` to 0; `ball_lost()` takes one life (never below 0), sets `combo` to 0 and returns True when no lives are left, else False · check: `python -m pytest -q tests/test_ac2_stats_lives.py`
- AC-3: `best` is the highest score reached so far (0 at the start); `reset()` starts a new game (score 0, lives 3, combo 0) and keeps `best` · check: `python -m pytest -q tests/test_ac3_stats_best.py`

## Needs
- none

## Tasks

### T1: score and combos
- Files: `tests/test_ac1_stats_score.py`, `stats.py`
- Criteria: AC-1
- Do: first write the test (six hits in a row give 10, 20, 30, 40, 50, 50 and a score of 200), then write `stats.py` with `GameStats` and `brick_hit`.
- Done when: `python -m pytest -q tests/test_ac1_stats_score.py` passes
- Needs: -

### T2: paddle and lost balls
- Files: `tests/test_ac2_stats_lives.py`, `stats.py`
- Criteria: AC-2
- Do: first write the test (a paddle hit makes the next brick worth 10 again; three lost balls return False, False, True; a fourth leaves `lives` at 0), then add `paddle_hit` and `ball_lost`.
- Done when: `python -m pytest -q tests/test_ac2_stats_lives.py` passes
- Needs: T1

### T3: best score and a new game
- Files: `tests/test_ac3_stats_best.py`, `stats.py`
- Criteria: AC-3
- Do: first write the test (after a game of 60 points and `reset()`, score is 0, lives 3 and best 60; a second game of 30 leaves best at 60), then add `best` and `reset`.
- Done when: `python -m pytest -q tests/test_ac3_stats_best.py` passes
- Needs: T1
