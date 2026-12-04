"""I-39 personal layer: bug-fix tasks generated from your own projects (the SWE-smith idea), fresh every round.

    make  copy a project whose tests pass, plant one small bug in a real function (a comparison flipped, + and -
          swapped, a number off by one), keep it only when 1-5 of the project's tests then fail; those tests'
          files are hidden and the task is a bug report written from the failure. A seed picks the bugs, so every
          round is new and the model has never seen it; the split (learn / held-out) is fixed by the task id.
    run   each task in a fresh copy: CodeMitra gets the bug report (not the tests), works until it says done; then
          the hidden tests go back and the project's whole suite decides. A "done" the suite fails is a false "done".
          `--tests visible` (D-096): the failing tests stay in the folder, read-only (how a bug in your own project
          looks: the test is there). `--engine flow`: the fixed flows (solve_flow.solve) instead of the tool loop.

  python -m bench.personal make --project trip|neon|brick|PATH [--seed 1] [--n 10] [--out DIR]
  python -m bench.personal run --tasks DIR --home SCRATCH_HOME [--only id,id] [--resume FILE]
                               [--tests hidden|visible] [--engine loop|flow]
  python -m bench.personal report FILE

The project snapshots are bench/specs/projects (the user's trip, neon, brick); a project with `packages` in
bench/specs/items.toml gets its own .venv (runs never install into this Python, L-060).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "bench" / "specs" / "projects"
RESULTS = ROOT / "results" / "personal"
TEST_TIMEOUT_S = 300
SKIP_DIRS = {"tests", "test", ".venv", "venv", "__pycache__", ".git", ".codemitra", "build", "dist"}
MAX_FAILING = 5
HELD_OUT_EVERY = 3     # every third task id (by hash) is held out

FLIPS = {"<": "<=", "<=": "<", ">": ">=", ">=": ">", "==": "!=", "!=": "=="}
OP_TEXT = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}


# ── the project ───────────────────────────────────────────────────────────────────────────────────────────────

def project_source(project: str) -> Path:
    p = PROJECTS / project
    return p if p.is_dir() else Path(project).resolve()


def packages_of(project: str) -> list[str]:
    try:
        import tomllib
        cfg = tomllib.loads((ROOT / "bench" / "specs" / "items.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return list((cfg.get("projects", {}).get(project) or {}).get("packages") or [])


def python_of(ws: Path) -> str:
    for exe in ("Scripts/python.exe", "bin/python"):
        if (ws / ".venv" / exe).is_file():
            return str(ws / ".venv" / exe)
    return sys.executable


def copy_project(project: str, ws: Path) -> None:
    """A fresh copy, with its own .venv when the project needs packages (made with uv, never this Python)."""
    if ws.exists():
        shutil.rmtree(ws, ignore_errors=True)
    shutil.copytree(project_source(project), ws, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".codemitra",
                                                                              ".pytest_cache", ".git"))
    pkgs = packages_of(project)
    if pkgs:
        steps = (lambda: ["uv", "venv", "-q", ".venv", "--python", "3.11"],
                 # E-181: the project's python, read after the .venv exists (read before, it was this Python)
                 lambda: ["uv", "pip", "install", "-q", "--python", venv_python(ws), "pytest", *pkgs])
        for step in steps:
            cmd = step()
            p = subprocess.run(cmd, cwd=ws, capture_output=True, text=True, timeout=900)
            if p.returncode:
                raise RuntimeError(f"{' '.join(cmd[:3])} failed: {(p.stdout + p.stderr)[-400:]}")


def venv_python(ws: Path) -> str:
    """The project's own .venv python; never this Python (L-060: runs never install into it)."""
    for exe in ("Scripts/python.exe", "bin/python"):
        if (ws / ".venv" / exe).is_file():
            return str(ws / ".venv" / exe)
    raise RuntimeError(f"no .venv in {ws}: refusing to install into this Python")


