"""v1.0 review fixes in the shared parts (E-311 .. E-316): what the run-log pruning keeps, secrets in the notes and the
logs, the copy switch, damaged files, the noise band."""
import json
import os
import subprocess
import time

import pytest

from app.core import fix_memory as FM
from app.core import handoff_note as HN
from app.core import improve_rounds as R
from app.core import runlog, store
from app.core import signal_review as SR
from app.core.scrub import scrub

OLD = time.time() - 40 * 86400
DONE = {"kind": "run_end", "outcome": "done"}


def _put(path, *rows, raw=None, t=OLD):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw if raw is not None else "".join(json.dumps(r) + "\n" for r in rows).encode())
    os.utime(path, (t, t))
    return path


# ── E-311: a failed or learn-marked run is kept whole ───────────────────────────────────────────────────────────────

def test_a_failed_run_keeps_its_trace_and_its_app_log(tmp_path):
    runs = tmp_path / ".codemitra" / "runs"
    log = _put(runs / "app-1.log", raw=b"Traceback (most recent call last)\n")
    kept = [_put(runs / "chat-1.jsonl", {"kind": "run_end", "outcome": "failed", "log": str(log)}), log,
            _put(runs / "traces" / "chat-1.jsonl", {"kind": "call"})]
    gone = [_put(runs / "chat-2.jsonl", DONE), _put(runs / "traces" / "chat-2.jsonl", {"kind": "call"}),
            _put(runs / "app-2.log", raw=b"fine\n")]
    assert sorted(runlog.prune(runs)) == sorted(gone) and all(p.exists() for p in kept)


def test_a_failed_solve_run_is_kept_whole_and_a_passed_one_goes(tmp_path):
    runs = tmp_path / "runs"
    bad = [_put(runs / "s1" / "solve.jsonl", {"kind": "end", "status": "stuck"}),
           _put(runs / "s1" / "traces" / "solve.jsonl", {"kind": "call"}), _put(runs / "s1" / "result.json", raw=b"{}")]
    good = [_put(runs / "s2" / "solve.jsonl", {"kind": "end", "status": "passed"}),
            _put(runs / "s2" / "result.json", raw=b"{}")]
    assert sorted(runlog.prune(runs)) == sorted(good) and all(p.exists() for p in bad)


def test_step_runner_records_are_never_pruned(tmp_path):
    runs = tmp_path / "runs"
    state = [_put(runs / d / "T1.jsonl", {"kind": "end", "status": "passed", "feature": "F-001"})
             for d in ("plan-1", "plan", "20261101-101010")]  # the last: `solve --plan`
    assert runlog.prune(runs) == [] and runlog.prune(runs, max_mb=0) == [] and all(p.exists() for p in state)


def test_a_run_with_a_signal_you_marked_learn_is_kept(tmp_path):
    runs = tmp_path / "runs"
    learn = _put(runs / "chat-1.jsonl", {"kind": "signal", "signal": "undo", "t": OLD})
    skip = _put(runs / "chat-2.jsonl", {"kind": "signal", "signal": "undo", "t": OLD + 5})
    SR.mark([SR.key_of(OLD, "undo")], "learn")
    SR.mark([SR.key_of(OLD + 5, "undo")], "skip")
    assert runlog.prune(runs) == [skip] and learn.exists()


# ── E-312: a file that is not text never stops the pruning ──────────────────────────────────────────────────────────

def test_binary_and_damaged_files_do_not_stop_pruning(tmp_path):
    runs = tmp_path / "runs"
    gone = [_put(runs / "page-1.png", raw=b"\x89PNG\r\n\x1a\n\xff"), _put(runs / "bad.jsonl", raw=b'null\n["kind"]\n\xff"kind"\n'),
            _put(runs / "ok.jsonl", DONE)]
    assert sorted(runlog.prune(runs)) == sorted(gone)


# ── E-313: secrets ──────────────────────────────────────────────────────────────────────────────────────────────────

PW = "hunter" + "2pw"
KEY = "sk-" + "abcdefghijklmnopqrstuvwx1234"


@pytest.mark.parametrize("text", [
    f"curl -u bob:{PW} https://x", f"mysql --password {PW}", f"set DB_PASS={PW}", f"app.py --token={PW} --rows 5",
    f"postgres://user:{PW}@host/db", f"curl -H 'X-Api-Key: {PW}'", f"mysql -u root -p{PW} db", f"SMTP_PASSWD={PW}",
    f"tool --api-key '{PW}'"])
def test_secrets_in_typed_commands_are_masked(text):
    assert PW not in scrub(text) and "***" in scrub(text)


