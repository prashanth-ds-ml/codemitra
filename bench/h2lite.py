"""D-109 G2: a lite Harness²-style tuning loop on the spec benchmark, on this machine's Ollama or a Kaggle remote.

Harness² (references/harness2) improves an agent by editing its harness, never the model. Its full loop runs 7-14
builds and an LLM judge per task; this is the lite version the user chose (2026-12-16):

    base: every learn and held-out item built once with the default settings (no harness.toml)
    round: the local model reads CodeMitra's OWN records of the failed learn builds (app/core/analyze, as
           `codemitra improve` does; the hidden checks' output is never shown to it) and proposes ONE change
           (a rule, a tool text or a limit: app/core/improve.parse_change)
        -> the failed learn items are built again with it; none fixed: dropped
        -> else the held-out items are built with it; kept only if held-out passes at least as many as the base
    at most --rounds rounds; a kept change is the next round's base.

Each item is built once per arm (one repeat): a flip can be noise (the 3-repeat spread was 0.117, EVALS), so a kept
change needs a fixed learn item AND no held-out loss, and the result says so.

    python -m bench.h2lite run --home-base <dir> [--rounds 2] [--only a,b] [--resume results/h2lite/<stamp>.jsonl]

Pause and resume: create <home-base>/PAUSE and the run stops cleanly before its next build (or stop the process; the
build it was on is lost). `--resume <file>` keeps every finished build in that file and each round's recorded
proposal (asking the model again could propose something else), and goes on from there.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from bench import specbench as S

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "h2lite"


MODEL = "qwen3.5:latest"
CTX = 131_072  # the daily default (D-107)


def seed_home(home: Path, model: str = MODEL) -> Path:
    """A scratch CodeMitra home: the model for every role, onboarded, never starting Kaggle on its own."""
    home.mkdir(parents=True, exist_ok=True)
    (home / "last_model").write_text(model, encoding="utf-8")
    (home / "roles.json").write_text(json.dumps({r: model for r in ("chat", "planner", "builder")}), encoding="utf-8")
    (home / "backend.json").write_text(json.dumps({"onboarded": True, "kaggle_use": "never"}), encoding="utf-8")
    # one context for every arm (a size picked from free memory at each start would differ between arms)
    (home / "context.json").write_text(json.dumps({model: CTX}), encoding="utf-8")
    return home


def _home(base: Path, tag: str, harness_toml: str) -> Path:
    home = seed_home(base / tag)
    remote = base / "proposer" / "remote.json"  # G2 on Kaggle: every arm's builds use the same remote model
    if remote.is_file():
        (home / "remote.json").write_text(remote.read_text(encoding="utf-8"), encoding="utf-8")
    if harness_toml:
        (home / "harness.toml").write_text(harness_toml, encoding="utf-8")
    return home


RAM_NEEDED_GB = 3.5  # the step runner pauses a local build below 3 GB free (plan_lc.MIN_RUN_RAM_GB)
RAM_WAIT_S = 30 * 60


def wait_for_ram(say=print, sleep=time.sleep, free=None) -> None:
    """Before a local build: wait (at most RAM_WAIT_S) until RAM_NEEDED_GB is free, so a pause is not a fail."""
    from app.core import runinfo
    free = free or runinfo.ram_free_gb
    waited = 0
    while waited < RAM_WAIT_S:
        now = free()
        if now is None or now >= RAM_NEEDED_GB:
            return
        if waited == 0:
            say(f"  waiting for {RAM_NEEDED_GB} GB free RAM (now {now} GB)")
        sleep(30)
        waited += 30


def ws_path(row: dict) -> Path:
    """The build's folder. Committed results write the home folder as `<home>` (no personal paths, E-281)."""
    ws = str(row.get("ws") or "")
    if ws.startswith("<home>"):
        ws = str(Path.home()) + ws[len("<home>"):]
    return Path(ws)


def paused(row: dict) -> bool:
    """The build stopped at the RAM guard (nothing to grade: it never ran its tasks)."""
    ws = ws_path(row)
    return bool(S._records(ws)[1].get("paused")) if ws.is_dir() else False


def build_one(item, home: Path, work: Path, tries: int = 3) -> dict:
    row = {}
    for _ in range(tries):
        wait_for_ram()
        why = S.remote_wait(home)  # a dead remote would silently fall back to this machine (E-275)
        if why:
            raise SystemExit(f"stopped before {item.id}: {why}")
        row = S.build_counted(item, 0, home, work)  # a build broken by the network is built again, never scored
        if not paused(row):
            return row
    return {**row, "passed": False, "paused": True}


class Paused(Exception):
    pass


def finished(row: dict) -> bool:
    """A build a resume keeps: graded, and not stopped by low memory or the network (those are built again)."""
    return "passed" in row and not row.get("paused") and not row.get("infra")


def build_all(items, home: Path, work: Path, out, tag: str, done: dict | None = None,
              pause: Path | None = None) -> dict[str, dict]:
    rows = {}
    for item in items:
        kept = (done or {}).get((tag, item.id))
        if kept:
            rows[item.id] = kept
            print(f"  {tag} {item.id}: {'pass' if kept.get('passed') else 'fail'} (built before)", flush=True)
            continue
        if pause and pause.exists():
            raise Paused(f"{tag} {item.id}")
        row = build_one(item, home, work / tag)
        row = {"arm": tag, **{k: v for k, v in row.items() if k != "check_passes"}}
        out.write(json.dumps(row, default=str) + "\n")
        out.flush()
        rows[item.id] = row
        print(f"  {tag} {item.id}: {'pass' if row.get('passed') else 'fail'} ({row.get('seconds', 0):.0f}s)",
              flush=True)
    return rows


