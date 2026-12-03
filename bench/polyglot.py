"""Aider Polyglot, Python part (I-39, D-085): stock Aider and CodeMitra on the same 9B, same exercises, same protocol.

The protocol copies Aider's own harness (references/aider-v0.86.2/benchmark/benchmark.py, run_test_real):
- the model gets .docs/introduction.md + instructions.md + instructions.append.md + prompts.instructions_addendum,
  and only the exercise's solution files (never the tests, .meta or the example);
- up to 2 tries; after a failing try it gets the test output + prompts.test_failures;
- grading copies the test files in and runs pytest (3 min limit), timing text removed (cleanup_test_output).
Differences from the official harness, stated in the results: no Docker; Aider is driven through its Python API from
its own install (uv tool, aider 0.86.2); the test files are kept off the disk between tries (Aider never reads them,
CodeMitra could); a wall cap per exercise (the 2026-04 9B post used 3,600 s).

  python -m bench.polyglot list
  python -m bench.polyglot run --arm aider|codemitra --home DIR [--only a,b] [--resume FILE] [--num-ctx 32768]
  python -m bench.polyglot report FILE
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFS = ROOT.parents[1] / "references"
EXERCISES = REFS / "polyglot-benchmark" / "python" / "exercises" / "practice"
RESULTS = ROOT / "results" / "polyglot"
AIDER_PY = Path.home() / "AppData" / "Roaming" / "uv" / "tools" / "aider-chat" / "Scripts" / "python.exe"
TEST_PY = ROOT.parents[1] / ".venv" / "Scripts" / "python.exe"  # has pytest; the exercises need only the stdlib
MODEL = "qwen3.5:latest"
TRIES = 2
TEST_TIMEOUT_S = 180
WALL_S = 3600
REQUEST_TIMEOUT_S = 1800
MAX_OUTPUT_TOKENS = 8192  # thinking + answer, per model call (Ollama num_predict)

# copied word for word from references/aider-v0.86.2/benchmark/prompts.py
INSTRUCTIONS_ADDENDUM = """
####

Use the above instructions to modify the supplied files: {file_list}
Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.
Only use standard libraries, don't suggest installing any packages.
"""  # noqa: E501

TEST_FAILURES = """
####

See the testing errors above.
The tests are correct, don't try and change them.
Fix the code in {file_list} to resolve the errors.
"""


def exercises() -> list[str]:
    return sorted(p.name for p in EXERCISES.iterdir() if (p / ".meta" / "config.json").is_file())


def files_of(name: str) -> dict:
    cfg = json.loads((EXERCISES / name / ".meta" / "config.json").read_text(encoding="utf-8"))["files"]
    return {"solution": cfg.get("solution", []), "test": cfg.get("test", []), "example": cfg.get("example", [])}


def instructions(name: str) -> str:
    src = EXERCISES / name / ".docs"
    text = ""
    for part in ("introduction.md", "instructions.md", "instructions.append.md"):
        if (src / part).is_file():
            text += (src / part).read_text(encoding="utf-8")
    return text + INSTRUCTIONS_ADDENDUM.format(file_list=" ".join(Path(f).name for f in files_of(name)["solution"]))


def prepare(name: str, ws: Path) -> list[Path]:
    """A fresh copy with the solution stub and the docs only. Returns the solution files."""
    if ws.exists():
        shutil.rmtree(ws)
    f = files_of(name)
    hidden = set(f["test"]) | set(f["example"])
    shutil.copytree(EXERCISES / name, ws, ignore=shutil.ignore_patterns(".meta"))
    for t in hidden:
        (ws / t).unlink(missing_ok=True)
    return [ws / s for s in f["solution"]]


def cleanup_test_output(output: str, ws: Path) -> str:
    res = re.sub(r"\bin \d+\.\d+s\b", "", output)  # as benchmark.py: timing would randomise the prompt
    return res.replace(str(ws), ws.name)


def grade(name: str, ws: Path) -> tuple[bool, str]:
    """Copy the tests in, run pytest, take them out again. (passed, cleaned output)."""
    tests = files_of(name)["test"]
    for t in tests:
        shutil.copy(EXERCISES / name / t, ws / t)
    try:
        p = subprocess.run([str(TEST_PY), "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests], cwd=ws,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TEST_TIMEOUT_S)
        ok, out = p.returncode == 0, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        ok, out = False, "Tests timed out!"
    finally:
        for t in tests:
            (ws / t).unlink(missing_ok=True)
    return ok, cleanup_test_output(out, ws)


# ── arm: stock Aider (runs inside Aider's own Python: `aider_one`) ─────────────────────────────────────────────

def aider_one(name: str, ws: Path, base_url: str, num_ctx: int) -> dict:
    os.environ["OLLAMA_API_BASE"] = base_url
    from aider import models
    from aider.coders import Coder
    from aider.io import InputOutput

    models.request_timeout = REQUEST_TIMEOUT_S
    fnames = prepare(name, ws)
    io = InputOutput(pretty=False, yes=True, chat_history_file=ws / ".aider.chat.history.md")
    model = models.Model(f"ollama_chat/{MODEL}", weak_model=None)
    # E-168: qwen3.5 thinks at length; book-store had no answer after 12 min. A cap per answer, as the published 9B
    # run added; the CodeMitra arm gets the same cap
    model.extra_params = {**(model.extra_params or {}), "num_ctx": num_ctx, "num_predict": MAX_OUTPUT_TOKENS}
    # stream=True, unlike benchmark.py (E-168): a non-streamed answer is silent for minutes and the Cloudflare tunnel
    # to Kaggle closes it after ~100 s (524); streaming is Aider's normal mode for its users
    coder = Coder.create(model, "whole", io, fnames=[str(f) for f in fnames], use_git=False, stream=True,
                         cache_prompts=True, suggest_shell_commands=False)
    coder.get_file_mentions = lambda x: set()  # as benchmark.py: no other files
    message = instructions(name)
    outcomes, dur, last = [], 0.0, ""
    file_list = " ".join(f.name for f in fnames)
    for _ in range(TRIES):
        t0 = time.time()
        coder.run(with_message=message, preproc=False)
        dur += time.time() - t0
        ok, last = grade(name, ws)
        outcomes.append(ok)
        if ok:
            break
        message = last + TEST_FAILURES.format(file_list=file_list)
    return {"tests_outcomes": outcomes, "duration": round(dur, 1), "tokens_in": coder.total_tokens_sent,
            "tokens_out": coder.total_tokens_received, "malformed": coder.num_malformed_responses,
            "exhausted": coder.num_exhausted_context_windows, "error_outputs": io.num_error_outputs,
            "detail": last[-600:] if not outcomes[-1] else ""}


# ── arm: CodeMitra (runs in this checkout's Python: `codemitra_one`) ────────────────────────────────────────────

OWN_TESTS = """

