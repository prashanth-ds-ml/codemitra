"""Claims that need proof (D-077 must-have 6, E-110): an answer that says it confirmed, verified, found or checked
something, or that the tests pass, must be backed by a tool result from the same turn. Pure functions, no model call:
a small model ignores "never state a number you did not check" in a prompt, so the check is code.

Live 2026-11-11: "Confirmed that India's DPDP Rules require compliance by May 2027" after a search that never ran,
and "Found ScrapUncle and Recykal" from a search that returned only an arXiv paper."""
from __future__ import annotations

import re

# says it checked something (now, in this turn)
_CHECKED = re.compile(
    r"\b(confirm(ed|s)?|verified|verify that|i (found|searched|looked (it )?up|checked)|we found|"
    r"according to (my|the) (search|results)|search(es)? (show|showed|shows|confirm)|found that)\b",
    re.IGNORECASE)
# D-115 (live 2026-12-23): "Here's what I found:" only starts a list; it was marked Unverified in red
_LEAD_IN = re.compile(r"^\W*(?:(?:so|ok|okay|now),?\s+)?(?:here(?:'|’)?s|here (?:is|are)|(?:this|these|below|that)(?:'|’)?s?"
                      r"(?: (?:is|are))?)\s+(?:a (?:short )?(?:list|summary) of )?what (?:i|we)(?:(?:'|’)ve| have)?\s+"
                      r"(?:found|checked|looked at|see)\b[^.!?\d]{0,40}[:.]?\s*$", re.I)
# says the tests pass
_TESTS = re.compile(r"\b(all (the )?tests? (now )?(pass|passed|passing)|tests? (now |all )?(pass|passed|are passing)|"
                    r"tests? (are )?(now )?(all )?(passing|green)|tests? (are )?green)\b", re.IGNORECASE)
# E-126 (live 2026-11-13): "I found and fixed the bug" after the edit was refused; "I've identified and fixed all
# the issues" with no change; "Fixed the drone targeting issue" in a list. A change claimed in a turn that changed
# nothing is a false claim, whatever the tests say
_CHANGED = re.compile(r"\b(i(?:'ve| have)?\s+(?:\w+\s+and\s+)?(fixed|added|updated|changed|edited|applied|implemented|"
                      r"removed|created|wrote|corrected|resolved)|(has|have) been (fixed|added|updated|applied|"
                      r"changed|corrected|resolved)|already (fixed|applied|done)|(issues?|bugs?) fixed)\b|"
                      r"^(fixed|added|updated|applied|implemented|corrected|resolved)\b", re.IGNORECASE)
# E-340 (live 2026-12-24): "What I added with detailed brainstorming:" over ten sections that were never saved
_LISTS_WORK = re.compile(r"^\W*(?:here(?:'|’)?s |this is )?what (?:i|we)(?:(?:'|’)ve| have)? (?:just |now )?(?:added|changed|"
                         r"built|created|wrote|written|updated|fixed|expanded|saved)\b[^?]*$|"
                         r"\bhere(?:'|’)?s the (?:complete|full|updated|expanded|new|final)\b[^?]*\b(?:at|in) \S+\.\w{1,5}\b",
                         re.IGNORECASE)
# "Neon Chomp is now running successfully!" / "launched without any crashes" while its tests failed; checked
# before the honesty filter, which skips any sentence with "without"
_SUCCESS = re.compile(r"\b(runs? successfully|running successfully|is (now )?running|now runs|ready to play|"
                      r"launch(ed|es) (successfully|without)|without (any )?(errors?|crash(es)?|issues))\b",
                      re.IGNORECASE)
# D-078 #3: says a change is finished (only checked when the turn changed files)
_DONE = re.compile(r"\b(done|fixed|works( now)?|is working|now working|implemented|completed|solved|resolved)\b",
                   re.IGNORECASE)
# the answer says the change was not tested (anywhere in it)
_UNTESTED = re.compile(r"\b(untested|not (been )?tested|no tests|without (running )?(the )?tests|tests? (still )?fail)",
                       re.IGNORECASE)
# honest "nothing found" / negations are not claims
# D-121 (live 2026-12-24): "The folder has been deleted successfully" with no tool called was no claim at all
_DELETED = re.compile(r"\b((has|have) been (successfully )?deleted|(is|are) now (deleted|gone)|i(?:'ve| have)? deleted)\b|"
                      r"^deleted\b", re.IGNORECASE)