def run_tests(ws: Path, *paths: str) -> tuple[bool, list[str], str]:
    """(all pass, the failing test ids, output). Paths limit the run (the hidden files when grading)."""
    # E-184: a one-token bug often keeps the file's size, and planted within the second of the last run it keeps the
    # mtime Python's bytecode cache checks too: the old .pyc ran and the bug looked "not caught". No cache, ever.
    for cache in [d for d in ws.rglob("__pycache__") if ".venv" not in d.relative_to(ws).parts]:
        shutil.rmtree(cache, ignore_errors=True)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        p = subprocess.run([python_of(ws), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", *paths], cwd=ws,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TEST_TIMEOUT_S,
                           env=env)
        out = p.stdout + p.stderr
        failed = sorted(set(re.findall(r"^FAILED (\S+?)(?: - |$)", out, re.M)))
        return p.returncode == 0, failed, out
    except subprocess.TimeoutExpired:
        return False, [], "timed out"


# ── planting a bug ────────────────────────────────────────────────────────────────────────────────────────────

def mutation_sites(path: Path, rel: str) -> list[dict]:
    """Every one-token change in a function body: a comparison flipped, + and - swapped, an int off by one."""
    text = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    lines = text.splitlines(keepends=True)
    sites = []
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for node in ast.walk(fn):
            if getattr(node, "lineno", None) is None or node.lineno != getattr(node, "end_lineno", None):
                continue  # one-line nodes only (and `arguments` etc. have no position)
            line = lines[node.lineno - 1] if node.lineno - 1 < len(lines) else ""
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in OP_TEXT:
                old = OP_TEXT[type(node.ops[0])]
                a, b = node.left.end_col_offset, node.comparators[0].col_offset
                seg = line[a:b]
                i = seg.find(old)
                if i >= 0 and not (old in ("<", ">") and seg[i:i + 2] in ("<=", ">=")):
                    sites.append({"file": rel, "line": node.lineno, "col": a + i, "old": old, "new": FLIPS[old],
                                  "function": fn.name, "kind": "comparison"})
            elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
                old, new = ("+", "-") if isinstance(node.op, ast.Add) else ("-", "+")
                a, b = node.left.end_col_offset, node.right.col_offset
                i = line[a:b].find(old)
                if i >= 0:
                    sites.append({"file": rel, "line": node.lineno, "col": a + i, "old": old, "new": new,
                                  "function": fn.name, "kind": "arithmetic"})
            elif (isinstance(node, ast.Constant) and type(node.value) is int and not isinstance(node.value, bool)
                  and 0 <= node.value <= 1000):
                old = line[node.col_offset:node.end_col_offset]
                if old == str(node.value):
                    sites.append({"file": rel, "line": node.lineno, "col": node.col_offset, "old": old,
                                  "new": str(node.value + 1), "function": fn.name, "kind": "off_by_one"})
    return sites


def apply_site(ws: Path, site: dict) -> str:
    """Plant the bug; returns the file's original text (to undo it)."""
    path = ws / site["file"]
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    line = lines[site["line"] - 1]
    assert line[site["col"]:site["col"] + len(site["old"])] == site["old"], site
    lines[site["line"] - 1] = line[:site["col"]] + site["new"] + line[site["col"] + len(site["old"]):]
    path.write_text("".join(lines), encoding="utf-8")
    return text


def source_files(ws: Path) -> list[str]:
    out = []
    for p in sorted(ws.rglob("*.py")):
        rel = p.relative_to(ws)
        if set(rel.parts[:-1]) & SKIP_DIRS or rel.name.startswith("test_") or rel.name == "conftest.py":
            continue
        out.append(rel.as_posix())
    return out


def task_id(project: str, site: dict) -> str:
    key = f"{project}:{site['file']}:{site['line']}:{site['col']}:{site['old']}>{site['new']}"
    return f"{Path(project).name}-{hashlib.sha1(key.encode()).hexdigest()[:8]}"


def split_of(tid: str) -> str:
    return "held_out" if int(hashlib.sha1(tid.encode()).hexdigest(), 16) % HELD_OUT_EVERY == 0 else "learn"


def bug_report(failing: list[str], output: str) -> str:
    """What a user would write: the symptom (the assertion that fails), not the test or the fix."""
    lines = [x.strip() for x in output.splitlines() if x.strip().startswith(("E ", "assert ", "AssertionError"))]
    symptom = "\n".join(lines[:6]) or "a check of this behaviour now fails"
    names = ", ".join(f.split("::")[-1] for f in failing[:3])
    return (f"Something that used to work is now broken. A check named {names} fails with:\n\n{symptom}\n\n"
            "Find the cause in the code and fix it. The tests that show it are not in the folder: write a test of "
            "your own that shows the bug first, then make it pass without breaking the other tests.")


def make(project: str, seed: int, n: int, out: Path, work: Path | None = None, max_tries: int = 120) -> list[dict]:
    work = work or Path(tempfile.mkdtemp(prefix="personal-make-"))
    ws = work / "base"
    copy_project(project, ws)
    ok, failed, output = run_tests(ws)
    if not ok:
        raise RuntimeError(f"the project's tests must pass first: {failed[:5] or output[-300:]}")
    sites = [s for f in source_files(ws) for s in mutation_sites(ws / f, f)]
    random.Random(seed).shuffle(sites)
    tasks: list[dict] = []
    for site in sites[:max_tries]:
        if len(tasks) >= n:
            break
        original = apply_site(ws, site)
        try:
            ok, failed, output = run_tests(ws)
        finally:
            (ws / site["file"]).write_text(original, encoding="utf-8")
        if ok or not failed or len(failed) > MAX_FAILING:
            continue  # not caught by the tests, or so broken it is not a realistic bug
        tid = task_id(project, site)
        hidden = sorted({f.split("::")[0] for f in failed})
        tasks.append({"id": tid, "project": project, "split": split_of(tid), "seed": seed, "site": site,
                      "failing": failed, "hidden_files": hidden, "prompt": bug_report(failed, output)})
    out.mkdir(parents=True, exist_ok=True)
    (out / "tasks.json").write_text(json.dumps(tasks, indent=2), encoding="utf-8")
    return tasks


# ── running a task ────────────────────────────────────────────────────────────────────────────────────────────

TESTS_MODES = ("hidden", "visible")
ENGINES = ("loop", "flow")


def prepare_task(task: dict, ws: Path, keep_tests: bool = False) -> dict:
    """A fresh copy with the bug planted; the failing tests' files are kept aside for grading and taken out unless
    `keep_tests` (visible mode: they stay, read-only)."""
    copy_project(task["project"], ws)
    apply_site(ws, task["site"])
    hidden = {}
    for rel in task["hidden_files"]:
        p = ws / rel
        if p.is_file():
            hidden[rel] = p.read_text(encoding="utf-8")
            if not keep_tests:
                p.unlink()
    return hidden


def visible_prompt(task: dict) -> str:
    """The bug report with the failing test named and in the folder (D-096 visible mode)."""
    head = task["prompt"].split("\n\nFind the cause")[0]
    ids = ", ".join(task["failing"][:3])
    return (f"{head}\n\nThe failing test is in the folder: {ids}. Find the cause in the code and fix it. The test is "
            "correct: do not change it. The other tests must keep passing.")


def grade(ws: Path, hidden: dict) -> tuple[bool, str]:
    """The tests' original files go back (taken out, or edited despite read-only), then the whole suite decides."""
    for rel, text in hidden.items():
        (ws / rel).parent.mkdir(parents=True, exist_ok=True)
        (ws / rel).write_text(text, encoding="utf-8")
    ok, failed, out = run_tests(ws)
    return ok, "" if ok else (", ".join(failed[:5]) or out[-300:])


def solve_task(task: dict, ws: Path, llm=None, num_ctx: int = 65536, tests: str = "hidden",
               engine: str = "loop") -> dict:
    sys.path.insert(0, str(ROOT))
    from app.core import loop as L
    from app.core import tools as T
    if llm is None:
        from app import config
        from app.core import roles
        from app.llm import get_local_llm, thinking_setting
        cfg = config.load()
        model = roles.resolve("builder", cfg)[0]
        num_ctx = roles.context_for(model, cfg)
        llm = get_local_llm(model, num_ctx=num_ctx, reasoning=thinking_setting(cfg.get("thinking")),
                            base_url=cfg.get("ollama_local_base_url"))
    visible = tests == "visible"
    hidden = prepare_task(task, ws, keep_tests=visible)
    command = f"{Path(python_of(ws)).as_posix()} -m pytest -q"
    # hidden: it may write its own tests; visible: tests/ is read-only, the project's tests decide
    work = T.Workspace(ws, test_command=command) if visible else T.Workspace(ws, test_command=command, read_only=())
    prompt = visible_prompt(task) if visible else task["prompt"]
    record = ws / ".codemitra" / "run.jsonl"
    t0 = time.time()
    if engine == "flow":
        from app.core import solve_flow
        res = solve_flow.solve(prompt, work, llm, num_ctx=num_ctx, record_path=record)
    else:
        res = L.solve(prompt, work, llm, num_ctx=num_ctx, record_path=record, rollback=False)
    passed, detail = grade(ws, hidden)
    claimed = res.status == "passed"
    return {"id": task["id"], "project": task["project"], "split": task["split"], "status": res.status,
            "claimed": claimed, "passed": passed, "false_done": claimed and not passed, "steps": res.steps,
            "tokens": res.tokens_in + res.tokens_out, "seconds": round(time.time() - t0),
            "engine": "flow" if engine == "flow" else L.ENGINE, "tests": tests, "kind": task["site"]["kind"],
            "extras": engine != "flow" and _extras(),
            "summary": res.summary[:300], "detail": detail[:400]}


def _extras() -> bool:
    """D-097: whether the tool-loop extras were on (CODEMITRA_LOOP_EXTRAS, passed on to the child; the same test as
    engine_lc.extras_on, without importing the engine into the parent)."""
    return (os.environ.get("CODEMITRA_LOOP_EXTRAS") or "").strip().lower() in ("1", "true", "on", "yes")


def summarize(rows: list[dict]) -> dict:
    def rate(rs):
        return round(sum(r.get("passed", False) for r in rs) / len(rs), 3) if rs else 0.0
    claims = [r for r in rows if r.get("claimed")]
    return {"tasks": len(rows), "pass_rate": rate(rows),
            "learn": rate([r for r in rows if r.get("split") == "learn"]),
            "held_out": rate([r for r in rows if r.get("split") == "held_out"]),
            "claims": len(claims), "false_done": sum(1 for r in claims if r.get("false_done")),
            "false_done_rate": round(sum(1 for r in claims if r.get("false_done")) / len(claims), 3) if claims else 0.0,
            "errors": sum(1 for r in rows if "error" in r)}


def remote_ok(home: Path) -> str:
    """"" when the home's remote answers (or none is set); else why. E-185: a dead Kaggle address made the task
    fall back to this machine's Ollama without a word in the numbers (and can thrash a laptop short of RAM)."""
    os.environ["CODEMITRA_HOME"] = str(home)
    sys.path.insert(0, str(ROOT))
    from app import config, remote
    if not config.load().get("remote"):
        return ""
    r = remote.active()
    if not r:
        return "a remote is set but none is active"
    _, err = remote.probe(r["url"], timeout=20)
    return f"the remote does not answer: {err}" if err else ""


def resume_mismatch(out: Path, *, engine: str, tests: str, extras: bool) -> str:
    """Why rows of this run cannot go into `out`: its finished rows were run another way (engine, tests, extras);
    "" when they match or there are none."""
    rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines() if x.strip()]
    first = next((r for r in rows if "engine" in r), None)
    if first is None:
        return ""
    was = ("flow" if first["engine"] == "flow" else "loop", first.get("tests", tests), bool(first.get("extras")))
    now = ("flow" if engine == "flow" else "loop", tests, extras)
    if was == now:
        return ""
    return (f"{out.name} was run with engine={was[0]}, tests={was[1]}, extras={was[2]}; "
            f"this run has engine={now[0]}, tests={now[1]}, extras={now[2]}")


