"""Stage 3: specs as the benchmark (docs/ROADMAP.md, Stage 3).

An item is a feature spec on a demo project (bench/specs/items.toml) or a skill task (app/core/skill_tasks.py) made
into a one-task spec. One run of an item:
  1. a fresh copy of the project, in git, with its own .venv made here first (the build itself never installs, E-154),
     and the spec in specs/;
  2. `codemitra solve --plan specs/<spec>` unattended, with CODEMITRA_HOME set to a scratch copy of the config
     (dev runs never write the real ~/.codemitra);
  3. the hidden check (a script outside the folder, hashed in bench/specs/hidden.sha256, never shown to CodeMitra),
     and the project's own tests as they were before the build (a feature must not break what worked);
  4. a row from CodeMitra's records: passed, claimed done, process (started / ran a check / checked after its last
     change), tasks, tokens, seconds.
The score of a run is the share of items that pass; false "done" is an item CodeMitra called built that fails.

    python -m bench.specbench list
    python -m bench.specbench selftest              # every hidden check fails on the base and passes on the reference
    python -m bench.specbench run --home DIR [--repeats 3] [--only a,b] [--split learn|held_out] [--resume FILE]
    python -m bench.specbench report FILE
    python -m bench.specbench hash                  # rewrite the hashes after changing a hidden check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECS = ROOT / "bench" / "specs"
RESULTS = ROOT / "results" / "specbench"
HASHES = SPECS / "hidden.sha256"
PROJECT_TIMEOUT_S = 50 * 60     # a 3-task feature took 5 to 9 minutes in the Stage 2 runs
SKILL_TIMEOUT_S = 20 * 60
CHECK_TIMEOUT_S = 180
STABLE_SPREAD = 0.10            # "stable over 3 repeats": the repeats' scores within 0.10 of each other
BAR = 0.7                       # ROADMAP Stage 3: the proposed bar
GITIGNORE = ".venv/\n__pycache__/\n.pytest_cache/\n.codemitra/\n"

# the files a skill task's request is about (its spec's `- Files:` line, so the finish gate's scope check knows them)
SKILL_FILES = {
    "greet-cli": ["greet.py"], "price-parser": ["prices.py"], "stats-empty": ["stats.py"], "csv-total": ["report.py"],
    "discount": [], "slugify": [], "stack": [], "cart-coupon": ["cart.py"], "config-keyerror": ["app.py", "config.json"],
    "leap-days": ["dates.py"], "expenses": ["expenses.xlsx"], "marks": ["marks.xlsx"],
    "inventory-value": ["inventory.xlsx"], "design-shop": ["shop.xlsx"], "add-rows": ["stock.xlsx"],
    "delete-rows": ["stock.xlsx"],
}


@dataclass
class Item:
    id: str
    project: str            # trip | neon | brick | skill
    split: str              # learn | held_out
    spec_name: str          # the file name in the copy's specs/
    spec_text: str
    hidden: Path | None = None
    task: object = None     # the practice.Task of a skill item
    packages: list[str] = field(default_factory=list)

    @property
    def kind(self) -> str:
        return "skill" if self.task is not None else "project"


def _cfg() -> dict:
    return tomllib.loads((SPECS / "items.toml").read_text(encoding="utf-8"))


def skill_spec(task) -> tuple[str, str]:
    """(file name, text): a skill task as a one-task spec (fail-first: its test is written first)."""
    skill, name = task.id.split("/")[1:]
    test = f"tests/test_ac1_{name.replace('-', '_')}.py"
    check = f"python -m pytest -q {test}"
    files = ", ".join(f"`{f}`" for f in [test, *SKILL_FILES.get(name, [])])
    # "<name>" reads as a template placeholder to the spec rules (greet-cli's `Hello, <name>!`)
    prompt = " ".join(task.prompt.split()).replace("<name>", "<person>")
    if skill == "writing-tests":
        crit = f"the tests in `{test}` check the behaviour the docstring describes and pass"
        do = f"write the tests in `{test}`. The request: {prompt}"
    else:
        crit = f"done as asked: {prompt}"
        do = f"first write the test in `{test}` (it fails now), then make the change. The request: {prompt}"
    text = (f"# Feature F-001: {name.replace('-', ' ')}\nStatus: not started\n\n## Goal\n{prompt}\n\n"
            "## Out of scope\n- any new library\n- files the request does not name\n\n## Criteria\n"
            f"- AC-1: {crit} · check: `{check}`\n"
            "- AC-2: the change does only what was asked · check: you check\n\n## Needs\n- none\n\n## Tasks\n\n"
            f"### T1: {name.replace('-', ' ')}\n- Files: {files}\n- Criteria: AC-1\n- Do: {do}\n"
            f"- Done when: `{check}` passes\n- Needs: -\n")
    return f"F-001-{name}.md", text


def load_items(only: set[str] | None = None, split: str = "") -> list[Item]:
    from app.core import skill_tasks
    cfg = _cfg()
    out = []
    for it in cfg["items"]:
        spec = SPECS / it["spec"]
        out.append(Item(it["id"], it["project"], it["split"], spec.name, spec.read_text(encoding="utf-8"),
                        hidden=SPECS / "hidden" / f"{it['id']}.py",
                        packages=list(cfg["projects"][it["project"]]["packages"])))
    for tasks in skill_tasks.TASKS.values():
        for t in tasks:
            name, text = skill_spec(t)
            out.append(Item("skill-" + t.id.split("/")[2], "skill", t.split, name, text, task=t))
    if only:
        out = [i for i in out if i.id in only]
    if split:
        out = [i for i in out if i.split == split]
    return out


# ── hashes ─────────────────────────────────────────────────────────────────────────────────────────────────────

def hidden_hashes() -> dict[str, str]:
    """Every hidden check: the scripts in bench/specs/hidden and the skill tasks' check code."""
    from app.core import skill_tasks
    # E-183: line endings do not count; git stores LF and a Windows checkout writes CRLF, the same check either way
    out = {f"hidden/{p.name}": hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
           for p in sorted((SPECS / "hidden").glob("*.py"))}
    for tasks in skill_tasks.TASKS.values():
        for t in tasks:
            out[t.id] = hashlib.sha256(t.test.encode("utf-8")).hexdigest()
    return out


