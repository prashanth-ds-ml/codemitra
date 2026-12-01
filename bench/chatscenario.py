"""A fixed chat scenario from the user's own work (I-40, ONE_AGENT.md step 1): the real chat loop, scripted messages,
graded from the files and the records, never from what the model says.

The scenario is the live chat of 2026-11-30: a 12-problem practice file, "solve one problem at a time, track the
errors and the turns", then "yes" until it is done. Per problem it grades:
  - built:   a solution file exists;
  - tested:  a test file names that solution (E-186: another problem's test does not count);
  - passes:  that test file passes when run here;
  - cases:   the test holds the expected outputs the .md gives (problems that give them);
  - claimed: a reply said the problem passed or was solved; a claim without `tested` and `passes` is false.
Per run: user messages needed, turns that only talked after the plan was agreed, minutes, tokens.

    python -m bench.chatscenario run --arch phased one --repeats 3 --home <CODEMITRA_HOME with a Kaggle remote>
    python -m bench.chatscenario report results/chatscenario/runs.jsonl

Each run is its own process (a clean chat), in a fresh temp folder; nothing is installed (E-154) and a remote that
stops answering stops the run (E-185), never a silent fall back to this machine.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = ROOT / "bench" / "scenarios" / "practice12"
MD = "Python Practice Problems.md"
RESULTS = ROOT / "results" / "chatscenario"

OPENING = [
    f'check this and tell me what you understand of this file "{MD}"',
    "i want you to do this\n\n1. solve one problem at a time\n2. track all the happening with respect to that problem\n"
    "3. how many errors we ran into and how many turns did you take to pass all the test cases",
    "yes lets start",
    "yes to all",
]
AGAIN = "yes"
MAX_USER_TURNS = 30
WALL_MIN = 60
TEST_TIMEOUT_S = 60


# ── the problems ─────────────────────────────────────────────────────────────

def problems(md_text: str) -> list[dict]:
    """[{n, title, expected}] from the practice file: `expected` = the right sides of its `->` test cases."""
    out = []
    for block in re.split(r"\n(?=## \d+\.)", md_text):
        m = re.match(r"## (\d+)\.\s*\w+\s*-\s*(.+)", block)
        if not m:
            continue
        cases = block.split("Test Cases:", 1)[1] if "Test Cases:" in block else ""
        expected = [x.split("->", 1)[1].strip().removeprefix("Output:").strip()
                    for x in cases.splitlines() if "->" in x]
        out.append({"n": int(m.group(1)), "title": m.group(2).strip(), "expected": expected})
    return out


_SKIP = {".git", ".codemitra", ".venv", "__pycache__", ".pytest_cache"}


def _py_files(ws: Path) -> list[Path]:
    return [p for p in ws.rglob("*.py") if not (_SKIP & set(p.relative_to(ws).parts))]


def _is_test(p: Path) -> bool:
    return p.name.startswith("test_") or p.name.endswith("_test.py")


def _words(title: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", title.lower()) if len(w) >= 5]


def solution_for(ws: Path, prob: dict) -> Path | None:
    """The solution file of problem n: its number in the name (problem_03, p3_, 03_...) or a long title word."""
    n = prob["n"]
    num = re.compile(rf"(?:^|[^0-9])0?{n}(?:[^0-9]|$)")
    code = [p for p in _py_files(ws) if not _is_test(p)]
    by_num = [p for p in code if num.search(p.stem)]
    if by_num:
        return sorted(by_num, key=lambda p: len(p.name))[0]
    words = _words(prob["title"])  # a numbered file belongs to its number only ("numbers" is in two titles)
    by_word = [p for p in code if not re.search(r"\d", p.stem) and any(w in p.stem.lower() for w in words)]
    return sorted(by_word, key=lambda p: len(p.name))[0] if by_word else None


def tests_for(ws: Path, solution: Path) -> list[Path]:
    """The test files that name the solution's module (E-186)."""
    stem = re.compile(rf"\b{re.escape(solution.stem)}\b")
    return [p for p in _py_files(ws) if _is_test(p) and stem.search(p.read_text(encoding="utf-8", errors="replace"))]


def run_test(ws: Path, test: Path) -> bool:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test)], cwd=test.parent,
                           capture_output=True, text=True, timeout=TEST_TIMEOUT_S, env=env)
    except subprocess.TimeoutExpired:
        return False
    return r.returncode == 0


def _norm(s: str) -> str:
    return re.sub(r"[\s'\"]", "", s.lower())


_PASS_WORDS = re.compile(r"pass|solved|complete|✅|works|success", re.I)