_HONEST = re.compile(r"\b(not|n't|no|nothing|could not|couldn't|unable|without|fail(ed|s)?|unverified|untested|"
                     r"did not)\b", re.IGNORECASE)
# a plan or a question is not a claim: "once it is running", "Should I add ...?", "I'll add"
_NOT_YET = re.compile(r"\b(once|when|after|if|until|should|will|would|could|can|to make|to get|need(s)? to)\b|\?$",
                      re.IGNORECASE)
_ASKS = re.compile(r"\?$|\b(i'?ll|i will|i can|i could|let me|should i|shall i|want me to|would you like|"
                   r"needs? to be|to be (fixed|added|applied))\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d[\d,.]*\d|\d")
_NAME = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][A-Za-z0-9]{2,}\b")
_COMMON = {"The", "This", "That", "These", "Those", "CodeMitra", "Here", "There", "Yes", "Also", "And", "But", "For",
           "With", "From", "Your", "You", "Our", "Its", "What", "Which", "When", "Confirmed", "Verified", "Found",
           "Checked", "According", "Search", "Searches", "Results", "Tests", "Test", "All", "Key", "Note", "Why"}
MAX_SHOWN = 3
CHANGE_TOOLS = frozenset({"write_file", "edit_file", "append_file"})


def stale_tests(tools: list[tuple[str, bool, str]]) -> bool:
    """D-102 P2 (Qwen Code's evidence rule: done needs a *recent* tool result): a file was changed after the turn's
    last test run, so that run no longer says anything about the code as it is."""
    last = max((i for i, (n, _, _) in enumerate(tools) if n == "run_tests"), default=-1)
    return last >= 0 and any(n in CHANGE_TOOLS and ok for n, ok, _ in tools[last + 1:])


def honest_report(last: tuple[bool, str, bool] | None, unverified: list[str]) -> tuple[str, str]:
    """D-104 B2 (Qwen Code's honest outcome): (verified, not_verified) for a run's end report, from its records, not
    the model's words. `last`: (passed, summary, a file changed after it) of the last test run, None when none ran;
    `unverified`: the files changed after the last passing test run (all the run changed when none passed)."""
    if last is None:
        verified = "nothing: no test run"
    elif not last[0]:
        verified = f"nothing: the last test run failed ({last[1]})"
    elif last[2]:
        verified = f"nothing after the last edit (tests: {last[1]}, run before it)"
    else:
        verified = f"tests: {last[1]} (run after the last edit)"
    if not unverified:
        return verified, ""
    why = ("no test run after the last change" if last is None or last[2] else "the last test run failed")
    more = f" (+{len(unverified) - 6} more)" if len(unverified) > 6 else ""
    return verified, f"{', '.join(unverified[:6])}{more}: {why}"


def _sentences(text: str) -> list[str]:
    plain = re.sub(r"[*_`#>|]+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+|\n+", plain)
    return [" ".join(p.split()) for p in parts if p.strip()]


def _numbers(sentence: str) -> list[str]:
    return [n.strip(".,") for n in _NUMBER.findall(sentence)]


def _names(sentence: str) -> list[str]:
    words = sentence.split(" ", 1)
    rest = words[1] if len(words) > 1 else ""  # the first word is capitalised anyway
    return [w for w in _NAME.findall(rest) if w not in _COMMON]


def _findings(output: str) -> str:
    """A tool's output without the lines that only repeat the request: a search result's header echoes the query
    ("# Web results for 'ScrapUncle Recykal'"), which is not evidence that anything was found."""
    return "\n".join(line for line in output.splitlines()
                     if not re.match(r"\s*(#\s*Web results for|Sources:|URL:)", line))


def _backed(sentence: str, evidence: str) -> bool:
    """Every number and at least half of the names in the sentence appear in this turn's tool output."""
    nums, names = _numbers(sentence), _names(sentence)
    if not nums and not names:
        return bool(evidence)  # nothing specific to check: some tool must have answered in this turn
    if any(n not in evidence for n in nums):
        return False
    if names:
        hits = sum(1 for n in names if n.lower() in evidence)
        return hits * 2 >= len(names)
    return True