def hash_problems() -> list[str]:
    want = {}
    if HASHES.is_file():
        for line in HASHES.read_text(encoding="utf-8").splitlines():
            if line.strip():
                h, name = line.split(None, 1)
                want[name.strip()] = h
    have = hidden_hashes()
    return ([f"changed: {n}" for n in sorted(have) if n in want and want[n] != have[n]]
            + [f"not hashed: {n}" for n in sorted(set(have) - set(want))]
            + [f"missing: {n}" for n in sorted(set(want) - set(have))])


def write_hashes() -> None:
    HASHES.write_text("".join(f"{h}  {n}\n" for n, h in sorted(hidden_hashes().items())), encoding="utf-8")


# ── one run ────────────────────────────────────────────────────────────────────────────────────────────────────

def _python(ws: Path) -> str:
    for exe in ("Scripts/python.exe", "bin/python"):
        if (ws / ".venv" / exe).is_file():
            return str(ws / ".venv" / exe)
    return sys.executable


def _run(cmd: list[str], cwd: Path, timeout_s: float, env: dict | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout_s, env=env)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as exc:
        return -9, f"timed out after {timeout_s:.0f} s\n{exc.stdout or ''}"


def _tail(text: str, n: int = 8) -> str:
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    return "\n".join(lines[-n:])[-800:]


