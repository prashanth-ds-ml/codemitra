"""Signal review for `codemitra improve --chat` (D-098): CodeMitra learns only from signals you reviewed.

Why (E-209, live 2026-12-05): the background round started at exit took the newest 12 signals of all time, reviewed
by nobody. The 4 new ones all came from one session broken by a CodeMitra bug (E-208: other projects' tests), and
the round proposed "when the user says 'why dont', act without asking": a rule learned from a bug. A rule-only
learner cannot fix a code bug; the score gate checks the rule's output, never whether its evidence was right.

    candidates -> every /bad and every detected signal (rephrase, interrupt, undo, unhappy) in the records, each with
                  a stable key, what you said, what CodeMitra answered, your note, and the trouble in that turn and
                  the one before (failed tools and tests): a hint that the cause was CodeMitra's code, not its manner
    review     -> you mark each new one: learn (a manner a rule can fix), bug (CodeMitra's code: fixed in code, never
                  learned from) or skip (not a real problem); the suggestion is learn only for a /bad on a turn
                  without trouble (your own judgement; the detectors are guesses)
    use        -> a round learns only from "learn"; a kept rule marks them used with its harness version, a dropped
                  one leaves them for the next round; `codemitra harness revert` reopens the ones its rules used

State: ~/.codemitra/harness/signal_review.json ({key: {status, ...}}); a key never reviewed is "new"."""
from __future__ import annotations

import json
import time
from pathlib import Path

from app.core import harness as H
from app.plural import counted

STATUSES = ("learn", "bug", "skip", "used")
DETECTED = ("rephrase", "interrupt", "undo", "unhappy")  # signals a rule or the model detected, not you


def state_path() -> Path:
    return H.home() / "harness" / "signal_review.json"


def load_state() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)  # never a half-written file: a lost review would be asked again, a broken one lost


def key_of(t: float, signal: str) -> str:
    """One conversation can be in its project's records and in the central store: the key ignores where."""
    return f"{round(float(t or 0), 3)}:{signal}"


def _rows(path: Path) -> list[dict]:
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for x in lines:
        try:
            out.append(json.loads(x))
        except ValueError:
            continue
    return out


def _trouble(rows: list[dict], turns: set) -> tuple[int, str]:
    """Failed tool runs and failed test gates in these turns: (count, one line naming them)."""
    names: dict[str, int] = {}
    turn = None
    for r in rows:
        if r.get("kind") == "turn_start":
            turn = r.get("turn")
        if turn not in turns:
            continue
        if r.get("kind") == "tool" and r.get("ok") is False:
            names[str(r.get("name") or "tool")] = names.get(str(r.get("name") or "tool"), 0) + 1
        elif r.get("kind") == "gate" and "fail" in str(r.get("check") or ""):
            names["test gate"] = names.get("test gate", 0) + 1
    n = sum(names.values())
    return n, ", ".join(f"{k} ×{v}" if v > 1 else k for k, v in sorted(names.items(), key=lambda x: -x[1]))


def candidates(files: list[Path]) -> list[dict]:
    """Every signal a round could learn from, newest first, once each (D-098). Turns kept as held-out "real" cases
    are left out: they judge rules, so a rule is never fitted to them (D-078 step 6)."""
    from app.core import cases as cases_mod
    held_out = cases_mod.held_out_texts()
    found, seen = [], set()
    for f in files:
        for rows in cases_mod._sessions(_rows(f)):  # E-120: turn numbers restart in every session of a file
            said = {r.get("turn"): str(r.get("user", "")) for r in rows if r.get("kind") == "turn_start"}
            answered = {r.get("turn"): str(r.get("text", "")) for r in rows if r.get("kind") == "turn_end"}
            for r in rows:
                kind = r.get("kind")
                if kind == "feedback" and r.get("verdict") == "bad":
                    name = "bad"
                elif kind == "signal" and r.get("signal") in DETECTED:
                    name = r["signal"]
                else:
                    continue
                turn = r.get("of_turn")
                you = said.get(turn, "")
                if not you or you.startswith("/") or " ".join(you.split()) in held_out:
                    continue
                key = key_of(r.get("t"), name)
                if key in seen:
                    continue
                seen.add(key)
                near = {turn, turn - 1} if isinstance(turn, int) else {turn}
                n, what = _trouble(rows, near)
                found.append({"key": key, "t": float(r.get("t") or 0), "signal": name,
                              "detected": name != "bad", "by": str(r.get("source") or ("you" if name == "bad"
                                                                                        else "rule")),
                              "project": f.parent.name.rsplit("-", 1)[0], "turn": turn, "you": you[:300],
                              "mitra": answered.get(turn, "")[:300],
                              "note": str(r.get("note") or r.get("why") or "")[:300],
                              "next": said.get(turn + 1, "")[:300] if isinstance(turn, int)
                              and name in ("rephrase", "unhappy") else "",
                              "trouble": n, "trouble_text": what})
    return sorted(found, key=lambda x: -x["t"])