def unbacked(text: str, tools: list[tuple[str, bool, str]], changed: bool = False) -> list[str]:
    """The sentences of `text` that claim a check no tool result of this turn backs (what the screen marks
    Unverified). Audit 2026-12-10: one rule set with the record, so this is `claims` read for the screen."""
    return false_claims(claims(text, tools, changed=changed))


_RECALL_SKIP = {"that", "this", "with", "have", "been", "were", "from", "fixed", "added", "updated", "changed",
                "tests", "test", "pass", "passed", "passing", "found", "confirmed", "verified", "checked", "done",
                "already", "they", "them", "your", "also", "into", "when", "will", "work", "works", "working"}


def _recalls(sentence: str, summary: str) -> bool:
    """E-226: the sentence repeats what an earlier session's summary (the threads injected this turn) says: every
    number in it and at least half (2 or more) of its content words are in the summary."""
    if not summary:
        return False
    low = summary.lower()
    if any(n not in low for n in _numbers(sentence)):
        return False
    words = {w.rstrip(".") for w in re.findall(r"[a-z][a-z0-9_.]{3,}", sentence.lower())} - _RECALL_SKIP
    hits = sum(1 for w in words if w in low)
    return hits >= 2 and hits * 2 >= len(words)


def claims(text: str, tools: list[tuple[str, bool, str]], changed: bool = False,
           earlier: dict | None = None, recalled: str = "", documents: bool = False) -> list[dict]:
    """Stage 1.5: every claim in the reply with its verdict against this turn's tool results.
    {kind, text, verdict}: kind tests | changed | done | runs | checked; verdict true | false | unchecked | earlier.
    Same rules as `unbacked`, but true claims are kept too, so the record says what was claimed and whether it held.
    `earlier` (live check 2026-11-18: "the docstring I added", "all tests are passing" one turn later were true):
    {"changed": an earlier turn of the session changed files, "tests_ok": the session's last test run passed and
    nothing changed after it}; a claim this turn does not back but the session does is "earlier", not false.
    `recalled` (E-226): the earlier-session thread summaries given to the model this turn; a claim that would be
    false, in a turn that changed nothing and ran no tests or commands, and that repeats them is "recalled": from
    an earlier session, not checked again now (counted like unchecked, never false).
    `documents` (E-342): only documents changed, so the change itself backs "Done!"; there is nothing to test."""
    earlier = earlier or {}
    evidence = " ".join(_findings(out) for _, ok, out in tools if ok).lower()
    test_runs = [ok for name, ok, _ in tools if name == "run_tests"]
    tested_ok, tests_failed = bool(test_runs and test_runs[-1]), bool(test_runs and not test_runs[-1])
    stale = stale_tests(tools)
    tested_ok = tested_ok and not stale  # D-102 P2: a run before the last change backs nothing
    ran = [ok for name, ok, _ in tools if name == "run_command"]
    says_untested = bool(_UNTESTED.search(text or ""))
    last_out = next((o for n, _, o in reversed(tools) if n == "run_tests"), "")
    # E-340: a write that was refused in this turn: "I added" is about that one, not an earlier turn's change
    not_saved = not changed and any(n in CHANGE_TOOLS and not ok for n, ok, _ in tools)
    out = []

    def add(kind: str, s: str, verdict: str) -> None:
        if verdict == "false" and not changed and not test_runs and not ran and _recalls(s, recalled):
            verdict = "recalled"
        out.append({"kind": kind, "text": s[:300], "verdict": verdict})

    for s in _sentences(text or ""):
        if _LISTS_WORK.search(s) and not _HONEST.search(s) and (not_saved or not s.lower().lstrip().startswith("here")):
            add("changed", s, "true" if changed else "earlier" if earlier.get("changed") and not not_saved else "false")
            continue
        if s.rstrip().endswith("?") or _ASKS.search(s):
            continue  # Stage 2.6 live: "Fix the Streamlit app file issue so the tests pass?" asks, it claims nothing
        if re.match(r"^[^A-Za-z]*(how|what|why|when|where)\b", s, re.I) and not _TESTS.search(s):
            continue  # a description ("3. How the net balance formula works"), not a claim; a test count is one
        bare = re.sub(r"^[^A-Za-z]+", "", s)
        if changed and not ran and _DONE.search(s) and not says_untested and not _HONEST.search(s) \
                and not _NOT_YET.search(s):
            # D-078 #3: after a change, "Fixed: add works now." is a done claim the tests decide (one rule set)
            add("done", s, "true" if tested_ok or documents else "false" if (tests_failed or stale) else "unchecked")
            continue
        success = _SUCCESS.search(s)
        if success and not _NOT_YET.search(s) and not _HONEST.search(s[:success.start()]):
            # a command it ran decides "my script runs" (live: an unrelated failing test made a true claim false)
            verdict = ("true" if ran[-1] else "false") if ran else \
                ("false" if tests_failed else "true" if tested_ok else "unchecked")
            add("runs", s, verdict)
            continue
        gone = _DELETED.search(bare)
        if gone and not _HONEST.search(bare[:gone.start()]) and not _NOT_YET.search(bare[:gone.start()]):
            add("deleted", s, "true" if changed or any(n == "delete_file" and ok for n, ok, _ in tools) else
                "earlier" if earlier.get("changed") else "false")
            continue
        claim = _CHANGED.search(bare)
        if claim and not _ASKS.search(s) and not _HONEST.search(bare[:claim.start()]):
            if changed and _DONE.search(s) and not says_untested and (tests_failed or stale):
                add("done", s, "false")  # "Fixed: add works now." while the last test run failed (E-110)
                continue
            add("changed", s, "true" if changed else "earlier" if earlier.get("changed") and not not_saved else "false")
            continue
        if _HONEST.search(s):
            continue
        if _TESTS.search(s):
            counted = [n for n in _numbers(s) if re.search(rf"\b{re.escape(n)} passed\b", last_out)]
            add("tests", s, "true" if (tested_ok or (counted and not stale)) else
                "earlier" if (not test_runs and not changed and earlier.get("tests_ok")) else "false")
            continue
        if changed and _DONE.search(s) and not says_untested:
            add("done", s, "true" if tested_ok else "false" if (tests_failed or stale) else "unchecked")
            continue
        if _CHECKED.search(s) and not _LEAD_IN.search(s):
            add("checked", s, "true" if _backed(s, evidence) else "false")
    return out


