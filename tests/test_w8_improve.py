"""W8 (D-111): the improvement loop. Lessons reviewed, the top problems counted by code, one change per round with a
before/after record, and the README chart data. No model, no network; ~/.codemitra is the conftest's tmp home."""
import csv
import json
import time

from app.core import fix_memory as FM
from app.core import harness as H
from app.core import improve_rounds as R
from app.core import improve_summary as IS


# ── 1. lessons review ──────────────────────────────────────────────────────────────────────────────────────

def _answers(*said):
    it = iter(said)
    return lambda q, d: next(it)


def test_lessons_are_reviewed_one_by_one_and_only_approved_ones_reach_the_prompt():
    from app.commands import learn
    FM.propose_lesson("Read the test before changing the function it tests.", evidence="E1")
    FM.propose_lesson("Never invent a column name.", evidence="E2")
    FM.propose_lesson("Run the tests after every edit.", evidence="E3")
    done = learn._review_lessons(ask=_answers("approve", "skip", "reject"))
    assert done == {"approved": 1, "rejected": 1, "skipped": 1}
    assert [x["lesson"] for x in FM.approved_lessons()] == ["Read the test before changing the function it tests."]
    assert [x["lesson"] for x in FM.pending_lessons()] == ["Never invent a column name."]
    prompt = H.apply_prompt("You are CodeMitra.", H.Harness())
    assert "Lessons you approved:\n- Read the test before" in prompt and "column" not in prompt


def test_approved_lessons_are_capped_and_cut_where_the_prompt_is_built():
    for i in range(4):
        FM.propose_lesson(f"lesson {i} " + "word " * 60, evidence="e")
    for _ in range(4):
        FM.review_lesson(0, "approved")
    got = H.approved_lessons()
    assert len(got) == H.MAX_LESSONS and got[-1].startswith("lesson 3")
    assert all(len(x) <= H.MAX_LESSON_CHARS and x.endswith("…") for x in got)


def test_the_reminder_shows_at_five_waiting():
    for i in range(FM.REMIND_AT):
        assert not FM.reminder()
        FM.propose_lesson(f"l{i}", evidence="e")
    assert "5 lessons wait" in FM.reminder()


# ── 2. summary of top problems ─────────────────────────────────────────────────────────────────────────────