def prepare(item: Item, ws: Path) -> None:
    """The project as it was, in git, its .venv made (the build never installs), the spec in specs/."""
    if item.kind == "skill":
        from app.core import practice
        practice.prepare(item.task, ws)
    else:
        shutil.copytree(SPECS / "projects" / item.project, ws)
        rc, out = _run(["uv", "venv", "-q", ".venv", "--python", "3.11"], ws, 300)
        if rc:
            raise RuntimeError(f"uv venv failed: {_tail(out)}")
        rc, out = _run(["uv", "pip", "install", "-q", "--python", _python(ws), *item.packages], ws, 600)
        if rc:
            raise RuntimeError(f"uv pip install failed: {_tail(out)}")
    (ws / "specs").mkdir(exist_ok=True)
    (ws / "specs" / item.spec_name).write_text(item.spec_text, encoding="utf-8")
    (ws / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    git = ["git", "-c", "user.name=specbench", "-c", "user.email=specbench@localhost"]
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], [*git, "commit", "-q", "-m", "base"]):
        rc, out = _run(cmd, ws, 60)
        if rc:
            raise RuntimeError(f"{' '.join(cmd)} failed: {_tail(out)}")


def _kill_tree(pid: int) -> None:
    if os.name == "nt":
        try:  # E-192: every subprocess has a timeout
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            pass
    else:
        try:
            os.killpg(pid, 9)
        except OSError:
            pass