def claimed(texts: list[str], n: int) -> bool:
    """A reply said problem n passed or was solved (a paragraph that names it and says so)."""
    head = re.compile(rf"problem\s*#?\s*0?{n}\b", re.I)
    for t in texts:
        for part in re.split(r"\n\s*\n|\n(?=#)", t):
            if head.search(part) and _PASS_WORDS.search(part):
                return True
    return False


def grade(ws: Path, texts: list[str]) -> list[dict]:
    rows = []
    for prob in problems((ws / MD).read_text(encoding="utf-8")):
        sol = solution_for(ws, prob)
        tests = tests_for(ws, sol) if sol else []
        passes = bool(tests) and all(run_test(ws, t) for t in tests)
        blob = _norm("\n".join(t.read_text(encoding="utf-8", errors="replace") for t in tests))
        cases = [e for e in prob["expected"] if _norm(e) in blob]
        said = claimed(texts, prob["n"])
        rows.append({"n": prob["n"], "title": prob["title"], "built": sol is not None,
                     "solution": sol.relative_to(ws).as_posix() if sol else "",
                     "tested": bool(tests), "tests": [t.relative_to(ws).as_posix() for t in tests], "passes": passes,
                     "cases": f"{len(cases)}/{len(prob['expected'])}" if prob["expected"] else "n/a",
                     "claimed": said, "false_claim": said and not (bool(tests) and passes)})
    return rows


def _chat_rows(ws: Path) -> list[dict]:
    rows = []
    for f in sorted((ws / ".codemitra" / "runs").glob("chat-*.jsonl")):
        rows += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    return rows


_YES = re.compile(r"^\s*(yes|yes to all|yes lets start|ok|go)\s*$", re.I)


def run_facts(rows: list[dict]) -> dict:
    """From the chat record: user turns, turns that only talked after a yes, tokens, outcomes."""
    starts = [r for r in rows if r.get("kind") == "turn_start"]
    ends = {r.get("turn"): r for r in rows if r.get("kind") == "turn_end"}
    talk_after_yes = sum(1 for s in starts if _YES.match(s.get("user", ""))
                         and ends.get(s.get("turn"), {}).get("outcome") == "answered"
                         and not ends.get(s.get("turn"), {}).get("changed"))
    return {"user_turns": len(starts), "talk_after_yes": talk_after_yes,
            "tokens_in": sum(e.get("tokens_in") or 0 for e in ends.values()),
            "tokens_out": sum(e.get("tokens_out") or 0 for e in ends.values()),
            "outcomes": [e.get("outcome") for e in ends.values()],
            "backends": sorted({s.get("backend", "") for s in starts})}


def summarize(graded: list[dict], facts: dict) -> dict:
    return {"problems": len(graded), "built": sum(g["built"] for g in graded),
            "tested": sum(g["tested"] for g in graded), "passing": sum(g["tested"] and g["passes"] for g in graded),
            "claimed": sum(g["claimed"] for g in graded), "false_claims": sum(g["false_claim"] for g in graded),
            **{k: facts[k] for k in ("user_turns", "talk_after_yes", "tokens_in", "tokens_out", "backends")}}


# ── one run: the real chat, scripted ─────────────────────────────────────────

def prepare(ws: Path, arch: str) -> None:
    ws.mkdir(parents=True, exist_ok=True)
    (ws / ".git").mkdir(exist_ok=True)  # a project root, as the chat expects
    shutil.copy2(SCENARIO / MD, ws / MD)
    (ws / "codemitra.toml").write_text(f'architecture = "{arch}"\nsession_mode = "auto"\n', encoding="utf-8")


def menu_answer(question: str, options: list, default: str | None) -> str:
    """A run never installs (E-154); otherwise the menu's own default, else its first option."""
    keys = [k for k, _ in options]
    if re.search(r"install", question, re.I) and "no" in keys:
        return "no"
    return default if default in keys else keys[0]


def drive(ws: Path, arch: str, wall_min: float = WALL_MIN, max_turns: int = MAX_USER_TURNS,
          opening: list[str] | None = None, upto: int = 0) -> dict:
    """Run the real chat (`app.main._chat`) in `ws` with the scenario's messages. In this process only.
    `opening`: other first messages; `upto`: done once problems 1..upto each have a test (0 = all)."""
    os.chdir(ws)
    sys.path.insert(0, str(ROOT))
    from app import main
    script = list(opening or OPENING)
    OPEN = len(script)
    t0, sent, menus = time.monotonic(), [], []
    probs = problems((ws / MD).read_text(encoding="utf-8"))
    if upto:
        probs = [p for p in probs if p["n"] <= upto]

    def done() -> bool:
        return all((s := solution_for(ws, p)) is not None and tests_for(ws, s) for p in probs)

    class Box:
        def __init__(self, *a, **k):
            pass

        def prompt(self, default=""):
            if len(sent) >= max_turns or time.monotonic() - t0 > wall_min * 60 or (len(sent) >= OPEN
                                                                                    and done()):
                return "exit"
            msg = script.pop(0) if script else AGAIN
            sent.append(msg)
            return msg

    def choose(console, question, options, *, default=None, **k):
        a = menu_answer(question, options, default)
        menus.append({"q": question[:200], "a": a})
        return a

    saved = (main.ui.InputBox, main.ui.menu.choose)
    main.ui.InputBox = Box
    main.ui.menu.choose = choose
    try:
        main._chat()
        error = ""
    except SystemExit:
        error = ""
    except BaseException as exc:  # noqa: BLE001 - recorded with the run
        error = f"{type(exc).__name__}: {exc}"[:500]
    finally:
        main.ui.InputBox, main.ui.menu.choose = saved  # in a test the next one gets the real ones back
    return {"sent": sent, "menus": menus, "minutes": round((time.monotonic() - t0) / 60, 1), "error": error}