@pytest.mark.parametrize("text", [
    "KeyError: 'quantity'", "parser.add_argument('--token', help='your token')", "use --token to set it",
    "prog [--password PASSWORD] [--max-tokens 4096]", 'url = f"postgres://{user}:{pw}@{host}/db"',
    "http://localhost:8000/@me", "ssh://git@github.com:22/x.git", "5 passed, bypass=on", "MAX_PASS = 3",
    "cd $OLDPWD && PWD=/home/x", "curl -u $USER:$PASS https://x", "--tokenizer gpt2", 'FIRST_PASS = "green"',
    "X-Api-Key: required", "mysql -p", "echo $DB_PASS", "DB_PASS=$1"])
def test_code_and_tracebacks_are_left_alone(text):
    assert scrub(text) == text


def test_the_note_and_the_fix_memory_hold_no_secret(tmp_path):
    note = HN.save(tmp_path, HN.Note("run", "failed", f"crashed with {KEY}", facts={
        "traceback": f"KeyError: 'quantity'\nAPI_KEY={KEY}"}))
    assert KEY in note.facts["traceback"], "the note in hand (Fix's report) is not changed"
    saved = (tmp_path / ".codemitra" / "handoffs.jsonl").read_text(encoding="utf-8")
    assert KEY not in saved and "KeyError: 'quantity'" in saved
    sig = FM.signature(f"ValueError: bad key {KEY}")
    FM.remember(tmp_path, sig, cause=f"the key {KEY}", fix=f"removed {KEY}")
    assert KEY not in (tmp_path / ".codemitra" / "fixes.jsonl").read_text(encoding="utf-8")
    assert FM.match(tmp_path, sig), "it is still found by its signature"
    FM.propose_lesson(f"never print {KEY}", evidence=KEY)
    assert KEY not in FM._lessons().read_text(encoding="utf-8")


def test_the_private_files_are_ignored_by_git_and_the_shared_ones_are_not(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True, timeout=30)
    HN.save(tmp_path, HN.Note("run", "done", "t"))
    vault = tmp_path / ".codemitra"
    for rel in ("runs/a.jsonl", "output/a.txt", "reports/a.md", "fixes.jsonl", "project.json", "edit_trial.jsonl",
                "rules/style.md", "skills/x/SKILL.md", "memory.md"):
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_text("x", encoding="utf-8")
    out = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=tmp_path, capture_output=True, text=True,
                         timeout=30).stdout
    assert sorted(x[3:] for x in out.splitlines()) == [".codemitra/memory.md", ".codemitra/rules/style.md",
                                                       ".codemitra/skills/x/SKILL.md"]


def test_your_own_gitignore_is_never_overwritten(tmp_path):
    (tmp_path / ".codemitra").mkdir()
    (tmp_path / ".codemitra" / ".gitignore").write_text("mine\n", encoding="utf-8")
    HN.save(tmp_path, HN.Note("run", "done", "t"))
    assert (tmp_path / ".codemitra" / ".gitignore").read_text(encoding="utf-8") == "mine\n"


# ── E-314: the copy switch ──────────────────────────────────────────────────────────────────────────────────────────

def test_copy_off_also_stops_the_import(tmp_path, monkeypatch):
    rec = _put(tmp_path / "p" / ".codemitra" / "runs" / "chat-1.jsonl", DONE)
    target = tmp_path / "store" / "chat-1.jsonl"
    monkeypatch.setattr(store, "mirror_path", lambda p: target)
    monkeypatch.setenv("CODEMITRA_COPY_LOGS", "0")
    assert store.merge(rec) == 0 and not target.exists()
    monkeypatch.setenv("CODEMITRA_COPY_LOGS", "1")
    assert store.merge(rec) == 1 and target.exists()


# ── E-315: the noise band ───────────────────────────────────────────────────────────────────────────────────────────

def test_equal_repeats_do_not_make_the_band_zero():
    band = R.noise_band([0.5] * 3, [0.51] * 3)
    assert band == R.DEFAULT_NOISE and not R.beats_noise(0.5, 0.51, band)


# ── E-316: a damaged notes or fixes file ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", [b"null", b"[1]", b'"x"', b'{"title": "\xff"}', b'{"workflow": "run", "status": "done", '
                                 b'"title": "t", "t": "x", "changed": null, "facts": 5}', b'{"key": "k", "t": "x"}'])
def test_a_damaged_line_is_skipped_and_the_good_ones_stay(tmp_path, bad):
    HN.save(tmp_path, HN.Note("run", "done", "the good note", t=time.time()))
    sig = FM.signature("KeyError: 'a'")
    FM.remember(tmp_path, sig, cause="c", fix="f")
    for name in ("handoffs.jsonl", "fixes.jsonl"):
        p = tmp_path / ".codemitra" / name
        good = p.read_bytes()
        p.write_bytes(bad.replace(b'"k"', b'"' + sig.key().encode() + b'"') + b"\n" + good)
    assert "the good note" in HN.in_mind(tmp_path)
    for n in HN.load(tmp_path):
        HN.full(n)
    got = FM.match(tmp_path, sig)
    assert "f" in [r.get("fix") for r in got] and FM.hint(got)
    FM.mark_shown(tmp_path, got, used=False)
