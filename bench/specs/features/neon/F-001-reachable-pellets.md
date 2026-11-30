# Feature F-001: check that every pellet can be reached
Status: not started

## Goal
`Maze.is_collectible_reachable` is a stub that always says True. Make it real, so a maze change that walls off a pellet is caught.

## Out of scope
- drawing, sound and the game loop
- any new library

## Criteria
- AC-1: `Maze.reachable_tiles()` in `maze.py` returns the set of `(x, y)` tiles the player can reach from `player_start`, computed from `self.grid` as it is now, moving up, down, left and right through tiles that are not walls (`#`) and not the house door (`-`); on a row whose end tiles are open, moving left from x = 0 arrives at x = width - 1 and moving right from x = width - 1 arrives at x = 0 (the tunnel) · check: `python -m pytest -q tests/test_ac1_reachable_tiles.py`
- AC-2: `Maze.is_collectible_reachable(x, y)` uses `reachable_tiles()`, and `Maze.unreachable_collectibles()` returns the sorted list of pellet and power-orb positions that cannot be reached; for the level 1 maze it is empty · check: `python -m pytest -q tests/test_ac2_unreachable.py`
- AC-3: the check is fast enough to run in every test run · check: you check

## Needs
- none

## Tasks

### T1: the reachable tiles
- Files: `tests/test_ac1_reachable_tiles.py`, `maze.py`
- Criteria: AC-1
- Do: first write the test (on level 1 the start tile and both tunnel ends (0, 10) and (20, 10) are reachable, a wall tile, the door (10, 7) and the house centre (10, 8) are not; after closing a pellet in by setting `maze.grid[y][x].content = '#'` on its open neighbours, that pellet's tile is not reachable), then add `reachable_tiles` (a breadth-first search).
- Done when: `python -m pytest -q tests/test_ac1_reachable_tiles.py` passes
- Needs: -

### T2: unreachable collectibles
- Files: `tests/test_ac2_unreachable.py`, `maze.py`
- Criteria: AC-2
- Do: first write the test (level 1 has no unreachable collectibles; after closing the pellet at (1, 1) in by walls at (2, 1) and (1, 2), `unreachable_collectibles()` lists it and `is_collectible_reachable(1, 1)` is False), then replace the stub in `is_collectible_reachable` and add `unreachable_collectibles`.
- Done when: `python -m pytest -q tests/test_ac2_unreachable.py` passes
- Needs: T1