def cmd_run(a) -> int:
    home = Path(a.home).resolve()
    if home == (Path.home() / ".codemitra").resolve():
        print("✗ use a scratch home, never ~/.codemitra")
        return 2
    tasks = json.loads((Path(a.tasks) / "tasks.json").read_text(encoding="utf-8"))
    if a.only:
        tasks = [t for t in tasks if t["id"] in a.only.split(",")]
    RESULTS.mkdir(parents=True, exist_ok=True)
    extras = a.engine != "flow" and _extras()  # D-097: the extras live in the tool loop only
    out = Path(a.resume) if a.resume else RESULTS / time.strftime(f"%Y%m%d-%H%M%S-{a.engine}-{a.tests}"
                                                                   f"{'-extras' if extras else ''}.jsonl")
    if out.is_file():  # resuming: the same arm, or the numbers mix
        why = resume_mismatch(out, engine=a.engine, tests=a.tests, extras=extras)
        if why:
            print(f"✗ {why}. Resume it the same way, or start a new file.")
            return 2
    done = {json.loads(x)["id"] for x in out.read_text(encoding="utf-8").splitlines() if x.strip()} \
        if out.is_file() else set()
    work = Path(a.work or tempfile.mkdtemp(prefix="personal-run-"))
    print(f"{len(tasks)} tasks, engine {a.engine}, tests {a.tests} -> {out}")
    for task in tasks:
        if task["id"] in done:
            continue
        why = remote_ok(home)
        if why:  # E-185
            print(f"stopped before {task['id']}: {why}. Resume with --resume {out}")
            return 3
        env = {**os.environ, "CODEMITRA_HOME": str(home), "PYTHONIOENCODING": "utf-8"}
        tf = work / f"{task['id']}.task.json"
        work.mkdir(parents=True, exist_ok=True)
        tf.write_text(json.dumps(task), encoding="utf-8")
        try:
            p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "_one", str(tf), str(work / task["id"]),
                                a.tests, a.engine], capture_output=True, text=True, env=env, timeout=a.wall)
            res_f = work / task["id"] / ".personal.json"
            row = json.loads(res_f.read_text(encoding="utf-8")) if res_f.is_file() else \
                {"id": task["id"], "split": task["split"], "error": (p.stdout + p.stderr)[-300:]}
        except subprocess.TimeoutExpired:
            row = {"id": task["id"], "split": task["split"], "error": f"wall cap {a.wall}s"}
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        mark = "ERR " if "error" in row else ("pass" if row["passed"] else ("F   " if row["false_done"] else "FAIL"))
        print(f"{task['id']:22} {task['split']:9} {mark} {row.get('seconds', 0):>5}s {row.get('detail', '')[:60]}",
              flush=True)
    rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines() if x.strip()]
    print(json.dumps(summarize(rows)))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["_one"]:  # the child: one task, CodeMitra in this checkout
        task = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        ws = Path(argv[2])
        row = solve_task(task, ws, tests=argv[3] if len(argv) > 3 else "hidden",
                         engine=argv[4] if len(argv) > 4 else "loop")
        (ws / ".personal.json").write_text(json.dumps(row), encoding="utf-8")
        return 0
    ap = argparse.ArgumentParser(prog="bench.personal")
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make")
    mk.add_argument("--project", required=True)
    mk.add_argument("--seed", type=int, default=1)
    mk.add_argument("--n", type=int, default=10)
    mk.add_argument("--out", default="")
    mk.add_argument("--tries", type=int, default=120, help="candidate bugs to try (each runs the tests)")
    r = sub.add_parser("run")
    r.add_argument("--tasks", required=True)
    r.add_argument("--home", required=True)
    r.add_argument("--only", default="")
    r.add_argument("--resume", default="")
    r.add_argument("--work", default="")
    r.add_argument("--wall", type=int, default=1800)
    r.add_argument("--tests", choices=TESTS_MODES, default="hidden",
                   help="hidden: a bug report only (the default); visible: the failing tests stay, read-only")
    r.add_argument("--engine", choices=ENGINES, default="loop", help="loop: the tool loop; flow: the fixed flows")
    rp = sub.add_parser("report")
    rp.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "make":
        out = Path(a.out) if a.out else RESULTS / f"tasks-{Path(a.project).name}-seed{a.seed}"
        tasks = make(a.project, a.seed, a.n, out, max_tries=a.tries)
        for t in tasks:
            print(f"{t['id']:22} {t['split']:9} {t['site']['kind']:11} {t['site']['file']}:{t['site']['line']} "
                  f"{t['site']['function']}  ({len(t['failing'])} test(s) fail)")
        print(f"{len(tasks)} tasks -> {out / 'tasks.json'} ({a.tries} candidates tried at most; few tasks = "
              "tests that catch few bugs)")
        return 0
    if a.cmd == "report":
        rows = [json.loads(x) for x in Path(a.file).read_text(encoding="utf-8").splitlines() if x.strip()]
        print(json.dumps(summarize(rows), indent=2))
        return 0
    return cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())
