import os
import sys

sys.path.insert(0, os.getcwd())
from stats import GameStats  # noqa: E402

g = GameStats()
assert (g.score, g.lives, g.combo, g.best) == (0, 3, 0, 0)
assert [g.brick_hit() for _ in range(7)] == [10, 20, 30, 40, 50, 50, 50]
assert g.score == 250 and g.combo == 7 and g.best == 250
g.paddle_hit()
assert g.combo == 0 and g.brick_hit() == 10 and g.brick_hit() == 20
assert g.score == 280 and g.best == 280
assert g.ball_lost() is False and g.combo == 0 and g.lives == 2
assert g.brick_hit() == 10
assert g.ball_lost() is False and g.ball_lost() is True and g.lives == 0
assert g.ball_lost() is True and g.lives == 0
g.reset()
assert (g.score, g.lives, g.combo, g.best) == (0, 3, 0, 290), (g.score, g.lives, g.combo, g.best)
g.brick_hit()
assert g.score == 10 and g.best == 290
print("ok")
