from pathlib import Path

Path("stats.py").write_text('''class GameStats:
    def __init__(self):
        self.best = 0
        self.reset()

    def reset(self):
        self.score, self.lives, self.combo = 0, 3, 0

    def brick_hit(self):
        points = 10 * min(self.combo + 1, 5)
        self.score += points
        self.combo += 1
        self.best = max(self.best, self.score)
        return points

    def paddle_hit(self):
        self.combo = 0

    def ball_lost(self):
        self.lives = max(0, self.lives - 1)
        self.combo = 0
        return self.lives == 0
''', encoding="utf-8")