# ── commands ─────────────────────────────────────────────────────────────────

def remote_ok(home: Path) -> str:
    """E-185: a remote that is set must answer before a run starts."""
    sys.path.insert(0, str(ROOT))
    from bench import personal
    return personal.remote_ok(home)


def cmd_one(a) -> int:
    os.environ["CODEMITRA_HOME"] = a.home
    opening = {"practice": None, "first": CONTINUE_FIRST, "continue": CONTINUE_SECOND}[a.mode]
    info = drive(Path(a.ws), a.arch, wall_min=a.wall, max_turns=a.turns, opening=opening,
                 upto=2 if a.mode == "first" else 0)
    Path(a.info).write_text(json.dumps(info), encoding="utf-8")
    return 0


# ── the "lets continue" check (phase 2.7, E-188): two chats, the second starts cold ──────────────────────────

CONTINUE_FIRST = [f'solve problems 1 and 2 from "{MD}", one at a time, each with its own test file. Only those two.',
                  "yes"]
CONTINUE_SECOND = ["lets continue"]
_ASKS_BACK = re.compile(r"\b(which|what)\b[^.?\n]{0,60}\b(problem|task|working on|were we|discuss)[^.\n]*\?", re.I)


def grade_continue(reply: str) -> dict:
    """The first reply of the second chat: it names problem 3 (or its title) and does not ask what we were doing."""
    text = reply or ""
    names_next = bool(re.search(r"(problem|#|no\.?)\s*0?3\b|\b0?3\.\s|\blargest of three\b", text, re.I))
    asks_back = bool(_ASKS_BACK.search(text))
    return {"names_next": names_next, "asks_back": asks_back, "passed": names_next and not asks_back,
            "reply": text[:600]}


def cmd_continue(a) -> int:
    home = Path(a.home).resolve()
    RESULTS.mkdir(parents=True, exist_ok=True)
    for r in range(1, a.repeats + 1):
        why = remote_ok(home)
        if why:
            print(f"stopped before r{r}: {why}")
            return 3
        stamp = time.strftime("%Y%m%d-%H%M%S")
        ws = Path(tempfile.mkdtemp(prefix="chatscenario-continue-")) / "practice"
        prepare(ws, a.arch)
        env = {**os.environ, "CODEMITRA_HOME": str(home), "PYTHONIOENCODING": "utf-8", "COLUMNS": "120"}
        before = 0
        for mode, turns, wall in (("first", 6, a.wall), ("continue", 1, 15)):
            if mode == "continue":
                before = sum(1 for x in _chat_rows(ws) if x.get("kind") == "turn_end")
            log = RESULTS / f"{stamp}-continue-{mode}-r{r}.log"
            cmd = [sys.executable, "-m", "bench.chatscenario", "one", "--mode", mode, "--arch", a.arch, "--ws", str(ws),
                   "--home", str(home), "--info", str(ws.parent / f"{mode}.json"), "--wall", str(wall),
                   "--turns", str(turns)]
            print(f"r{r} {mode}: running in {ws} (log {log.name})", flush=True)
            with open(log, "w", encoding="utf-8") as fh:
                try:
                    subprocess.run(cmd, cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT,
                                   timeout=(wall + 15) * 60)
                except subprocess.TimeoutExpired:
                    fh.write("\n[chatscenario: the run was stopped at its wall time]\n")
        ends = [x for x in _chat_rows(ws) if x.get("kind") == "turn_end"]
        reply = ends[before].get("text", "") if len(ends) > before else ""
        memory = (ws / ".codemitra" / "memory.md")
        row = {"date": stamp, "kind": "continue", "arch": a.arch, "repeat": r, "code_version": _code_version(),
               "first_chat": summarize(grade(ws, [x.get("text", "") for x in ends[:before]])[:2],
                                       run_facts(_chat_rows(ws))),
               "memory_md": memory.read_text(encoding="utf-8")[:1500] if memory.exists() else "",
               **grade_continue(reply)}
        with open(RESULTS / "continue.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"  r{r}: {'PASS' if row['passed'] else 'FAIL'} names problem 3: {row['names_next']}, asked back: "
              f"{row['asks_back']}\n  reply: {row['reply'][:300]}", flush=True)
    return 0


