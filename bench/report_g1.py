"""The numbers for README and EVALS from two specbench result files (D-109 G1: arm A self-checks off, arm B on).

    python -m bench.report_g1 results/specbench/20261216-142226.jsonl results/specbench/20261216-151007.jsonl

Per arm: pass@1 over all builds with a 95% Wilson interval, and a wider task-clustered interval (resample the tasks,
not the builds: builds of one task are not independent); pass@k and pass^k; false "done" (claims of done that fail
the hidden check / all claims of done) with its Wilson interval; median seconds and tokens per build. Then the two
arms task by task: wins, losses, ties and an exact sign test. The rows counted are the ones specbench's own report
counts (the newest row of each build; builds broken by the network left out).
"""
from __future__ import annotations

import math
import random
import statistics
import sys
from pathlib import Path

from bench import specbench as S

Z95 = 1.959964
BOOT = 10_000
SEED = 7


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n tries."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, mid - half), min(1.0, mid + half)


def scored(rows: list[dict]) -> list[dict]:
    """The builds specbench scores: the newest row per (item, repeat), without network-broken builds."""
    last = {(r["item"], r["repeat"]): r for r in rows if "passed" in r}
    return [r for r in last.values() if not r.get("infra")]


def by_item(rows: list[dict]) -> dict[str, list[bool]]:
    out: dict[str, list[bool]] = {}
    for r in rows:
        out.setdefault(r["item"], []).append(bool(r["passed"]))
    return out


def cluster_interval(rows: list[dict], boot: int = BOOT, seed: int = SEED) -> tuple[float, float]:
    """95% percentile interval of pass@1 when the tasks are resampled (each with all its repeats)."""
    items = list(by_item(rows).values())
    rng = random.Random(seed)
    means = []
    for _ in range(boot):
        pick = [items[rng.randrange(len(items))] for _ in items]
        means.append(sum(sum(v) for v in pick) / sum(len(v) for v in pick))
    means.sort()
    return means[int(0.025 * boot)], means[int(0.975 * boot) - 1]


def arm_stats(rows: list[dict]) -> dict:
    rs = scored(rows)
    n, k = len(rs), sum(bool(r["passed"]) for r in rs)
    claims = [r for r in rs if r.get("claimed")]
    false = sum(1 for r in claims if not r["passed"])
    items = by_item(rs)
    return {
        "items": len(items), "builds": n, "passed": k, "pass1": k / n if n else 0.0,
        "wilson": wilson(k, n), "cluster": cluster_interval(rs) if rs else (0.0, 0.0),
        "pass_at_k": sum(any(v) for v in items.values()) / len(items) if items else 0.0,
        "pass_all_k": sum(all(v) for v in items.values()) / len(items) if items else 0.0,
        "k": max((len(v) for v in items.values()), default=0),
        "claims": len(claims), "false_done": false,
        "false_rate": false / len(claims) if claims else 0.0, "false_wilson": wilson(false, len(claims)),
        "median_s": statistics.median(r.get("seconds", 0) for r in rs) if rs else 0.0,
        "median_tokens": statistics.median(r.get("tokens", 0) for r in rs) if rs else 0,
    }


def sign_test(wins: int, losses: int) -> float:
    """Two-sided exact sign test p-value (ties left out)."""
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(wins, losses) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired(rows_a: list[dict], rows_b: list[dict]) -> dict:
    a, b = by_item(scored(rows_a)), by_item(scored(rows_b))
    common = sorted(set(a) & set(b))
    diffs = {i: sum(b[i]) - sum(a[i]) for i in common}
    wins = sum(d > 0 for d in diffs.values())
    losses = sum(d < 0 for d in diffs.values())
    return {"items": len(common), "b_better": wins, "a_better": losses, "ties": len(common) - wins - losses,
            "p": sign_test(wins, losses), "diffs": diffs}


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def report(rows_a: list[dict], rows_b: list[dict], names=("A", "B")) -> str:
    sa, sb = arm_stats(rows_a), arm_stats(rows_b)
    pr = paired(rows_a, rows_b)
    k = sa["k"]
    lines = [f"| | {names[0]} | {names[1]} |", "|---|---|---|"]

    def row(label, fn):
        lines.append(f"| {label} | {fn(sa)} | {fn(sb)} |")

    row("Tasks x repeats (builds)", lambda s: f"{s['items']} x {s['k']} ({s['builds']})")
    row("pass@1 (builds passed)", lambda s: f"{s['pass1']:.3f} ({s['passed']} of {s['builds']})")
    row("95% Wilson interval", lambda s: f"{_pct(s['wilson'][0])}-{_pct(s['wilson'][1])}")
    row("95% interval, tasks resampled", lambda s: f"{_pct(s['cluster'][0])}-{_pct(s['cluster'][1])}")
    row(f"pass@{k} (task passed at least once)", lambda s: f"{s['pass_at_k']:.3f}")
    row(f"pass^{k} (task passed every time)", lambda s: f"{s['pass_all_k']:.3f}")
    row("False \"done\" (of its done claims)",
        lambda s: f"{s['false_done']} of {s['claims']} ({s['false_rate']:.3f}; "
                  f"{_pct(s['false_wilson'][0])}-{_pct(s['false_wilson'][1])})")
    row("Median time per build", lambda s: f"{s['median_s'] / 60:.1f} min")
    row("Median tokens per build", lambda s: f"{s['median_tokens'] / 1000:.0f}K")
    lines.append("")
    lines.append(f"Task by task ({pr['items']} tasks, passes out of {k}): {names[1]} better on {pr['b_better']}, "
                 f"{names[0]} better on {pr['a_better']}, the same on {pr['ties']}; sign test p = {pr['p']:.2f}.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__)
        return 2
    print(report(S.read_rows(Path(args[0])), S.read_rows(Path(args[1])),
                 names=("A: self-checks off", "B: self-checks on")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