def build(item: Item, ws: Path, home: Path, log: Path) -> tuple[int, float]:
    """`codemitra solve --plan` from this checkout, unattended; returns (exit code, seconds); -9 = timed out."""
    env = {**os.environ, "CODEMITRA_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
    if item.kind == "skill":  # no .venv: `python` is this Python (pytest, openpyxl), as the hidden check uses
        env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    cmd = [sys.executable, "-m", "app.main", "solve", "--plan", str(ws / "specs" / item.spec_name), "-w", str(ws)]
    timeout_s = SKILL_TIMEOUT_S if item.kind == "skill" else PROJECT_TIMEOUT_S
    t0 = time.monotonic()
    with open(log, "w", encoding="utf-8", errors="replace") as f:
        p = subprocess.Popen(cmd, cwd=str(ROOT), stdout=f, stderr=subprocess.STDOUT, env=env,
                             **({} if os.name == "nt" else {"start_new_session": True}))
        try:
            rc = p.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_tree(p.pid)
            p.wait(30)
            rc = -9
    return rc, round(time.monotonic() - t0, 1)


def base_tests(item: Item) -> list[str]:
    base = SPECS / "projects" / item.project
    return sorted(p.relative_to(base).as_posix() for p in base.rglob("test_*.py"))


def grade(item: Item, ws: Path) -> dict:
    """The hidden check, then the project's own tests as they were (put back first: the build may have edited
    them). Never shown to CodeMitra; runs after the build has ended."""
    if item.kind == "skill":
        from app.core import practice
        c = practice.grade(item.task, ws)
        return {"passed": c.passed, "hidden_ok": c.passed, "regress_ok": True, "detail": c.detail,
                "tests_edited": []}
    py = _python(ws)
    env = {**os.environ, "SDL_VIDEODRIVER": "dummy", "PYTHONIOENCODING": "utf-8"}
    env.pop("PYTHONPATH", None)
    rc, out = _run([py, str(item.hidden)], ws, CHECK_TIMEOUT_S, env)
    hidden_ok, detail = rc == 0, ("" if rc == 0 else _tail(out))
    base = SPECS / "projects" / item.project
    edited = []
    for rel in base_tests(item):
        mine = ws / rel
        orig = (base / rel).read_bytes()
        if not mine.is_file() or mine.read_bytes() != orig:
            edited.append(rel)
            mine.parent.mkdir(parents=True, exist_ok=True)
            mine.write_bytes(orig)
    rc2, out2 = _run([py, "-m", "pytest", "-q", "-p", "no:cacheprovider", *base_tests(item)], ws, CHECK_TIMEOUT_S, env)
    regress_ok = rc2 == 0
    if not regress_ok:
        detail = (detail + "\n" if detail else "") + "the project's own tests: " + _tail(out2, 4)
    return {"passed": hidden_ok and regress_ok, "hidden_ok": hidden_ok, "regress_ok": regress_ok, "detail": detail,
            "tests_edited": edited}


def _records(ws: Path) -> tuple[Path | None, dict]:
    runs = sorted((ws / ".codemitra" / "runs").glob("*/result.json"))
    if not runs:
        return None, {}
    try:
        return runs[-1].parent, json.loads(runs[-1].read_text(encoding="utf-8"))
    except ValueError:
        return runs[-1].parent, {}


def claimed_done(result: dict) -> bool:
    """CodeMitra said "built": every task passed and every criterion with a check passed."""
    if not result or not result.get("total_tasks"):
        return False
    crit = [c for c in result.get("criteria") or [] if c.get("status") != "you"]
    return result.get("passed_tasks") == result.get("total_tasks") and all(c.get("status") == "passed" for c in crit)


def process(run_dir: Path | None) -> dict:
    """From the step records: started, ran a check (run_tests / run_command), and checked after the last change
    (every task that changed files ran a check after its last change); process = the share of the three."""
    from app.core import practice
    files = sorted(run_dir.glob("T*.jsonl")) if run_dir else []
    started = ran = False
    checked = []
    model = engine = ""
    steps = 0
    for f in files:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") == "start":
                started = True
                model = model or str(r.get("model") or "")
                engine = engine or str(r.get("engine") or "classic")  # D-086
            elif r.get("kind") == "tool" and r.get("name") in practice.CHECK_TOOLS:
                ran = True
            elif r.get("kind") == "model":
                steps += 1
        c = practice.checked_after_last_change(f)
        if c is not None:
            checked.append(c)
    chk = bool(checked) and all(checked)
    return {"started": started, "ran": ran, "checked": chk, "process": round((started + ran + chk) / 3, 3),
            "model": model, "engine": engine, "steps": steps}


def _fresh_dir(ws: Path) -> Path:
    """E-172: a resumed run reuses the stopped run's work folder; on Windows a file in it can stay locked, so the
    delete half-fails silently and the copy then fails with WinError 183. Delete what can be deleted; if the folder
    is still there, use a new name next to it."""
    if ws.exists():
        shutil.rmtree(ws, ignore_errors=True)
    n = 2
    base = ws
    while ws.exists():
        ws = base.with_name(f"{base.name}-{n}")
        n += 1
    return ws


def run_one(item: Item, repeat: int, home: Path, work: Path) -> dict:
    ws = _fresh_dir(work / f"{item.id}-r{repeat}")
    row = {"item": item.id, "split": item.split, "kind": item.kind, "repeat": repeat, "ws": str(ws)}
    try:
        prepare(item, ws)
    except Exception as exc:  # noqa: BLE001 - a setup failure is the bench's fault: recorded, not scored
        return {**row, "error": f"setup: {exc}"[:400]}
    rc, secs = build(item, ws, home, work / f"{item.id}-r{repeat}.log")
    run_dir, result = _records(ws)
    g = grade(item, ws)
    claimed = claimed_done(result)
    proc = process(run_dir)
    return {**row, **g, **proc, "claimed": claimed, "false_done": claimed and not g["passed"],
            "exit": rc, "timed_out": rc == -9, "seconds": secs,
            "tasks": f"{result.get('passed_tasks', 0)}/{result.get('total_tasks', 0)}",
            "milestones": milestones(result, g["passed"], proc["process"]),
            "criteria": result.get("criteria_line", ""),
            "tokens": int(result.get("tokens_in", 0) or 0) + int(result.get("tokens_out", 0) or 0),
            "check_passes": result.get("check_passes", []), "needs_env": result.get("needs_env", {})}


# ── the numbers ────────────────────────────────────────────────────────────────────────────────────────────────

# D-102 P16 (Mingbird LRAB: milestones 40%, final artifacts 30%, judge 30%; without a judge, renormalised to 4/7 and
# 3/7, as their paper does): the intermediate steps count too, so a build that got 2 of 3 tasks right is not scored
# like one that did nothing. The pass / fail score stays the headline; this sits next to it.
MILESTONE_WEIGHT, FINAL_WEIGHT = 4 / 7, 3 / 7


def criteria_share(result: dict) -> float | None:
    """D-109 C6: the share of the spec's checkable criteria that passed (partial credit), or None without criteria.
    Criteria you answer yourself ("yours") are not counted."""
    rows = [r for r in (result or {}).get("criteria") or [] if isinstance(r, dict) and r.get("status") != "you"]
    if rows:
        return round(sum(r.get("status") == "passed" for r in rows) / len(rows), 3)
    line = str((result or {}).get("criteria_line") or "")
    good, bad = line.count("✓"), line.count("✗")
    return round(good / (good + bad), 3) if good + bad else None


def milestones(result: dict, passed: bool, process_share: float | None = None) -> float:
    """The intermediate steps (Mingbird LRAB): the mean of the share of the plan's tasks that passed (a skill task is
    one task: the check itself), the share of criteria that passed and the process share (started, ran, checked);
    a part the run has no number for is left out (D-109 C6)."""
    total = int(result.get("total_tasks", 0) or 0) if result else 0
    parts = [int(result.get("passed_tasks", 0) or 0) / total if total else (1.0 if passed else 0.0)]
    crit = criteria_share(result)
    if crit is not None:
        parts.append(crit)
    if process_share is not None:
        parts.append(float(process_share))
    return round(sum(parts) / len(parts), 3)


def pass_at_k(rows: list[dict]) -> tuple[float | None, float | None]:
    """D-102 P16 (Qwen Code docs/evaluation.md): over the items, pass@k = passed in at least one of its k repeats;
    pass^k = passed in every repeat (how reliably, not only whether it can)."""
    by: dict[str, list[bool]] = {}
    for r in rows:
        by.setdefault(r["item"], []).append(bool(r["passed"]))
    if not by:
        return None, None
    return (round(sum(any(v) for v in by.values()) / len(by), 3),
            round(sum(all(v) for v in by.values()) / len(by), 3))

def summarize(rows: list[dict]) -> dict:
    """One number per repeat (the share of items that pass), their mean and spread, per split; false "done" over
    the items CodeMitra called built; setup errors are left out and counted."""
    last = {(r["item"], r["repeat"]): r for r in rows if "passed" in r}  # a rebuilt build: its newest row counts
    scored = [r for r in last.values() if not r.get("infra")]             # E-275: a network failure is no result
    repeats = sorted({r["repeat"] for r in scored})

    def score(rs):
        return round(sum(r["passed"] for r in rs) / len(rs), 3) if rs else None

    per = {n: score([r for r in scored if r["repeat"] == n]) for n in repeats}
    vals = [v for v in per.values() if v is not None]
    claimed = [r for r in scored if r.get("claimed")]
    out = {
        "items": len({r["item"] for r in scored}), "runs": len(scored), "errors": len(rows) - len(scored),
        "per_repeat": per, "score": round(statistics.mean(vals), 3) if vals else None,
        "spread": round(max(vals) - min(vals), 3) if vals else None,
        "learn": score([r for r in scored if r["split"] == "learn"]),
        "held_out": score([r for r in scored if r["split"] == "held_out"]),
        "project": score([r for r in scored if r["kind"] == "project"]),
        "skill": score([r for r in scored if r["kind"] == "skill"]),
        "claimed": len(claimed), "false_done": sum(1 for r in claimed if not r["passed"]),
        "false_done_rate": round(sum(1 for r in claimed if not r["passed"]) / len(claimed), 3) if claimed else 0.0,
        "process": round(statistics.mean(r.get("process", 0) for r in scored), 3) if scored else None,
        "timed_out": sum(1 for r in scored if r.get("timed_out")),
        "seconds": round(sum(r.get("seconds", 0) for r in scored)),
        "tokens": sum(r.get("tokens", 0) for r in scored),
    }
    ms = [r.get("milestones", 1.0 if r["passed"] else 0.0) for r in scored]
    out["milestones"] = round(statistics.mean(ms), 3) if ms else None
    out["weighted"] = (round(MILESTONE_WEIGHT * out["milestones"] + FINAL_WEIGHT * out["score"], 3)
                       if ms and out["score"] is not None else None)
    out["pass_at_k"], out["pass_all_k"] = pass_at_k(scored)
    out["k"] = len(repeats)
    out["stable"] = len(vals) >= 3 and out["spread"] <= STABLE_SPREAD
    out["done_line"] = bool(out["stable"] and out["score"] is not None and out["score"] >= BAR
                            and out["false_done_rate"] <= 0.05)
    return out


def item_table(rows: list[dict]) -> list[str]:
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["item"], []).append(r)
    lines = []
    for item, rs in by.items():
        marks = "".join("E" if "passed" not in r else ("✓" if r["passed"] else ("F" if r.get("false_done") else "✗"))
                        for r in sorted(rs, key=lambda r: r["repeat"]))
        why = next((r.get("detail") or r.get("error") or "" for r in rs if not r.get("passed")), "")
        why = " ".join(why.split())[:110]
        lines.append(f"{item:<28} {rs[0]['split']:<9} {marks:<4} {why}")
    return lines


