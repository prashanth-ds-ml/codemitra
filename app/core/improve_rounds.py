"""One change per round, with a before/after record (D-111 W8, WORKFLOWS.md "Shared part 4", steps 3-7).

Every round, kept or dropped, is one row of `~/.codemitra/rounds.jsonl`: the problem picked, the change proposed
(and by whom: model / user / claude), the score before and after, the repeats, the noise band, kept or dropped and why.
A change is kept only if after - before is larger than the noise band: the larger of the two arms' spread over their
repeats (3 or more), at least 0.03, which is also the band with fewer repeats (in G1 the same version scored 0.49 and 0.51).
`write_csv` writes `results/improvement.csv` (round, date, change, before, after, kept) for the README chart.
"""
from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from app.core import harness as H

FILE = "rounds.jsonl"
DEFAULT_NOISE = 0.03
MIN_REPEATS = 3
BY = ("model", "user", "claude")
CSV = Path(__file__).resolve().parents[2] / "results" / "improvement.csv"


def path() -> Path:
    return H.home() / FILE


def noise_band(before_runs: list[float], after_runs: list[float]) -> float:
    """The larger spread (max - min) of the two arms over their repeats, never under DEFAULT_NOISE: three equal
    repeats do not prove there is no noise (E-315). DEFAULT_NOISE with fewer than 3 repeats."""
    if min(len(before_runs), len(after_runs)) < MIN_REPEATS:
        return DEFAULT_NOISE
    spread = max(max(before_runs) - min(before_runs), max(after_runs) - min(after_runs))
    return max(round(spread, 4), DEFAULT_NOISE)


def mean(xs: list[float]) -> float:
    return round(sum(xs) / len(xs), 4) if xs else 0.0


def beats_noise(before: float, after: float, noise: float) -> bool:
    return round(after - before, 4) > noise


def run_rates(runs: list[dict[str, bool]]) -> list[float]:
    """Pass rate per run of one arm of the score gate. The first run has every case, the repeats only the cases
    that changed: a case not run again keeps its first result."""
    if not runs or not runs[0]:
        return []
    first, out = runs[0], []
    for r in runs:
        merged = {**first, **r}
        out.append(sum(merged.values()) / len(merged))
    return out


def by_of(source: str) -> str:
    """Who proposed the change, from an attempt's `source`: CodeMitra's model, you, or Claude (the coach)."""
    s = str(source or "").lower()
    if s in ("user", "you"):
        return "user"
    if s in ("coach", "claude"):
        return "claude"
    return "model"


def rounds() -> list[dict]:
    try:
        lines = path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def record(*, problem: str, change: str, by: str, before: float, after: float, repeats: int, noise: float,
           kept: bool, reason: str, **extra) -> dict:
    """Append one round (kept or dropped). Never raises on a disk error: the round itself already happened."""
    row = {"round": len(rounds()) + 1, "t": time.time(), "date": time.strftime("%Y-%m-%d %H:%M"),
           "problem": problem or "", "change": change, "by": by if by in BY else "model",
           "before": round(float(before), 4), "after": round(float(after), 4), "repeats": int(repeats),
           "noise": round(float(noise), 4), "kept": bool(kept), "reason": reason, **extra}
    try:
        p = path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return row


def lines(rows: list[dict] | None = None) -> list[str]:
    rows = rounds() if rows is None else rows
    if not rows:
        return ["no improvement rounds yet: `codemitra improve --chat` runs one"]
    out = []
    for r in rows:
        mark = "kept   " if r.get("kept") else "dropped"
        out.append(f"{r.get('round'):>3}  {r.get('date', '')}  {mark}  {r.get('before', 0):.3f} -> "
                   f"{r.get('after', 0):.3f} (noise {r.get('noise', 0):.3f}, x{r.get('repeats', 1)})  "
                   f"by {r.get('by', '?')}: {str(r.get('change', ''))[:70]}")
        if r.get("problem"):
            out.append(f"       problem: {r['problem']}")
        out.append(f"       why: {str(r.get('reason', ''))[:110]}")
    return out


def write_csv(out: Path | None = None, rows: list[dict] | None = None) -> Path:
    """`results/improvement.csv` for the README progress chart: round, date, change, before, after, kept."""
    out = Path(out or CSV)
    rows = rounds() if rows is None else rows
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["round", "date", "change", "before", "after", "kept"])
        for r in rows:
            w.writerow([r.get("round"), r.get("date", ""), r.get("change", ""), r.get("before", ""),
                        r.get("after", ""), "yes" if r.get("kept") else "no"])
    return out