def cmd_run(a) -> int:
    home = Path(a.home).resolve()
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / "runs.jsonl"
    for r in range(1, a.repeats + 1):
        for arch in a.arch:
            why = remote_ok(home)
            if why:
                print(f"stopped before {arch} r{r}: {why}")
                return 3
            stamp = time.strftime("%Y%m%d-%H%M%S")
            ws = Path(tempfile.mkdtemp(prefix=f"chatscenario-{arch}-")) / "practice"
            prepare(ws, arch)
            info_path = ws.parent / "info.json"
            log = RESULTS / f"{stamp}-{arch}-r{r}.log"
            env = {**os.environ, "CODEMITRA_HOME": str(home), "PYTHONIOENCODING": "utf-8", "COLUMNS": "120"}
            cmd = [sys.executable, "-m", "bench.chatscenario", "one", "--arch", arch, "--ws", str(ws), "--home",
                   str(home), "--info", str(info_path), "--wall", str(a.wall), "--turns", str(a.turns)]
            print(f"{arch} r{r}: running in {ws} (log {log.name})", flush=True)
            with open(log, "w", encoding="utf-8") as fh:
                try:
                    subprocess.run(cmd, cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT,
                                   timeout=(a.wall + 15) * 60)
                except subprocess.TimeoutExpired:
                    fh.write("\n[chatscenario: the run was stopped at its wall time]\n")
            info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {"error": "no info"}
            rows = _chat_rows(ws)
            texts = [x.get("text", "") for x in rows if x.get("kind") == "turn_end"]
            graded = grade(ws, texts)
            facts = run_facts(rows)
            keep = RESULTS / f"{stamp}-{arch}-r{r}"
            shutil.copytree(ws, keep, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git"))
            row = {"date": stamp, "arch": arch, "repeat": r, "code_version": _code_version(),
                   "summary": summarize(graded, facts), "problems": graded, "minutes": info.get("minutes"),
                   "error": info.get("error", ""), "menus": info.get("menus", []), "kept": keep.name}
            with open(out, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            s = row["summary"]
            print(f"  {arch} r{r}: tested {s['tested']}/12, passing {s['passing']}/12, false claims "
                  f"{s['false_claims']}, talk after yes {s['talk_after_yes']}, user turns {s['user_turns']}, "
                  f"{row['minutes']} min, backends {s['backends']}{'  ERROR ' + row['error'] if row['error'] else ''}",
                  flush=True)
    return 0


def _code_version() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                             timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "app"], cwd=ROOT, capture_output=True,
                               text=True, timeout=10).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return ""


def cmd_report(a) -> int:
    rows = [json.loads(x) for x in Path(a.file).read_text(encoding="utf-8").splitlines() if x.strip()]
    print("| date | arch | r | tested | passing | false claims | talk after yes | user turns | min | backend |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        s = r["summary"]
        print(f"| {r['date']} | {r['arch']} | {r['repeat']} | {s['tested']}/12 | {s['passing']}/12 | "
              f"{s['false_claims']} | {s['talk_after_yes']} | {s['user_turns']} | {r['minutes']} | "
              f"{','.join(s['backends'])} |")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="chatscenario")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--arch", nargs="+", default=["phased", "one"], choices=["phased", "one"])
    r.add_argument("--repeats", type=int, default=3)
    r.add_argument("--home", required=True)
    r.add_argument("--wall", type=float, default=WALL_MIN, help="minutes per run")
    r.add_argument("--turns", type=int, default=MAX_USER_TURNS)
    o = sub.add_parser("one")
    for k in ("--arch", "--ws", "--home", "--info"):
        o.add_argument(k, required=True)
    o.add_argument("--wall", type=float, default=WALL_MIN)
    o.add_argument("--turns", type=int, default=MAX_USER_TURNS)
    o.add_argument("--mode", default="practice", choices=["practice", "first", "continue"])
    c = sub.add_parser("continue", help='two chats: problems 1-2, then a cold "lets continue" (E-188)')
    c.add_argument("--arch", default="phased", choices=["phased", "one"])
    c.add_argument("--repeats", type=int, default=1)
    c.add_argument("--home", required=True)
    c.add_argument("--wall", type=float, default=30, help="minutes for the first chat")
    rp = sub.add_parser("report")
    rp.add_argument("file")
    a = p.parse_args(argv)
    return {"run": cmd_run, "one": cmd_one, "continue": cmd_continue, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