####

The tests that will grade this exercise are hidden. Write your own tests for the instructions above in tests/ (one
test file), make them pass, then call finish. Do not change the names of the existing functions or classes.
"""


def codemitra_one(name: str, ws: Path, base_url: str, num_ctx: int, llm=None) -> dict:
    """CodeMitra on one exercise, with what Aider gets: the same instructions word for word, the same files, the
    same model and context, the same answer cap, 2 tries with the real test output before try 2. CodeMitra decides
    "done" with tests it writes itself (its way of working), so each try also says whether it claimed done: a claim
    the hidden tests then fail is a false "done"."""
    sys.path.insert(0, str(ROOT))
    from app.core import loop as L
    from app.core import tools as T
    if llm is None:
        from app.llm import get_local_llm
        # the same cap per answer as the Aider arm (E-168); thinking on, as Ollama runs qwen3.5 for Aider too
        llm = get_local_llm(MODEL, num_ctx=num_ctx, num_predict=MAX_OUTPUT_TOKENS, reasoning="auto",
                            base_url=base_url)
    fnames = prepare(name, ws)
    file_list = " ".join(f.name for f in fnames)
    work = T.Workspace(ws, test_command="python -m pytest -q tests", read_only=())
    message = instructions(name) + OWN_TESTS
    outcomes, claimed, statuses, dur, last = [], [], [], 0.0, ""
    tokens_in = tokens_out = steps = 0
    for n in range(TRIES):
        t0 = time.time()
        res = L.solve(message, work, llm, num_ctx=num_ctx, record_path=ws / ".codemitra" / f"try{n + 1}.jsonl",
                      rollback=False)
        dur += time.time() - t0
        tokens_in, tokens_out, steps = tokens_in + res.tokens_in, tokens_out + res.tokens_out, steps + res.steps
        statuses.append(res.status)
        claimed.append(res.status == "passed")
        ok, last = grade(name, ws)
        outcomes.append(ok)
        if ok:
            break
        message = last + TEST_FAILURES.format(file_list=file_list)
    return {"tests_outcomes": outcomes, "claimed": claimed, "statuses": statuses, "duration": round(dur, 1),
            "tokens_in": tokens_in, "tokens_out": tokens_out, "steps": steps, "engine": L.ENGINE,
            "false_done": [c and not o for c, o in zip(claimed, outcomes)],
            "detail": last[-600:] if not outcomes[-1] else ""}


# ── the run ─────────────────────────────────────────────────────────────────────────────────────────────────

def base_url(home: Path) -> str:
    """The remote Ollama URL (token in the path; never printed)."""
    remote = json.loads((home / "remote.json").read_text(encoding="utf-8"))
    return remote["url"].rstrip("/")


def remote_ok(url: str) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(url + "/api/tags", timeout=30) as r:
            return r.status == 200
    except Exception:
        return False


def child(arm: str, name: str, ws: Path, url: str, num_ctx: int, home: Path | None) -> tuple[list[str], dict]:
    """The command and environment that run one exercise in a child process."""
    if arm == "aider":
        cmd = [str(AIDER_PY), str(Path(__file__).resolve()), "_aider_one", name, str(ws), str(num_ctx)]
        env = {**os.environ, "POLYGLOT_URL": url, "PYTHONIOENCODING": "utf-8",
               "LITELLM_LOCAL_MODEL_COST_MAP": "True"}  # no download of litellm's price list at start
    else:  # CodeMitra in this checkout's Python, its records in the scratch home (never ~/.codemitra)
        cmd = [str(TEST_PY), str(Path(__file__).resolve()), "_codemitra_one", name, str(ws), str(num_ctx)]
        env = {**os.environ, "POLYGLOT_URL": url, "PYTHONIOENCODING": "utf-8",
               **({"CODEMITRA_HOME": str(home)} if home else {})}
    return cmd, env


def run_one(arm: str, name: str, work: Path, url: str, num_ctx: int, home: Path | None = None) -> dict:
    ws = work / f"{arm}-{name}"
    t0 = time.time()
    row = {"arm": arm, "exercise": name, "model": MODEL, "num_ctx": num_ctx}
    cmd, env = child(arm, name, ws, url, num_ctx, home)
    sys.path.insert(0, str(ROOT))
    from app.core.proc import kill_tree, popen_kw  # here, not at the top: Aider's Python loads this file too
    log = work / f"{arm}-{name}.log"
    if log.is_file():
        log.unlink()
    out = ws / ".polyglot.json"
    out.unlink(missing_ok=True)
    try:
        with open(log, "w", encoding="utf-8") as fh, \
                subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, env=env, **popen_kw()) as p:
            try:
                code = p.wait(timeout=WALL_S)
            except subprocess.TimeoutExpired:
                kill_tree(p)  # E-199: the child's own children (pytest, servers) end with it
                raise
        if out.is_file():
            res = json.loads(out.read_text(encoding="utf-8"))
        else:  # E-199: the child never got to an answer, so this says nothing about the model
            res = {"error": f"exit {code}", "infra": True}
    except subprocess.TimeoutExpired:
        res = {"error": f"wall cap {WALL_S}s"}
    row.update(res)
    row["seconds"] = round(time.time() - t0)
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    row["cloudflare_524"] = text.count("Error code 524")  # E-168: an infra failure, not the model's; must be 0
    row["passed"] = bool(row.get("tests_outcomes")) and row["tests_outcomes"][-1]
    row["pass_1"] = bool(row.get("tests_outcomes")) and row["tests_outcomes"][0]
    return row


def summarize(rows: list[dict]) -> dict:
    done = [r for r in rows if "tests_outcomes" in r or "error" in r]
    n = len(done)
    claims = [r for r in done if r.get("claimed")]
    false = sum(1 for r in claims for f in r.get("false_done") or [] if f)
    return {"exercises": n, "pass_2": sum(r.get("passed", False) for r in done),
            "claims": sum(sum(1 for c in r["claimed"] if c) for r in claims), "false_done": false,
            "pass_1": sum(r.get("pass_1", False) for r in done), "errors": sum("error" in r for r in done),
            "rate_2": round(sum(r.get("passed", False) for r in done) / n, 3) if n else 0.0,
            "rate_1": round(sum(r.get("pass_1", False) for r in done) / n, 3) if n else 0.0,
            "hours": round(sum(r.get("seconds", 0) for r in done) / 3600, 2),
            "tokens": sum(r.get("tokens_in", 0) + r.get("tokens_out", 0) for r in done)}


def read_rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def is_infra(row: dict) -> bool:
    """A row whose child ended with no result (E-199): `infra` set, or an `exit N` error from before that flag."""
    return bool(row.get("infra")) or str(row.get("error", "")).startswith("exit ")


def drop_infra_rows(path: Path) -> list[dict]:
    """Move rows that say nothing about the model to <name>-dropped.jsonl so --resume runs those exercises again."""
    rows = read_rows(path)
    bad = [r for r in rows if is_infra(r)]
    if bad:
        with open(path.with_name(path.stem + "-dropped.jsonl"), "a", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in bad)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows if not is_infra(r)), encoding="utf-8")
        print(f"{len(bad)} rows with no result moved to {path.stem}-dropped.jsonl; they run again")
    return bad


def cmd_run(a) -> int:
    home = Path(a.home).resolve()
    if home == (Path.home() / ".codemitra").resolve():
        print("✗ use a scratch home, never ~/.codemitra")
        return 2
    url = base_url(home)
    if not remote_ok(url):
        print("✗ the remote Ollama does not answer: start it (`codemitra kaggle start` with this home)")
        return 3
    names = [n for n in exercises() if not a.only or n in a.only.split(",")]
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = Path(a.resume) if a.resume else RESULTS / time.strftime(f"%Y%m%d-%H%M%S-{a.arm}.jsonl")
    if out.is_file():
        drop_infra_rows(out)
    done = {r["exercise"] for r in read_rows(out)} if out.is_file() else set()
    work = Path(a.work).resolve() if a.work else ROOT.parent / f".polyglot-work-{a.arm}"
    work.mkdir(parents=True, exist_ok=True)
    print(f"{len(names)} exercises, arm {a.arm}, num_ctx {a.num_ctx} -> {out}")
    for name in names:
        if name in done:
            continue
        if not remote_ok(url):
            print(f"✗ the remote stopped answering; resume with --resume {out}")
            return 3
        row = run_one(a.arm, name, work, url, a.num_ctx, home)
        if row.get("infra"):  # E-199: stop here instead of writing 0s for every exercise left
            print(f"✗ {name}: the child process ended without a result ({row['error']}, log "
                  f"{work / f'{a.arm}-{name}.log'}); not recorded. Fix the machine, then --resume {out}")
            return 4
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        mark = "pass" if row.get("passed") else ("ERR " if "error" in row else "FAIL")
        print(f"{name:24} {mark} tries {row.get('tests_outcomes')} {row['seconds']:>5}s {row.get('error', '')}",
              flush=True)
    print(json.dumps(summarize(read_rows(out))))
    return 0


def selftest(work: Path) -> int:
    """Every stub fails the grading and every reference solution (.meta/example.py) passes it; tests stay hidden."""
    bad = []
    for name in exercises():
        ws = work / name
        sols = prepare(name, ws)
        f = files_of(name)
        if any((ws / t).exists() for t in f["test"] + f["example"]):
            bad.append((name, "a hidden file is on disk"))
        if grade(name, ws)[0]:
            bad.append((name, "the stub passes"))
        shutil.copy(EXERCISES / name / f["example"][0], sols[0])
        ok, out = grade(name, ws)
        if not ok:
            bad.append((name, "the reference fails: " + out[-200:]))
    for b in bad:
        print("✗", *b)
    print(f"{len(exercises()) - len({b[0] for b in bad})}/{len(exercises())} ok")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["_codemitra_one"]:  # the child, in this checkout's Python
        name, ws, num_ctx = argv[1], Path(argv[2]), int(argv[3])
        res = codemitra_one(name, ws, os.environ["POLYGLOT_URL"], num_ctx)
        (ws / ".polyglot.json").write_text(json.dumps(res), encoding="utf-8")
        return 0
    if argv[:1] == ["_aider_one"]:  # the child, in Aider's own Python
        name, ws, num_ctx = argv[1], Path(argv[2]), int(argv[3])
        res = aider_one(name, ws, os.environ["POLYGLOT_URL"], num_ctx)
        (ws / ".polyglot.json").write_text(json.dumps(res), encoding="utf-8")
        return 0
    ap = argparse.ArgumentParser(prog="bench.polyglot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("run")
    r.add_argument("--arm", choices=["aider", "codemitra"], required=True)
    r.add_argument("--home", required=True)
    r.add_argument("--only", default="")
    r.add_argument("--resume", default="")
    r.add_argument("--work", default="")
    r.add_argument("--num-ctx", type=int, default=32768)
    st = sub.add_parser("selftest")
    st.add_argument("--work", default="")
    rp = sub.add_parser("report")
    rp.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for n in exercises():
            print(n, files_of(n)["solution"])
        return 0
    if a.cmd == "selftest":
        return selftest(Path(a.work) if a.work else ROOT.parent / ".polyglot-selftest")
    if a.cmd == "report":
        print(json.dumps(summarize(read_rows(Path(a.file))), indent=2))
        return 0
    return cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())
