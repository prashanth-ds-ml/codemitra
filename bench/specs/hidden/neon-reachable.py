import os
import sys
import time

sys.path.insert(0, os.getcwd())
from maze import Maze  # noqa: E402

m = Maze(level=1)
t0 = time.monotonic()
r = m.reachable_tiles()
assert time.monotonic() - t0 < 1.0, "reachable_tiles is too slow"
r = {tuple(p) for p in r}
for p in [m.player_start, (0, 10), (20, 10), (1, 1), (19, 20), (5, 8)]:
    assert p in r, ("should be reachable", p)
for p in [(0, 0), (10, 7), (10, 8), (9, 8), (2, 2)]:
    assert p not in r, ("should not be reachable", p)
assert all(not m.is_wall(x, y) and not m.is_door(x, y) for x, y in r)
assert m.unreachable_collectibles() == [], m.unreachable_collectibles()
assert all(m.is_collectible_reachable(x, y) for x, y in sorted(m.pellets | m.power_orbs))

# the tunnel: with (1, 10) walled, (0, 10) is reached only through x = 20
m = Maze(level=1)
m.grid[10][1].content = "#"
m.pellets.discard((1, 10))
assert (0, 10) in {tuple(p) for p in m.reachable_tiles()}, "the tunnel does not wrap"
assert m.unreachable_collectibles() == []

# a power orb walled in, on the grid as it is now (no cached answer)
m = Maze(level=1)
assert m.is_collectible_reachable(1, 3)
for x, y in [(1, 2), (1, 4)]:
    m.grid[y][x].content = "#"
    m.pellets.discard((x, y))
assert (1, 3) not in {tuple(p) for p in m.reachable_tiles()}
assert not m.is_collectible_reachable(1, 3)
assert [tuple(p) for p in m.unreachable_collectibles()] == [(1, 3)], m.unreachable_collectibles()

# two closed-off pellets come back sorted
m = Maze(level=1)
for x, y in [(19, 2), (18, 1), (1, 19), (2, 20)]:
    m.grid[y][x].content = "#"
    m.pellets.discard((x, y))
got = [tuple(p) for p in m.unreachable_collectibles()]
assert got == [(1, 20), (19, 1)], got
print("ok")