def _log(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for i, r in enumerate(rows):
            f.write(json.dumps({"t": r.pop("t", time.time() + i * 0.001), **r}) + "\n")


def test_summary_counts_runs_and_ranks_problems_with_example_runs(tmp_path):
    p = tmp_path / "proj" / ".codemitra" / "runs" / "a.jsonl"
    _log(p, [
        {"kind": "run_start", "run_id": "r1", "workflow": "fix"},
        {"kind": "tests", "run_id": "r1", "workflow": "fix", "passed": False},
        {"kind": "tried", "run_id": "r1", "workflow": "fix"},
        {"kind": "tried", "run_id": "r1", "workflow": "fix"},
        {"kind": "no_progress_stop", "run_id": "r1", "workflow": "fix"},
        {"kind": "run_end", "run_id": "r1", "workflow": "fix", "outcome": "failed"},
        {"kind": "run_start", "run_id": "r2", "workflow": "fix"},
        {"kind": "tried", "run_id": "r2", "workflow": "fix"},
        {"kind": "fix_refused", "run_id": "r2", "workflow": "fix"},
        {"kind": "answer", "run_id": "r2", "workflow": "fix", "choice": "no"},
        {"kind": "answer", "run_id": "r2", "workflow": "fix", "choice": "no", "unattended": True},
        {"kind": "run_end", "run_id": "r2", "workflow": "fix", "outcome": "done"},
        {"kind": "run_start", "run_id": "r3", "workflow": "run"},
        {"kind": "looks_right", "run_id": "r3", "answer": "no"},
    ])
    s = IS.summarize(IS.project_files(tmp_path / "proj") + [p])  # the same file twice is read once
    assert s.runs == {"fix": {"failed": 1, "done": 1}, "run": {"open": 1}}
    top = s.problems[0]
    assert top.key == "tried" and top.count == 3 and top.runs == ["r1", "r2"]
    keys = {x.key: x.count for x in s.problems}
    assert keys["answer_no"] == 1 and keys["looks_wrong"] == 1 and keys["run_failed:fix"] == 1
    assert keys["tests_failed"] == 1 and keys["fix_refused"] == 1 and keys["no_progress_stop"] == 1
    text = "\n".join(s.lines())
    assert "1. fix tries that did not work: 3  (e.g. r1, r2)" in text


def test_summary_reads_the_central_copy_and_is_due_after_20_runs_or_7_days(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # no project logs of this checkout
    from app.core import store
    central = store.runs_root() / "proj" / "b.jsonl"
    assert str(central).startswith(str(H.home()))  # the conftest home, never the real one
    t0 = time.time() - 3600  # a fixed clock in the past: real time made it flaky on fast CI machines
    _log(central, [{"kind": "run_start", "run_id": f"r{i}", "workflow": "chat", "t": t0 + i} for i in range(5)])
    assert "first summary" in IS.due(now=t0 + 10)
    assert IS.summarize().runs == {"chat": {"open": 5}}
    IS.mark_shown(now=t0 + 10)
    assert IS.due(now=t0 + 11) == ""                                  # nothing new since
    _log(central, [{"kind": "run_start", "run_id": f"n{i}", "workflow": "chat", "t": t0 + 20 + i}
                   for i in range(IS.DUE_RUNS)])
    assert IS.due(now=t0 + 60).startswith("20 new runs")
    IS.mark_shown(now=t0 + 60)
    _log(central, [{"kind": "run_start", "run_id": "late", "workflow": "chat", "t": t0 + 70}])
    assert IS.due(now=t0 + 80) == ""                                  # 1 new run, the same day
    assert "8 days since the last summary" in IS.due(now=t0 + 60 + 8 * 86400)
    assert json.loads(IS.state_path().read_text())["last_summary_t"] > 0


def test_improve_summary_command_shows_the_list_and_marks_it(tmp_path, capsys):
    from app.commands import learn
    p = tmp_path / "x.jsonl"
    _log(p, [{"kind": "run_start", "run_id": "r1", "workflow": "fix"}, {"kind": "tried", "run_id": "r1"}])
    probs = learn._show_summary([p])
    assert probs and probs[0].key == "tried" and IS.load_state().get("last_summary_t")
    assert learn._pick_problem([p], ask=_answers("1")) == "fix tries that did not work"
    assert learn._pick_problem([p], ask=_answers("")) == ""


# ── 3. one change per round, before/after record ───────────────────────────────────────────────────────────

def test_noise_band_is_the_larger_spread_or_003_with_fewer_repeats():
    assert R.noise_band([0.5, 0.52, 0.49], [0.6, 0.6, 0.61]) == 0.03
    assert R.noise_band([0.5, 0.6, 0.55], [0.7, 0.7, 0.7]) == 0.1
    assert R.noise_band([0.5], [0.7]) == R.DEFAULT_NOISE
    assert not R.beats_noise(0.49, 0.51, 0.03) and R.beats_noise(0.49, 0.53, 0.03)
    # repeats only rerun the cases that changed: the others keep their first result
    assert R.run_rates([{"a": True, "b": False}, {"b": True}]) == [0.5, 1.0]


def test_every_round_kept_or_dropped_is_recorded_and_listed():
    from tests.test_improve_chat import BASE, FAILED, Proposer, Scores, _row, _rule, _run
    better = {**BASE, "behaviour": [9, 10]}
    kept = _run(Proposer(_rule("When the user makes small talk, reply without mentioning their work.")),
                Scores(BASE, better), _row(BASE, FAILED), problem="fix tries that did not work")
    dropped = _run(Proposer(_rule("When the user writes, answer short.")),
                   Scores(BASE, {"behaviour": [10, 10], "writing": [1, 3], "explain": [3, 4], "ideas": [1, 2]}),
                   _row(BASE, FAILED))
    assert kept["result"] == "kept" and dropped["result"] == "dropped"
    rows = R.rounds()
    assert [r["round"] for r in rows] == [1, 2] and [r["kept"] for r in rows] == [True, False]
    a = rows[0]
    assert a["problem"] == "fix tries that did not work" and a["by"] == "model" and a["repeats"] == 3
    assert a["after"] > a["before"] and a["noise"] == R.DEFAULT_NOISE and "small talk" in a["change"]
    assert rows[1]["reason"].startswith("a case that passed now fails")
    text = "\n".join(R.lines())
    assert "kept" in text and "dropped" in text and "problem: fix tries" in text


def test_a_gain_inside_the_noise_band_is_dropped():
    from tests.test_improve_chat import BASE, FAILED, Proposer, Scores, _row, _rule, _run
    better = {**BASE, "behaviour": [8, 10]}  # B3_how_are_you fixed in all 3 runs: the case gate says keep
    # ... but it also passes in one base repeat: the base spread (1/19) is above the mean gain (2/3 of 1/19)
    noisy = Scores(BASE, better, repeats={"base": [{"B3_how_are_you": True}, {"B3_how_are_you": False}],
                                          "candidate": [{}, {}]})
    entry = _run(Proposer(_rule("When the user makes small talk, reply without mentioning their work.")), noisy,
                 _row(BASE, FAILED))
    row = R.rounds()[-1]
    assert entry["result"] == "dropped" and not row["kept"]
    assert "not above the noise band" in row["reason"] and H.load().rules == []


def test_a_coach_rule_is_recorded_as_by_claude():
    assert R.by_of("coach") == "claude" and R.by_of("user") == "user" and R.by_of("mitra") == "model"


# ── 4. README progress chart data ──────────────────────────────────────────────────────────────────────────

def test_improvement_csv_has_one_line_per_round(tmp_path):
    R.record(problem="p", change="rule: a", by="model", before=0.49, after=0.55, repeats=3, noise=0.02, kept=True,
             reason="ok")
    R.record(problem="p", change="rule: b", by="claude", before=0.55, after=0.56, repeats=3, noise=0.03,
             kept=False, reason="noise")
    out = R.write_csv(tmp_path / "results" / "improvement.csv")
    rows = list(csv.reader(out.open(encoding="utf-8")))
    assert rows[0] == ["round", "date", "change", "before", "after", "kept"]
    assert [r[0] for r in rows[1:]] == ["1", "2"] and rows[1][2:] == ["rule: a", "0.49", "0.55", "yes"]
    assert rows[2][-1] == "no"


def test_rounds_command_lists_and_writes_the_chart_data(tmp_path, capsys):
    from app.commands import learn
    learn._show_rounds(tmp_path / "c.csv")
    assert not (tmp_path / "c.csv").exists()  # no rounds: nothing written
    R.record(problem="", change="rule: a", by="user", before=0.4, after=0.5, repeats=1, noise=0.03, kept=True,
             reason="ok")
    learn._show_rounds(tmp_path / "c.csv")
    assert (tmp_path / "c.csv").read_text(encoding="utf-8").count("\n") == 2
