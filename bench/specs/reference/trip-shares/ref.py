from pathlib import Path

u = Path("src/trip_splitter/utils.py")
s = u.read_text(encoding="utf-8")
old = '''        # fair share
        if included:'''
assert old in s
s = s.replace(old, '''        shares = e.get("shares")
        if shares:
            weight = sum(shares.values())
            for p, w in shares.items():
                person_owes[p] += amount * w / weight
            continue
        # fair share
        if included:''', 1)
s += '''

def split_amount(amount, shares):
    weight = sum(shares.values())
    out = {p: round(amount * w / weight, 2) for p, w in shares.items()}
    first = next(iter(out))
    out[first] = round(out[first] + round(amount, 2) - sum(out.values()), 2)
    return out
'''
u.write_text(s, encoding="utf-8")