def record_files(rows: dict[str, dict]) -> list[Path]:
    """CodeMitra's own step records of these builds (never the grader's output)."""
    files = []
    for row in rows.values():
        ws = ws_path(row)
        files += sorted((ws / ".codemitra" / "runs").glob("*/*.jsonl")) if ws.is_dir() else []
    return files


def passed(rows: dict[str, dict]) -> int:
    """Builds that paused on low memory, or whose model calls kept failing on the network, are not counted."""
    return sum(bool(r.get("passed")) for r in rows.values() if not r.get("paused") and not r.get("infra"))


def cmd_run(args) -> int:
    from app.core import analyze as A
    from app.core import harness as H
    from app.core import improve as I
    from app.core import tools as T
    from app.llm import get_local_llm

    base_dir = Path(args.home_base).resolve()
    if base_dir == (Path.home() / ".codemitra").resolve():
        print("--home-base must be a scratch folder, never ~/.codemitra")
        return 2
    os.environ["CODEMITRA_HOME"] = str(base_dir / "proposer")  # this process never writes ~/.codemitra
    probs = S.hash_problems()
    if probs:
        print("hidden checks changed since they were hashed: " + "; ".join(probs[:5]))
        return 2
    only = set(args.only.split(",")) if args.only else None
    learn, held = S.load_items(only, "learn"), S.load_items(only, "held_out")
    work = Path(args.work).resolve() if args.work else base_dir / "work"
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = Path(args.resume).resolve() if args.resume else RESULTS / f"{stamp}.jsonl"
    old = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if args.resume else []
    done = {(r["arm"], r["item"]): r for r in old if "item" in r and "arm" in r and finished(r)}
    proposals = {r["proposal"]: r for r in old if "proposal" in r}
    if args.resume:
        print(f"resuming {path.name}: {len(done)} builds kept, {len(proposals)} proposals kept", flush=True)
    pause = base_dir / "PAUSE"
    if pause.exists():
        pause.unlink()  # a run starts (or resumes) unpaused
    from app import remote
    rem = remote.active()  # the proposer home's remote.json (`kaggle start` with CODEMITRA_HOME=<home-base>/proposer)
    print(f"model: {remote.shown(rem['url']) if rem else 'this machine'}", flush=True)
    llm = get_local_llm(args.proposer, num_ctx=32768, reasoning=False, base_url=rem["url"] if rem else None)
    tools = {s["name"] for s in T.TOOL_SPECS}
    h = H.Harness()
    summary = {"stamp": stamp, "learn": len(learn), "held_out": len(held), "rounds": []}
    try:
        with path.open("a", encoding="utf-8") as out:
            print(f"base: {len(learn)} learn + {len(held)} held-out items -> {path}", flush=True)
            home = _home(base_dir, "base", "")
            base_learn = build_all(learn, home, work, out, "base", done, pause)
            base_held = build_all(held, home, work, out, "base", done, pause)
            summary["base"] = {"learn": passed(base_learn), "held_out": passed(base_held)}
            failed = {k: v for k, v in base_learn.items() if not v.get("passed")}
            held_best = passed(base_held)
            for r in range(1, args.rounds + 1):
                if not failed:
                    break
                prop = proposals.get(r)
                if prop is None:  # recorded before any build of the round, so a resume builds the same change
                    rep = A.analyze(record_files(failed))
                    change, why = I.propose(rep, h, llm, tools)
                    cand = change.apply(h) if change else None
                    prop = {"proposal": r, "change": change.describe() if change else "",
                            "why": change.why if change else why, "toml": H.to_toml(cand) if cand else ""}
                    out.write(json.dumps(prop) + "\n")
                    out.flush()
                entry = {"round": r, "change": prop["change"], "why": prop["why"]}
                print(f"round {r}: {entry['change'] or 'no usable change: ' + prop['why']}", flush=True)
                if not prop["toml"]:
                    summary["rounds"].append({**entry, "kept": False})
                    break
                home = _home(base_dir, f"r{r}", prop["toml"])
                cand = H.load(home / "harness.toml")
                again = build_all([i for i in learn if i.id in failed], home, work, out, f"r{r}", done, pause)
                fixed = [k for k, v in again.items() if v.get("passed")]
                entry["fixed_learn"] = fixed
                if not fixed:
                    summary["rounds"].append({**entry, "kept": False, "reason": "no failed learn item fixed"})
                    continue
                cand_held = build_all(held, home, work, out, f"r{r}", done, pause)
                entry["held_out"] = passed(cand_held)
                keep = passed(cand_held) >= held_best
                entry.update(kept=keep, reason=f"held-out {passed(cand_held)} vs {held_best}")
                summary["rounds"].append(entry)
                if keep:
                    h, held_best = cand, passed(cand_held)
                    failed = {k: v for k, v in again.items() if not v.get("passed")}
            summary["final_harness"] = H.to_toml(h)
            out.write(json.dumps({"summary": summary}) + "\n")
    except Paused as where:
        print(f"paused before {where}. Resume with: python -m bench.h2lite run --home-base {args.home_base} "
              f"--rounds {args.rounds} --resume {path}", flush=True)
        return 4
    print(json.dumps(summary, indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bench.h2lite")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--home-base", required=True)
    r.add_argument("--rounds", type=int, default=2)
    r.add_argument("--only", default="")
    r.add_argument("--work", default="")
    r.add_argument("--proposer", default="qwen3.5:latest")
    r.add_argument("--resume", default="", help="a results file of a stopped run: go on from it")
    return cmd_run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