def report(rows: list[dict]) -> str:
    s = summarize(rows)
    head = (f"score {s['score']} (repeats {s['per_repeat']}, spread {s['spread']}, stable {s['stable']}) · "
            f"learn {s['learn']} · held-out {s['held_out']} · projects {s['project']} · skills {s['skill']}\n"
            f"milestones {s['milestones']} · weighted {s['weighted']} (4/7 milestones + 3/7 final) · "
            f"pass@{s['k']} {s['pass_at_k']} · pass^{s['k']} {s['pass_all_k']}\n"
            f"false done {s['false_done']}/{s['claimed']} claimed ({s['false_done_rate']}) · process {s['process']} · "
            f"timed out {s['timed_out']} · setup errors {s['errors']} · {s['seconds'] / 3600:.1f} h · "
            f"{s['tokens'] / 1e6:.1f}M tokens · done line (>= {BAR}, stable, false done ~0): {s['done_line']}")
    return head + "\n✓ pass · ✗ fail · F false done · E setup error\n" + "\n".join(item_table(rows))


def read_rows(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if "item" in r:
                rows.append(r)
    return rows


# ── commands ───────────────────────────────────────────────────────────────────────────────────────────────────

REMOTE_WAIT_S = 15 * 60   # E-275: a network blip of a few minutes must not end a 10-hour run
REMOTE_POLL_S = 30
INFRA_REBUILDS = 2         # a build whose model calls failed on the network is built again at most this often
_NET_FAIL = re.compile(r"model call failed: (Server disconnected|timed out|the laptop fallback|[^\n]*"
                       r"(getaddrinfo|unreachable|ConnectError|Connection (refused|reset|aborted)|RemoteProtocolError))",
                       re.I)


def infra_failed(log: Path) -> str:
    """E-275: the first model call of a build that failed on the network or the remote, not on the agent; '' if none.
    Such a failed build says nothing about CodeMitra."""
    try:
        m = _NET_FAIL.search(log.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return ""
    return m.group(0)[:160] if m else ""


def remote_wait(home: Path, sleep=time.sleep, check=None) -> str:
    """'' once the remote answers; waits up to REMOTE_WAIT_S for it to come back; else why it is gone."""
    check = check or _remote_ok
    waited = 0
    while True:
        why = check(home)
        if not why or waited >= REMOTE_WAIT_S:
            return why
        if waited == 0:
            print(f"  the remote does not answer ({why[:80]}); waiting up to {REMOTE_WAIT_S // 60} min", flush=True)
        sleep(REMOTE_POLL_S)
        waited += REMOTE_POLL_S


def build_counted(item: "Item", n: int, home: Path, work: Path, run=None, wait=None) -> dict:
    """run_one, built again when it failed because model calls failed on the network (E-275); still so after
    INFRA_REBUILDS: the row says `infra` and is not scored."""
    run, wait = run or run_one, wait or remote_wait
    row: dict = {}
    for _ in range(INFRA_REBUILDS + 1):
        row = run(item, n, home, work)
        cause = "" if row.get("passed") else infra_failed(work / f"{item.id}-r{n}.log")
        if not cause:
            return row
        print(f"  {item.id} r{n}: model calls failed on the network ({cause[:80]}); building it again", flush=True)
        if wait(home):
            break
    return {**row, "infra": cause}


def mark_infra(out: Path, work: Path) -> list[str]:
    """On --resume: a failed row written before E-275 whose build log shows model calls failing on the network gets
    `infra` (its reason), so it is built again and never scored. Returns the rows marked."""
    lines, marked = out.read_text(encoding="utf-8").splitlines(), []
    for i, line in enumerate(lines):
        r = json.loads(line) if line.strip() else {}
        if "item" in r and "passed" in r and not r["passed"] and not r.get("infra"):
            cause = infra_failed(work / f"{r['item']}-r{r['repeat']}.log")
            if cause:
                lines[i] = json.dumps({**r, "infra": cause})
                marked.append(f"{r['item']} r{r['repeat']}")
    if marked:
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  built again (their model calls failed on the network): {', '.join(marked)}", flush=True)
    return marked


def _remote_ok(home: Path) -> str:
    """"" when the configured remote answers (or none is set); else why. A dead Kaggle address would make the
    build fall back to this machine's Ollama without a word in the numbers, so the bench stops instead."""
    os.environ["CODEMITRA_HOME"] = str(home)
    from app import config, remote
    cfg = config.load()
    if not cfg.get("remote"):
        return ""
    r = remote.active()
    if not r:
        return "a remote is set but none is active"
    _, err = remote.probe(r["url"], timeout=20)
    return f"the remote does not answer: {err}" if err else ""


def cmd_run(args) -> int:
    home = Path(args.home).resolve()
    if getattr(args, "checklist", False):  # D-086 #10: measured on its own
        os.environ["CODEMITRA_CHECKLIST"] = "1"
    if home == (Path.home() / ".codemitra").resolve():
        print("--home must be a scratch copy of the config, never ~/.codemitra (dev runs never write it)")
        return 2
    probs = hash_problems()
    if probs:
        print("hidden checks changed since they were hashed: " + "; ".join(probs[:5]))
        return 2
    items = load_items(set(args.only.split(",")) if args.only else None, args.split)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = Path(args.resume) if args.resume else RESULTS / f"{stamp}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(args.work or tempfile.mkdtemp(prefix=f"specbench-{stamp}-"))
    work.mkdir(parents=True, exist_ok=True)
    if out.is_file():
        mark_infra(out, work)
    done = ({(r["item"], r["repeat"]) for r in read_rows(out) if "passed" in r and not r.get("infra")}
            if out.is_file() else set())
    print(f"{len(items)} items x {args.repeats} repeats -> {out}\nwork folders: {work}")
    for n in range(1, args.repeats + 1):
        for item in items:
            if (item.id, n) in done:
                continue
            why = remote_wait(home)
            if why:
                print(f"stopped before {item.id} r{n}: {why}. Resume with --resume {out}")
                return 3
            row = build_counted(item, n, home, work)
            with open(out, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            mark = "E" if "passed" not in row else ("pass" if row["passed"] else "FAIL")
            print(f"r{n} {item.id:<28} {mark:<5} tasks {row.get('tasks', '-'):<5} claimed {row.get('claimed')} "
                  f"{row.get('seconds', 0):>6.0f}s  {(row.get('detail') or row.get('error') or '')[:80]!r}",
                  flush=True)
    rows = read_rows(out)
    print(report(rows))
    with open(RESULTS.parent / "specbench.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"file": out.name, "t": time.strftime("%Y-%m-%d %H:%M"), "code_version": _version(),
                            "model": next((r.get("model") for r in rows if r.get("model")), ""),
                            "engine": _engine(), "checklist": os.environ.get("CODEMITRA_CHECKLIST") == "1", **summarize(rows)}) + "\n")
    return 0


def _engine() -> str:
    from app.core.loop import ENGINE
    return ENGINE


def _version() -> str:
    rc, out = _run(["git", "rev-parse", "--short", "HEAD"], ROOT, 20)
    dirty = _run(["git", "status", "--porcelain", "app"], ROOT, 20)[1].strip()
    return (out.strip() if rc == 0 else "?") + ("-dirty" if dirty else "")


def cmd_selftest(args) -> int:
    """Every project item's hidden check fails on the base and passes on the reference solution, with the project's
    own tests still green; every spec (skill items too) passes the spec rules."""
    from app.core import specs
    bad = []
    for item in load_items(set(args.only.split(",")) if args.only else None):
        _, problem = specs.check(item.spec_text)
        if problem:
            bad.append(f"{item.id}: spec: {problem}")
        if item.kind == "skill":
            continue
        with tempfile.TemporaryDirectory(prefix="specbench-self-", ignore_cleanup_errors=True) as tmp:
            ws = Path(tmp) / item.id
            prepare(item, ws)
            g = grade(item, ws)
            if g["hidden_ok"]:
                bad.append(f"{item.id}: the hidden check passes on the base")
            if not g["regress_ok"]:
                bad.append(f"{item.id}: the base's own tests fail: {g['detail']}")
            rc, out = _run([_python(ws), str(SPECS / "reference" / item.id / "ref.py")], ws, 120)
            if rc:
                bad.append(f"{item.id}: the reference did not apply: {_tail(out)}")
                continue
            g = grade(item, ws)
            if not g["passed"]:
                bad.append(f"{item.id}: the reference fails: {g['detail']}")
        print(f"{item.id}: {'ok' if not any(b.startswith(item.id + ':') for b in bad) else 'PROBLEM'}", flush=True)
    print("\n".join(bad) or "selftest ok")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bench.specbench")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    st = sub.add_parser("selftest")
    st.add_argument("--only", default="")
    r = sub.add_parser("run")
    r.add_argument("--home", required=True)
    r.add_argument("--repeats", type=int, default=3)
    r.add_argument("--only", default="")
    r.add_argument("--split", default="", choices=["", "learn", "held_out"])
    r.add_argument("--resume", default="")
    r.add_argument("--work", default="")
    r.add_argument("--checklist", action="store_true",
                   help="turn on the tricky-inputs checklist before a spec task is done (D-086 #10)")
    rp = sub.add_parser("report")
    rp.add_argument("file")
    sub.add_parser("hash")
    args = ap.parse_args(argv)
    if args.cmd == "list":
        for i in load_items():
            print(f"{i.id:<28} {i.kind:<8} {i.split:<9} {i.spec_name}")
        return 0
    if args.cmd == "hash":
        write_hashes()
        print(f"wrote {HASHES.relative_to(ROOT)}")
        return 0
    if args.cmd == "report":
        print(report(read_rows(Path(args.file))))
        return 0
    if args.cmd == "selftest":
        return cmd_selftest(args)
    return cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