def status(key: str, state: dict | None = None) -> str:
    return str(((state if state is not None else load_state()).get(key) or {}).get("status") or "new")


def unreviewed(files: list[Path]) -> list[dict]:
    state = load_state()
    return [c for c in candidates(files) if status(c["key"], state) == "new"]


def suggest(c: dict) -> str:
    """The default answer in the review; you decide. Trouble in the turn: probably CodeMitra's code (bug). Your own
    /bad on a clean turn: learn. A detected signal on a clean turn: skip (a regex or the model guessed it: "why
    dont you create a new folder" was a suggestion, not a complaint)."""
    if c.get("trouble"):
        return "bug"
    return "skip" if c.get("detected") else "learn"


def mark(keys: list[str], new_status: str, **extra) -> None:
    if new_status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    state = load_state()
    for k in keys:
        state[k] = {**(state.get(k) or {}), "status": new_status, "at": time.strftime("%Y-%m-%d %H:%M"), **extra}
    save_state(state)


def learnable(files: list[Path], limit: int = 12) -> list[dict]:
    """What a round learns from: the signals you marked learn, not used by a kept rule yet, newest first."""
    state = load_state()
    return [c for c in candidates(files) if status(c["key"], state) == "learn"][:limit]


def mark_used(keys: list[str], version: int, rule: str = "") -> None:
    mark(keys, "used", rule_version=int(version), rule=rule[:200])


def reopen_after(version: int) -> int:
    """`codemitra harness revert <version>`: the evidence of the rules taken back is learnable again."""
    state, n = load_state(), 0
    for v in state.values():
        if v.get("status") == "used" and int(v.get("rule_version") or 0) > int(version):
            v.update(status="learn", rule_version=None, reopened=time.strftime("%Y-%m-%d %H:%M"))
            n += 1
    if n:
        save_state(state)
    return n


def bugs(files: list[Path]) -> list[dict]:
    """The signals you marked bug: work for a code fix (a Claude Code session, the coach), never for a rule."""
    state = load_state()
    return [c for c in candidates(files) if status(c["key"], state) == "bug"]


def counts(files: list[Path]) -> dict[str, int]:
    state = load_state()
    out = {s: 0 for s in ("new",) + STATUSES}
    for c in candidates(files):
        out[status(c["key"], state)] += 1
    return out


def describe(c: dict) -> str:
    """One signal for the review screen."""
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(c["t"])) if c.get("t") else "?"
    who = "your /bad" if c["signal"] == "bad" else f"{c['signal']} (detected by {c['by']})"

    def one(text: str, n: int) -> str:  # one line each, so the screen reads as a list
        text = " ".join(str(text or "").split())
        return text if len(text) <= n else text[: n - 1] + "…"
    lines = [f"{who} · {c['project']} · {when}", f"  you:   {one(c['you'], 200)}"]
    if c.get("mitra"):
        lines.append(f"  mitra: {one(c['mitra'], 200)}")
    if c.get("note"):
        lines.append(f"  note:  {one(c['note'], 160)}")
    if c.get("next"):
        lines.append(f"  then:  {one(c['next'], 160)}")
    if c.get("trouble"):
        lines.append(f"  ! {counted(c['trouble'], 'failure')} in this turn or the one before ({c['trouble_text']}): "
                     "probably CodeMitra's code, not its manner")
    return "\n".join(lines)
