from pathlib import Path

Path("levels.py").write_text('''"""Levels drawn as text, e.g.

    3.3.3
    .2.2.
    11111
"""
from brick_breaker import (BLUE, BRICK_COLS, BRICK_HEIGHT, BRICK_OFFSET_LEFT, BRICK_OFFSET_TOP, BRICK_WIDTH, GREEN,
                           RED, Brick)

COLOURS = {1: GREEN, 2: BLUE, 3: RED}


def parse_level(text):
    lines = text.split("\\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    out = []
    for row, line in enumerate(lines):
        if len(line) > BRICK_COLS:
            raise ValueError(f"line {row + 1} is longer than {BRICK_COLS}")
        for col, ch in enumerate(line):
            if ch == ".":
                continue
            if ch not in "123":
                raise ValueError(f"bad character {ch!r}")
            out.append((row, col, int(ch)))
    return out


def build_bricks(text):
    bricks = []
    for row, col, hits in parse_level(text):
        b = Brick(BRICK_OFFSET_LEFT + col * (BRICK_WIDTH + 5), BRICK_OFFSET_TOP + row * (BRICK_HEIGHT + 5),
                  COLOURS[hits])
        b.health = hits
        bricks.append(b)
    return bricks
''', encoding="utf-8")
