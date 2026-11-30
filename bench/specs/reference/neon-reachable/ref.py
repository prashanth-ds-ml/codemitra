from pathlib import Path

m = Path("maze.py")
s = m.read_text(encoding="utf-8")
old = '''        # Simplified reachability check - would use BFS in full implementation
        return True  # All collectibles are designed to be reachable'''
assert old in s
s = s.replace(old, '''        return (x % self.width, y) in self.reachable_tiles()

    def reachable_tiles(self):
        from collections import deque
        start = tuple(self.player_start)
        seen = {start}
        todo = deque([start])
        while todo:
            x, y = todo.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = (x + dx) % self.width, y + dy
                if not 0 <= ny < self.height or (nx, ny) in seen:
                    continue
                if self.grid[ny][nx].content in ("#", "-"):
                    continue
                seen.add((nx, ny))
                todo.append((nx, ny))
        return seen

    def unreachable_collectibles(self):
        r = self.reachable_tiles()
        return sorted(p for p in (self.pellets | self.power_orbs) if p not in r)''', 1)
m.write_text(s, encoding="utf-8")
