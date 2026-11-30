import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.getcwd())
import brick_breaker as B  # noqa: E402
from levels import build_bricks, parse_level  # noqa: E402

assert parse_level("3..1\n.2.\n") == [(0, 0, 3), (0, 3, 1), (1, 1, 2)]
assert parse_level("\n\n2\n\n") == [(0, 0, 2)]
assert parse_level("..\n..") == []
assert parse_level("1" * B.BRICK_COLS) == [(0, c, 1) for c in range(B.BRICK_COLS)]
for bad in ["1x", "4", "1.1\n..#", "1" * (B.BRICK_COLS + 1)]:
    try:
        parse_level(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(f"no ValueError for {bad!r}")

bricks = list(build_bricks("..2\n3\n1"))
assert len(bricks) == 3 and all(isinstance(b, B.Brick) for b in bricks)
want = [(2, 0, 2, B.BLUE), (0, 1, 3, B.RED), (0, 2, 1, B.GREEN)]
for b, (col, row, hits, colour) in zip(bricks, want):
    assert b.x == B.BRICK_OFFSET_LEFT + col * (B.BRICK_WIDTH + 5), (b.x, col)
    assert b.y == B.BRICK_OFFSET_TOP + row * (B.BRICK_HEIGHT + 5), (b.y, row)
    assert b.health == hits and tuple(b.color) == tuple(colour), (b.health, b.color, hits)
assert len(B.create_bricks()) == B.BRICK_ROWS * B.BRICK_COLS
print("ok")