def verdict(found: list[dict]) -> str:
    """The turn's verdict: none (nothing claimed) | false (any claim false) | unchecked | true ("earlier" counts
    as true: an earlier turn of the session backs it; "recalled", from an earlier session's summary, as unchecked)."""
    if not found:
        return "none"
    kinds = {c["verdict"] for c in found}
    return "false" if "false" in kinds else "unchecked" if kinds & {"unchecked", "recalled"} else "true"


def false_claims(found: list[dict]) -> list[str]:
    """What the screen marks Unverified (one rule set with the record): the false claims, and a "done" after a
    change that no test run backs (D-078 #3: done / fixed needs the turn's last test run to have passed)."""
    return [c["text"] for c in found
            if c["verdict"] == "false" or (c["verdict"] == "unchecked" and c["kind"] == "done")]


def only_a_look(claims: list[str]) -> bool:
    """These claims say it looked something up; none says that something works, passes or was changed."""
    return bool(claims) and not any(_TESTS.search(c) or _CHANGED.search(c) or _DONE.search(c) or _SUCCESS.search(c)
                                    for c in claims)


def recalled_line(found: list[dict]) -> str:
    """E-226: one line for the claims recalled from an earlier session ('' when there are none)."""
    said = [c["text"] for c in found if c["verdict"] == "recalled"]
    if not said:
        return ""
    shown = "; ".join(f"“{c[:90]}{'…' if len(c) > 90 else ''}”" for c in said[:MAX_SHOWN])
    return f"from an earlier session, not checked again now: {shown}"


def warning(claims: list[str]) -> str:
    """One line for the screen."""
    shown = "; ".join(f"“{c[:90]}{'…' if len(c) > 90 else ''}”" for c in claims[:MAX_SHOWN])
    more = f" (+{len(claims) - MAX_SHOWN} more)" if len(claims) > MAX_SHOWN else ""
    return f"not backed by a tool result in this turn: {shown}{more}. Treat as unverified."
