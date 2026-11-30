from pathlib import Path

Path("scores.py").write_text('''import json


def add_score(table, name, score):
    entry = {"name": name.strip().upper()[:3], "score": score}
    out = [dict(e) for e in table]
    i = 0
    while i < len(out) and out[i]["score"] >= score:
        i += 1
    out.insert(i, entry)
    return out[:5]


def save_table(path, table):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(table, f)


def load_table(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list) or not all(isinstance(e, dict) and "name" in e and "score" in e for e in data):
        return []
    return data


def format_table(table):
    return [f"{i}. {e['name']:<3}  {e['score']}" for i, e in enumerate(table, 1)]
''', encoding="utf-8")
