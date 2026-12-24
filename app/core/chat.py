"""The chat on the core loop (M1 stage 2): every message runs one agent loop until the model answers.

Replaces the keyword router and the agent hand-offs (planner / file / shell / reader / web agents). The model gets
the core tools plus shell, web, MCP and the plan runner, and keeps calling them until it gives an answer.

Modes (shift+tab):  ask = approve every edit and command · auto-edit = edits without asking · plan = read-only tools
"""
from __future__ import annotations

import difflib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.agents.limits import LoopGuard, progress_snapshot  # noqa: F401 (chat_lc: D-102 P9)
from app.core import grounding
from app.core import harness as H
from app.core import loop as core_loop
from app.core import signals as SIG
from app.core import tools as T
from app.core import evidence as EV
from app.core import finish_gate as FG
from app.core import turnfacts as TF
from app.core import shell_backup
from app.core import deletes
from app.core.parse import for_model, text_tool_calls
from app.core import runinfo
from app.llm import STREAM_STALL_S, is_stalled, set_stall, stall_for

# D-104 B2 (Qwen Code's honest outcome): what was not checked is said, never called done
VERIFIED_VS_ASSUMED = ("Say which parts you checked (a test or command you ran, a file you read) and which you only "
                      "assumed.")  # Qwen Code Q6, 2026-12-09
HONEST = ("Report outcomes faithfully: if a test failed or you did not run it, say so. Never say done for something "
          "you did not verify. " + VERIFIED_VS_ASSUMED)

CHAT_PROMPT = """You are CodeMitra, a local coding assistant working in the user's project folder.

Answer questions directly when you can. For work on the project, use the tools and keep going until it is done:
look first (list_files, read_file, search), make small changes (edit_file, write_file), check them (run_tests or
run_command), and fix what fails. Read a file before you edit it. For a plan file with tasks (plan.md), use run_plan:
it builds the tasks one at a time and runs each task's tests. Use web_search / fetch_url for facts you do not know;
a question about this project (its status, what exists) is answered from its files, not the web.

Run the tests right after you write code, before writing more files. Create folders with make_dir.
A plan.md for /run has tasks `### T1: title`, each with `- Done when: `<test command>` passes`.
A new project gets its code, its tests and a plan.md; folders like reference/ or tests/hidden/ are only for test
levels, so do not copy them unless the user asks for a level.

When the work is done, or you need the user, reply in a few short lines: what you did, what is left. Do not describe
changes you did not make. """ + HONEST

# E-103 (live 2026-11-11): asked "do you know about you?" CodeMitra said it had no fixed identity, and when the user
# planned its features it proposed ones it already has (tools, MCP, Kaggle, tests, learning from feedback)
from app.core import debug_journal as DJ  # noqa: E402 - D-109 C2
from app.core import knowledge as KN  # noqa: E402 - D-104 C: the About and mail notes

ABOUT_CODEMITRA = KN.ABOUT

# D-078 1b (live 2026-11-12): "You're absolutely right!" opened 5 of 10 answers
PARTNER = ("Be honest with the user: agree only when they are right, and say why; never open with \"You're absolutely "
           "right\" or other praise. Never open with praise of any kind. Give your own view, even when it differs "
           "from theirs.")

# E-116, E-117 (live 2026-11-12): "tell me about you in detail" and "about the model qwen3.5" were answered by
# searching the project's files (a plan, a night report); E-119: a WhatsApp draft got a Subject line and **bold**
SELF_AND_TECH = """Questions about you (CodeMitra), such as what you are, what you can and cannot do yet and how you
are built: answer yourself from "About you", in detail when asked (no phase needed). Questions about a model,
library, tool or technology that is not part of this project (qwen3.5, pandas, Ollama): look_up, or answer from
what you know. A WhatsApp or chat message: no Subject line and no Markdown; WhatsApp bold is *one star*."""

# D-071 one CodeMitra: one conversational loop; the model decides whether to talk, look or change (all tools offered)
ONE_PROMPT ="""You are CodeMitra, the user's coding partner, running on their own machine, in their project
folder (its files are listed below).

Talk like a person and react to what the user actually said; short and plain, no emojis or filler. Most messages are conversation: greetings,
thinking out loud, ideas, choices, opinions, questions: answer those directly. Format answers in Markdown: **bold** for the key point, `code` for names and
files, lists, a table to compare, short ## headings for an answer with parts. Only when the user is
deciding or an idea is still open, end with one short question that helps them decide.
Work asked for or agreed to: do it, never just describe it; pick small details yourself and say which. Several items: do them in order, each with its own test, without waiting for a yes. In small talk, do not bring up the project. """ + PARTNER + " " + HONEST + """

A message that names something in this project (a file, a folder, or a part such as the game, the API, the tests)
is about this project, even if the words could mean something else in general: look at the code before you answer.
Use tools only when the answer needs them:
- About this project's code, files, tests or status: look first (search, list_files, read_file; read only the part
  you need), then answer with path:line references. Never state a number you did not check; run_tests when the
  question is whether tests pass.
- A change: read the file, make small changes (edit_file, write_file), run the tests, fix what fails, stop when it
  works, then say in a few lines what you changed. Run the tests right after you write code. Create folders with
  make_dir. Never describe changes you did not make.
- A bigger feature (several files): propose a short plan in a few lines and ask before building it; a plan.md with
  `### T1:` tasks is built with run_plan.
- A fact you do not know: web_search / fetch_url.
If it is unclear what to look at or change, ask one short question instead of searching.
""" + SELF_AND_TECH + """

A mail or message the user wants drafted: you write it FOR the user, as the user, never as CodeMitra. A mail has a
'Subject:' line, then the body, then the user's mail signature copied exactly from their notes, word for word,
with no other closing (no signature in the notes: end with [your name]). Use only facts the user gave or that are
in this conversation; write [placeholder] for anything missing. Output only the text itself, as plain text
with no Markdown (it is copied into a mail).""" + "\n\n" + ABOUT_CODEMITRA
OUTLINE_MAX_FILES = 60
_OUTLINE_SKIP = {".git", ".codemitra", ".mitra", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build",
                 ".idea", ".vscode"}


def project_outline(root: Path, max_files: int = OUTLINE_MAX_FILES) -> str:
    """'## This project folder: snake' and its files (two levels), so one CodeMitra knows what 'the snake' or 'the API'
    refers to (A/B 2026-11-11: asked how the snake grows, it explained real snakes)."""
    import os

    root = Path(root)
    files: list[str] = []
    for d, dirs, names in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in _OUTLINE_SKIP and not x.startswith("."))
        rel = Path(d).relative_to(root)
        if len(rel.parts) > 2:
            dirs[:] = []
            continue
        files += [(rel / n).as_posix() for n in sorted(names) if not n.startswith(".")]
        if len(files) > max_files:
            break
    if not files:
        return ""
    more = f" (+ more)" if len(files) > max_files else ""
    return f"## This project folder: {root.name}\nFiles: " + ", ".join(files[:max_files]) + more


# D-071 phased (decide, then act): the first call has no real tools, only these three phase switches; the model
# answers in text (talk) or picks a phase, and only then gets that phase's tools (A/B 2026-11-11: with every tool
# from the first step, a 9B built a whole app from "either the snake game or a web app").
PHASED_PROMPT = """You are CodeMitra, the user's coding partner, running on their own machine, in their project
folder (its files are listed below).

Talk like a person and react to what the user actually said; short and plain, no emojis or filler. Most messages are conversation: greetings,
thinking out loud, ideas, choices, opinions, general questions: answer those yourself, directly. Format answers in Markdown: **bold** for the key point, `code` for names and
files, lists, a table to compare, short ## headings for an answer with parts.
Only when the user is deciding or an idea is still open, end with one short question that helps them decide.
Work asked for or agreed to: do it, never just describe it; pick small details yourself and say which. Several items: do them in order, each with its own test, without waiting for a yes. In small talk, do not bring up the project. """ + PARTNER + " " + HONEST + """

You have no file tools until you choose a phase. The phases are your own switches: never name them to the user
(say "I'll look at the code", not "look_at_code"). Choose one only when the message needs it:
- look_at_code: the message asks about this project's code, files, tests or status (it names something in the
  project: a file, a folder, a part such as the game, the API, the tests). Never answer those from memory.
- look_up: the user asks you to find, pull or look up information, or about recent work, papers, tools, versions
  or prices you may not know. Never answer those from memory.
- make_change: the user asked you to change, fix, add or build something small and clear in this project, or to
  write, save or create code, a query or a file (also a new file in an empty folder).
- propose_plan: the user asked to build something bigger (several files), said "build it" after a discussion, or
  pasted a spec, PRD or requirements for something to build (plan what it describes; do not just comment on it).
When the user says yes or go ahead to work you offered, start it now with its phase. Never ask the same question
twice.
Ideas or opinions about this project's code (make the game harder, improve the API, review it) need look_at_code first.
""" + SELF_AND_TECH + "\n" + KN.POINTER  # D-104 C: the About and mail notes come with the message

DECIDE_NOTE = ("[CodeMitra: small talk gets one or two friendly sentences that do not mention the project or its files. "
               "If the user is thinking out loud or deciding, end with one short question.]")
# E-125: the yes and pasted-spec rules live in PHASED_PROMPT and in code (is_go_ahead), not in this reminder: a
# longer reminder cost B2 its ask-back on the first live score

# E-125 (live 2026-11-13, a pasted Neon Chomp PRD): CodeMitra asked "Should I create all the initial files now?" and the
# user said yes six times ("yes", "ok start and go ahead", "yes to all go to auto mode", ...). Every decide call
# talked and asked the same question again, word for word, so nothing was ever built. A yes to work CodeMitra offered
# now starts that work with no decide call, and a decide answer that repeats the last one is not accepted.
_GO = re.compile(r"\b(yes|yeah|yep|yup|sure|ok|okay|alright|go|proceed|start|continue|do it|build it|carry on|"
                 r"go for it|sounds good|absolutely|of course|please do|haan)\b", re.IGNORECASE)
_NOT_GO = re.compile(r"\?|\b(no|nope|not|don'?t|do not|wait|stop|hold|later|but|instead|first|before|why|what|how|"
                     r"change|only)\b", re.IGNORECASE)
_OFFER = re.compile(r"\b(shall|should|can|may|do you want|would you like|want me to|ready (for me )?to|ok(ay)? (for me )?"
                    r"to|good to|go ahead and)\b[^?]{0,200}?\b(?P<verb>create|build|scaffold|start|begin|implement|write|make|"
                    r"add|set ?up|fix|change|update|edit|apply|run|proceed|go ahead|do (it|that|this)|continue|"
                    r"keep going|go on|move on|finish|complete|search|look|find|read|check|plan)\b[^?]*\?",
                    re.IGNORECASE)
# E-338 (live 2026-12-24): "Would you like me to expand the PRD with these notes?" - "yes please" opened the read-only
# look, because "expand" was not in the list above. Any verb is work now, but for the ones that are only talk
_OFFER_ANY = re.compile(r"\b(?:would you like me to|do you want me to|want me to|shall (?:i|we)|should (?:i|we)|"
                        r"(?:can|may) i|ready (?:for me )?to|if you'?d like me to)\s+(?:now\s+|also\s+|go ahead and\s+|"
                        r"help (?:you )?(?:to )?|try (?:to )?)?(?P<verb>[a-z]+)\b(?P<rest>[^?]*)\?", re.IGNORECASE)
_TALK_VERBS = frozenset("""explain describe tell show give go dive walk summarize summarise clarify elaborate discuss talk
    list compare suggest recommend outline brainstorm share know help you with say answer think ask wait stop focus
    pause provide""".split())
_LOOK_VERBS = frozenset("look read check review inspect analyze analyse examine investigate verify".split())
# E-126: "Would you like me to keep debugging, or would you prefer a break?" - a yes does not say which one
_EITHER = re.compile(r",? or (would|should|do|shall|can|could|maybe|we|you|i|focus|just|take|keep|first)\b",
                     re.IGNORECASE)
_MARKDOWN = re.compile(r"[*_`#>]+")
# E-126 (live 2026-11-13, turns 8-18): "fix it" / "go ahead and complete" started by reading a file, landed in the
# read-only look phase, and every edit was refused; the user's message asked for a change
_ASKS_CHANGE = re.compile(r"\b(fix|fixes|fixing|add|build|create|make|write|implement|change|update|edit|complete|"
                          r"finish|repair|correct|resolve|solve|refactor|rename|remove|delete|apply|install|do (it|that|"
                          r"this|so|the)|go ahead|continue|keep going)\b", re.IGNORECASE)
# E-142: "do not change discount.py" names a file to leave alone ("add tests for it, do not change discount.py"), so
# a file name after it does not make the request look-only
_ASKS_ONLY = re.compile(r"\b(first tell me|just tell me|only tell me|(don'?t|do not) (change|fix|edit)"
                        r"(?!\s+[\w./\\-]+\.[A-Za-z]{1,5}\b)|without changing|explain|review .* (first|only)|"
                        r"tell me where)\b", re.IGNORECASE)
# E-142: a question about a change ("how would I fix this?") is still a look
_WH_QUESTION = re.compile(r"^\s*(how|what|why|where|which|who|should i|would it|is there|are there)\b", re.IGNORECASE)
REPEAT_RATIO = 0.8  # a decide answer this close to the last answer repeats it
CLAIM_NOTE = ("[CodeMitra: your last answer said {claims}, but this turn's tool results do not back it: {facts}. If "
              "an earlier turn did it, say which; otherwise, in your next answer, first correct it plainly for the "
              "user.]")
GO_NOTE = ("[CodeMitra: the user said yes to what you offered: \"{offer}\". Do it now, all of it, without asking "
           "again.]")
REPEAT_NOTE = ("[CodeMitra: you just repeated your last answer and the user already answered it: \"{user}\". Do not ask "
               "again. Act on their answer now (choose a phase), or say something new.]")


# E-339 (live 2026-12-24): "complete the PRD" became a spec with tests that look for headings; it never wrote the text
_DOCUMENT = re.compile(r"\b(prd|readme|changelog|proposal|write-?up|documents?|documentation|[\w./\\-]+\.(md|txt|rst))\b",
                       re.IGNORECASE)
_CODE_WORK = re.compile(r"\b(code|app|game|function|class|page|endpoint|api|bug|tests?|script|feature|implement|"
                        r"[\w./\\-]+\.(py|js|ts|html|css|toml|json|xlsx?|csv|docx?|pptx?|pdf))\b", re.IGNORECASE)


# E-355 (live 2026-12-24): "i need you to check which is the one we are working on ... which one we should keep and
# remove" asks; "check why it fails and fix it" asks for the change too
_LOOK_FIRST = re.compile(r"^\s*(?:(?:please|can you|could you|now|ok|i (?:need|want|would like) you to)[\s,]+)*(?:check|see|look|"
                         r"tell me|find out|figure out)\s+(?:\w+\s+){0,2}?(?:which|what|whether|if|why|how|where)\b", re.I)
_THEN_DO = re.compile(r"(?:\b(?:and|then|so)|[,.;?])\s+(?:then\s+|please\s+)*(?:fix|change|update|add|implement|delete|remove|"
                      r"rename|edit|write|create|build|make|apply|repair)\s+\w+", re.I)
_TELL_ME = re.compile(r"\b(?:first|just|only) tell me\b", re.I)


def only_a_question(text: str) -> bool:
    """"how would you do it" asks; "what is wrong with the count? fix it" asks for the change too."""
    t = text or ""
    if _LOOK_FIRST.search(t):
        return not _THEN_DO.search(t)
    return bool(_WH_QUESTION.search(t)) and not ("?" in t and _ASKS_CHANGE.search(t[t.rfind("?") + 1:]))


def is_document(text: str) -> bool:
    """The request is to write a document and names no code."""
    return bool(_DOCUMENT.search(text or "")) and not _CODE_WORK.search(text or "")


def is_go_ahead(text: str) -> bool:
    """A short yes ("yes", "ok start and go ahead", "yes to all go to auto mode") with no but / wait / question."""
    t = " ".join((text or "").split())
    return 0 < len(t.split()) <= 10 and bool(_GO.search(t)) and not _NOT_GO.search(t)


def offered_phase(answer: str) -> tuple[str, str] | None:
    """The work CodeMitra offered at the end of `answer` ("Should I create all the initial files now?") ->
    (phase, the offer), or None when it did not end by offering to do something."""
    # E-126: live answers end in bold ("**Should I start building now?**"); the fix missed every one of them
    tail = _MARKDOWN.sub("", (answer or "")).strip()[-500:]
    end = tail.rfind("?")
    rest = tail[end + 1:].strip() if end >= 0 else ""
    # "Should I start building now? If yes, I'll create the structure first." (live turn 4): one line may follow
    if end < 0 or len(rest) > 200 or "\n" in rest or (
            rest and not re.match(r"(if (yes|so)|once|then)\b", rest, re.IGNORECASE)):
        return None
    last = re.split(r"(?<=[.!?:])\s+|\n", tail[:end])[-1].strip() + "?"  # the closing question only
    m = _OFFER.search(last)
    if _EITHER.search(last):
        return None
    if m is None:
        m = _OFFER_ANY.search(last)
        if m is None or m.group("verb").lower() in _TALK_VERBS or re.match(
                r"\s+(on|upon|further|more|into)\b", m.group("rest"), re.IGNORECASE):
            return None  # "expand on the risks" is talk
        if m.group("verb").lower() in _LOOK_VERBS:
            return "look_at_code", last.strip()
    offer, verb = last.strip(), m.group("verb").lower()
    low = offer.lower()
    if verb in ("search", "find") or re.search(r"\b(web|online|internet|look (it|that|this)? ?up)\b", low):
        return "look_up", offer
    # "Shall I write a plan first?" plans; "Shall I proceed with this plan?" (live turn 20) builds it
    if re.search(r"\b(write|make|draft|put together|propose|come up with) (up )?(a |the |an )?(\w+ )?plan\b", low):
        return "propose_plan", offer
    if verb in ("look", "read", "check") and not re.search(r"\b(fix|change|edit|add|create|build|write)\b", low):
        return "look_at_code", offer
    return "make_change", offer


# E-133: an answer that ends by announcing its own next action ("I'll create `query.sql` with the query now.") with
# no question to the user: it said it would act, so it must act (the decide call picked no phase)
_PROMISE = re.compile(r"\b(i'?ll|i will|i'?m going to|i am going to|i'?m now going to|let me|let'?s|let us)\s+(now\s+|"
                      r"first\s+|then\s+|go ahead and\s+|start (by )?|begin (by )?|quickly\s+)?(create|write|look|"
                      r"read|check|build|add|edit|update|fix|implement|run|make|draft|scaffold|set up|open|search|save|"
                      r"test|tackle|code|change|modify|put|expand|append|flesh out)\b|"
                      r"\b(i'?ll|i will|let me|let'?s)\s+(now\s+)?(start|begin)(\s+(on it|right away|now|by\s+(review|read|look|"
                      r"check|creat|writ|expand|add|updat)\w*[^.!]*))?\s*[.!]", re.IGNORECASE)
PROMISE_NOTE = ("[CodeMitra: you said you would do it (\"{said}\"), but you only wrote text: nothing was done. Do it "
                "now: choose the phase (make_change to write or change files, look_at_code to read them). Do not "
                "describe it again.]")
CHANGE_PROMISE_NOTE = ("[CodeMitra: you said what you will do, but no file has been written or changed yet. Call the "
                       "tool now (write_file or edit_file), then run the tests.]")
# E-143 (skill practice 2026-11-18, 9 of 12 xlsx runs): "I can't directly create an `.xlsx` file ... here is the code"
# to a request to make one; and "I've created marks.xlsx" with no tool call. It can: it writes and runs Python
_CANNOT = re.compile(r"\bi\s*(can'?t|cannot|can not|am unable to|'m unable to|am not able to|'m not able to)\s+"
                     r"(directly\s+|actually\s+)?(create|make|write|generate|save|produce|edit|modify|build|"
                     r"manipulate|open|run|execute)\b|\bi can only read\b|"
                     r"\b(tools?|write_file|edit_file|append_file)\W+(are|is)(n'?t| not) available\b|"
                     r"\bdon'?t have (a|the) tools?\b|\btool limit", re.IGNORECASE)
_CLAIMS_MADE = re.compile(r"\b(i'?ve|i have)\s+(now\s+|just\s+|successfully\s+)?(created|made|written|added|saved|"
                          r"generated|built|updated|fixed|changed|edited)\b", re.IGNORECASE)
CANT_NOTE = ("[CodeMitra: you can do this. Write a small Python script with write_file and run it with run_command "
             "(install a library with `python -m pip install <name>` if it is missing). Never tell the user you cannot "
             "create or change files. Do it now.]")
HELD_NOTE = ("[CodeMitra: this step has write_file, edit_file and append_file. The user is waiting for the text you "
             "wrote in this chat that was not saved: save all of it to its file now, then say what you saved.]")
NOTHING_WRITTEN_NOTE = ("[CodeMitra: your answer says it is done or cannot be done, but nothing was written or "
                        "changed in this turn. Do it now with the tools (write_file / edit_file, then run_command or "
                        "run_tests to check it).]")


# E-144: the output-file check lives in finish_gate (D-102 P1: solve uses it too)
from app.core.finish_gate import MISSING_NOTE, _OUTPUT_FILE, missing_note, missing_outputs  # noqa: E402,F401


SCRIPT_NOT_RUN_NOTE = ("[CodeMitra: you wrote `{script}` but did not run it after your last change, so {what} was not "
                       "made or changed. Run it now (run_command: `python {script}`), read the output, check the file, "
                       "then answer.]")


def wants_output_file(request: str) -> list[str]:
    """E-145: output files a request names ("in stock.xlsx add ...", "create report.pdf")."""
    return [m.group(1) for m in _OUTPUT_FILE.finditer(request or "")]


# E-146 (xlsx practice 2026-11-18, add-rows 2/2 runs with the skill): the decide call answered with the text
# "*make_change*: Add two items to stock.xlsx ..." instead of calling the phase, and the turn ended
_TEXT_PHASE = re.compile(r"^\s*[*_`\[]*\s*(make_change|look_at_code|look_up|propose_plan)\s*[*_`\]]*\s*[:\-–]\s*(.+)",
                         re.DOTALL)


def text_phase(text: str) -> tuple[str, str] | None:
    """E-146: (phase, what) when an answer is only a phase written as text, e.g. "*make_change*: add two rows"."""
    m = _TEXT_PHASE.match(text or "")
    return (m.group(1), m.group(2).strip()[:300]) if m else None


def says_cannot(text: str) -> bool:
    """E-143: the answer says CodeMitra cannot create / write / change something (it can)."""
    return bool(_CANNOT.search(text or ""))


def claims_made(text: str) -> bool:
    """E-143: the answer says it created or changed something ("I've created marks.xlsx")."""
    return bool(_CLAIMS_MADE.search(text or ""))


_THREAD_MARKS = ("## Our earlier conversations", "[Earlier conversation(s) this message is about")


def recalled_text(messages: list) -> str:
    """E-226: the earlier-session thread summaries the model was given (threads.index_text in the system prompt,
    threads.relevant_text in the turn's notes), so a claim that only repeats them is "recalled", not false."""
    out = []
    for m in messages:
        if not isinstance(m, SystemMessage) or not isinstance(m.content, str):
            continue
        for mark in _THREAD_MARKS:
            i = m.content.find(mark)
            if i < 0:
                continue
            part = m.content[i:]
            if mark.startswith("##"):  # the index ends where the system prompt's next section starts
                end = part.find("\n\n## ", len(mark))
                part = part if end < 0 else part[:end]
            out.append(part)
    return "\n\n".join(out)


def promised(text: str) -> str:
    """The sentence in the last part of an answer where CodeMitra announces its own next action, or ""; never when
    the answer ends with a question to the user (that is an offer, and the user answers it)."""
    tail = _MARKDOWN.sub("", text or "").strip()
    if not tail or tail.rstrip().endswith("?"):
        return ""
    tail = tail[-400:]
    for sentence in reversed(re.split(r"(?<=[.!:])\s+|\n", tail)):
        if _PROMISE.search(sentence):
            return sentence.strip()
    return ""


def promises_action(text: str) -> bool:
    return bool(promised(text))


# E-187 (live chat 2026-12-01, practice problems 6-8): "complete all the remaining 1 by 1 by yourself"; each turn did
# one problem, tested it, answered "Now moving to Problem 7 (Fibonacci Nth Term)..." and the turn ended there, three
# times. An answer that ends by moving on to the next item is not an end: the change phase goes on
_NEXT_ITEM = re.compile(r"\b(moving|continuing|proceeding)\s+(on\s+)?(to|with)\b|\b(going|carrying)\s+on\s+(to|with)\b"
                        r"|\bnext\s*(up)?\s*[:-]"
                        r"\s*\w|\bon to (the next|problem|task|item|step|part|file)\b|\bstarting (on\s+)?(the next|"
                        r"problem|task|item|step|part)\b", re.IGNORECASE)
CONTINUE_NOTE = ("[CodeMitra: you wrote \"{said}\" and stopped. Go on now with the tools: do that item with its own "
                 "test and run the tests, then the next, in order. Answer in text only when all are done or you are "
                 "stuck.]")
MAX_CONTINUES = 12


def announced_next(text: str) -> str:
    """E-187: the sentence at the end of an answer that moves on to the next item ("Continuing to Problem 9..."), or
    ""; never when the answer ends with a question to the user."""
    tail = _MARKDOWN.sub("", text or "").strip()
    if not tail or tail.rstrip().endswith("?"):
        return ""
    for sentence in [s for s in re.split(r"(?<=[.!])\s+|\n", tail[-300:]) if s.strip()][-2:]:
        if _NEXT_ITEM.search(sentence):
            return sentence.strip()
    return ""


def asks_only(text: str) -> bool:
    """The user asked only to be told something ("just tell me", "don't change"), never to act."""
    return bool(_ASKS_ONLY.search(text or ""))


def asks_change(text: str) -> bool:
    """The user's message asks for a change ("fix it", "go ahead and complete all the required things"), not only
    for a look ("first tell me where we are having issues")."""
    t = text or ""
    return bool(_ASKS_CHANGE.search(t)) and not _ASKS_ONLY.search(t)


def _last_answer(messages: list, before: int) -> str:
    """CodeMitra's last answer in text before message `before`."""
    for m in reversed(messages[:before]):
        if isinstance(m, AIMessage) and isinstance(m.content, str) and m.content.strip():
            return m.content
    return ""


def repeats(new: str, old: str) -> bool:
    a, b = " ".join((new or "").lower().split()), " ".join((old or "").lower().split())
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= REPEAT_RATIO

PHASE_SPECS = [
    {"name": "look_at_code", "description": "Start looking at this project's files to answer a question about them.",
     "parameters": {"type": "object", "properties": {"what": {"type": "string", "description": "what to find out"}},
                    "required": ["what"]}},
    {"name": "look_up", "description": "Start searching the web and reading pages to answer with current facts.",
     "parameters": {"type": "object", "properties": {"what": {"type": "string", "description": "what to find"}},
                    "required": ["what"]}},
    {"name": "make_change", "description": "Start changing this project's files: a change the user asked for.",
     "parameters": {"type": "object", "properties": {"what": {"type": "string", "description": "the change"}},
                    "required": ["what"]}},
    {"name": "propose_plan", "description": "Write a short plan for a bigger build and ask the user before building.",
     "parameters": {"type": "object", "properties": {"goal": {"type": "string"}}, "required": ["goal"]}},
]
PHASES = {
    "look_at_code": dict(tools=("list_files", "read_file", "search", "run_tests", "package_info", "use_skill"), budget="explain_max_steps",
                         note="[CodeMitra: look phase. Find what answers the question: search for a name or list_files, "
                              "read only the part you need, run_tests if the question is whether tests pass. Then "
                              "answer clearly (Markdown), citing each point as path:line with the file path "
                              "(for example snake/game.py:40). Asked for ideas: 3-5 options, each tied to the code it "
                              "would change (path:line). Never state a number you did not check. Change nothing.]"),
    # E-102: "pull information on self improving coding agents" was answered from memory: no phase had the web
    # E-271: entering this phase runs the first web_search in code (ChatSession._search_first), so the answer always
    # rests on a search; the note no longer asks the model to start one
    "look_up": dict(tools=("web_search", "fetch_url"), budget="explain_max_steps",
                    note="[CodeMitra: look-up phase. The first web search has run (its results are above). Open the "
                         "1-3 best results (fetch_url), or search again with other words if none fit, then answer "
                         "clearly (Markdown) with what you found and where (name or link for each point). Say "
                         "plainly when the search found nothing useful; never answer from memory as if searched.]"),
    "make_change": dict(tools=None, budget="chat_max_steps",
                        note="[CodeMitra: change phase. Read the file before you edit it, make small changes, run the "
                             "tests right after, fix what fails, stop when it works. A long new file (a document, "
                             "over ~60 lines): write_file the first ~60 lines, then append_file the rest, ~60 lines "
                             "per call, so no single step runs for minutes. Then tell the user in two or three lines "
                             "what you changed (path:line) and the test result.]"),
    "propose_plan": dict(tools=(), budget=None,
                         note="[CodeMitra: plan phase. Write a short plan: the goal in one line, then 3-6 steps, each with "
                              "the files it touches and how it is checked. End by asking the user whether to build "
                              "it. Do not build anything yet.]"),
}
# D-078 1b (live 2026-11-12): "do a deep dive into web" got 1 search and 2 pages ("you are still missing some")
_DEEP = re.compile(r"\b(deep[ -]?dive|dig (deep|deeper)|go deeper|in[ -]depth|thorough(ly)?|comprehensive|"
                   r"proper research|research (it |this )?properly|all the sources|every source|everything you can)\b",
                   re.IGNORECASE)
DEEP_NOTE = ("[CodeMitra: deep look-up. The user asked you to dig deep. Search at least {searches} times with different "
             "words (search each name or project on its own, then the topic with other words), open the {pages}-5 "
             "best results (fetch_url), then answer clearly (Markdown) with what you found and where (link for each "
             "point), and say what you could not find. Say plainly when a search found nothing useful.]")


# E-118 (live 2026-11-12): "can you do a deep dive on the model once again" got "Would you like me to search?"
_WEB_ASK = re.compile(r"\b(search (the )?(web|internet|online)|web ?search|look (it )?up online|on the (web|internet)|"
                      r"in (the )?web|google it)\b", re.IGNORECASE)
DECIDE_SEARCH_NOTE = ("[CodeMitra: the user asked you to search or dig deep: do it now (look_up, or look_at_code if it is "
                      "about this project's files); do not ask whether to search.]")


def is_deep(message: str) -> bool:
    """The user asked for a deep dive (more searches and pages, a bigger budget)."""
    return bool(_DEEP.search(message or ""))


EMPTY_ANSWER_NOTE = ("[CodeMitra: you have not said anything to the user. Tell them now, in a few plain sentences, what "
                     "you found or changed. Do not call tools.]")

ONE_LAST_STEP_NOTE = ("[CodeMitra: this is your last step. Answer the user now from what you have; say what you could not "
                      "finish or check. Do not call tools.]")

# D-068 step 1: the one-call reply path (small talk, writing, general questions): no tools, thinking off
REPLY_NOTES = {
    "chat": "This is small talk. Reply in one or two friendly sentences. If it is the start of the conversation and "
            "the 'where we stopped' brief above has something, add one short line on it. Do not call tools.",
    "writing": "This is a writing task (a mail, message, summary, rewrite or translation). You are drafting it FOR "
               "the user, as the user: write in their voice and tone from their notes, and never sign as CodeMitra. "
               "For a mail: a 'Subject:' line, then the body, then the user's mail signature copied exactly from "
               "their notes (no signature in the notes: end with [your name]). Use only facts the user gave or that "
               "are in this conversation: do not add claims, offers, numbers or advice they did not mention; write "
               "[placeholder] for anything missing. Output only the text itself: no preamble, no notes after it. "
               "Do not call tools.",
    "general": "This is a general question or everyday task, not about the project's files. Answer directly and "
               "briefly, with a short list or example when it helps. Do not call tools.",
}

# D-068 step 2: questions about the project's code: read only, a small budget, always an answer
EXPLAIN_TOOLS = ("list_files", "read_file", "search", "package_info")
EXPLAIN_NOTE = (
    "This is a question, review or brainstorm about the project. You may only look: list_files, search, read_file "
    "(read the part you need, not whole big files). You have {steps} steps. Find the right files first (search for "
    "a name, or list_files), read only what you need, then answer with path:line references. How or why: short and "
    "plain. Review or opinion: what is good, what is risky, what you would change, and why. Ideas: 3-5 options that "
    "fit this code, each with its cost and trade-off, then your pick; the user says which one to build. Do not change "
    "anything. Only if the question is too vague to start, ask at most 2 short questions instead of searching.")
LAST_STEP_NOTE = ("[CodeMitra: this is your last step. Answer the question now from what you have read, with path:line "
                  "references; say what you could not check. Do not call tools.]")
_CITE = re.compile(r"(?<![\w/.\\-])([\w./\\-]*[A-Za-z_][\w-]*\.[A-Za-z]\w*)(?![\w(])")
_LINE_REF = re.compile(r"\.[A-Za-z]\w*:\d+|\blines? \d+")


_SKIP_DIRS = {".git", ".codemitra", ".mitra", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}


def _project_files(root: Path, cap: int = 20_000) -> list[str]:
    import os
    out: list[str] = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in _SKIP_DIRS]
        rel = Path(d).relative_to(root).as_posix()
        out += [f if rel == "." else f"{rel}/{f}" for f in files]
        if len(out) >= cap:
            break
    return out


def cited_files(text: str, root: Path) -> list[str]:
    """Files an answer names (with or without :line) that exist in the workspace; a bare name matches anywhere."""
    # only a leading "./" goes: lstrip("./") also ate the dot of ".github/..." and ".env.example"
    names = [re.sub(r"^(\./)+", "", n.replace("\\", "/")) for n in _CITE.findall(text or "")]
    if not names:
        return []
    files: list[str] | None = None  # walked only when a name is not a path from the root
    out: list[str] = []
    for rel in names:
        if not set(Path(rel).parts) & (_SKIP_DIRS | {".."}) and (Path(root) / rel).is_file():
            hit = rel
        else:
            files = _project_files(root) if files is None else files
            hit = rel if rel in files else next((f for f in files if f.endswith("/" + rel)), None)
        if hit and hit not in out:
            out.append(hit)
    return out


READ_ONLY_TOOLS = {"list_files", "read_file", "search", "package_info", "web_search", "fetch_url",
                   "use_skill"}  # plan mode
CHANGE_TOOLS = ("edit_file", "write_file", "append_file")  # D-078 #2: after these, the tests run
# E-114: a phase may hand over to the next one in the same turn (looked first, then changes or plans)
PHASE_NEXT = {"look_at_code": ("make_change", "propose_plan"), "look_up": ("look_at_code", "make_change")}
MAX_PHASE_SWITCHES = 2
NO_TEST_EXT = (".md", ".txt", ".rst")                      # notes and docs: no test run after them

# E-100 (A/B 2026-11-11): with thinking off, mimo sometimes "thinks" anyway, invisibly, until the output cap (8,192
# tokens, ~6 minutes on the laptop) and answers nothing. A reply that shows nothing for this many chunks is stopped,
# the model is told to answer now, and it gets one more try.
RUNAWAY_HIDDEN_CHUNKS = 1500
RUNAWAY_NOTE = ("[CodeMitra: your last reply produced nothing visible for a long time and was stopped. Answer the user "
                "now, directly and briefly, or call one tool. No long reasoning.]")


class Runaway(Exception):
    """A model call that kept generating without any visible answer or tool call."""


def guard_runaway(chunks, limit: int = RUNAWAY_HIDDEN_CHUNKS):
    """Pass chunks through; raise Runaway (closing the stream, so Ollama stops) after `limit` chunks in a row that
    carry no visible text and no tool call. Only used when thinking is off: with thinking on, long reasoning is
    expected and shown."""
    hidden = 0
    try:
        for c in chunks:
            visible = str(getattr(c, "content", "") or "").strip() or getattr(c, "tool_call_chunks", None)
            hidden = 0 if visible else hidden + 1
            if hidden >= limit:
                raise Runaway(f"{limit} chunks with nothing visible")
            yield c
    finally:
        close = getattr(chunks, "close", None)
        if callable(close):
            close()

# Ollama parses Qwen3.5's tool calls (XML); a very long call that ends before it closes fails inside Ollama and comes
# back as an exception, not a reply (E-044). The model is told and tries again in smaller parts.
MAX_BAD_TOOL_CALLS = 2
BAD_TOOL_CALL_NOTE = (
    "[CodeMitra: your last tool call could not be read ({error}). It was probably too long and ended before it was "
    "closed. Nothing was run and nothing was written. Try again in smaller parts: write_file with the first ~100 "
    "lines, then append_file for the rest. Keep a report short, or write it to a file in parts the same way.]"
)


MAX_LEFT_BYTES = 200_000   # files bigger than this are not compared for corrections
MAX_DIFF_CHARS = 4_000
_PRIVATE = (".env", ".pem", ".key", "id_rsa", "credentials", "secrets")


def _rel(path: str, root: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(root.resolve())).replace("\\", "/")
    except ValueError:
        return str(path)


def _read_small(p: Path) -> str | None:
    """Text of a file CodeMitra may compare; None for missing, binary, big or private-looking files."""
    name = p.name.lower()
    if any(name == x or name.startswith(x) or name.endswith(x) for x in _PRIVATE):
        return None
    try:
        if not p.is_file() or p.stat().st_size > MAX_LEFT_BYTES:
            return None
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _short_diff(rel: str, old: str | None, new: str | None) -> tuple[str, int, int]:
    a, b = (old or "").splitlines(), (new or "").splitlines()
    lines = list(difflib.unified_diff(a, b, f"codemitra/{rel}", f"you/{rel}", lineterm="", n=2))
    added = sum(1 for x in lines if x.startswith("+") and not x.startswith("+++"))
    removed = sum(1 for x in lines if x.startswith("-") and not x.startswith("---"))
    text = "\n".join(lines)
    return (text[:MAX_DIFF_CHARS] + ("\n… (cut)" if len(text) > MAX_DIFF_CHARS else "")), added, removed


STUCK_STOP = "the fixes are not getting closer: the tests still fail"  # E-324

_BACK = re.compile(r"\b(continue|carry on|keep going|go on|resume|pick up where|(recent|last|previous|earlier) turns?|"
                   r"where (we|you|i) (left|stopped)|finish (it|that|this|them)|try again)\b", re.IGNORECASE)


_NEW_PROJECT = re.compile(r"\b(?:a|an|another|one more)\s+(?:brand\s+|completely\s+)?new\s+(?:project|repo)\b", re.I)
CLAIM_CHECK_S = 45  # E-327: the limit of the check of a "tests pass" claim


def refers_back(text: str) -> bool:
    """E-325: a short message that means the work before it ("go through the recent turns and continue"), not a task
    of its own: on its own it tells a planner nothing."""
    words = (text or "").split()
    return 0 < len(words) <= 20 and bool(_BACK.search(text)) and not re.search(r"[\w-]+\.[a-z]{1,5}\b|[`\"]", text)


def turn_outcome(res) -> str:
    """One label per turn for the dashboard and the training-data filter (D-041)."""
    if getattr(res, "plan_goal", ""):
        return "to_planner"  # Stage 2.1: the planner's own turn records what happened next
    if res.stopped:
        return "stopped_by_user" if "esc" in (res.stop_reason or "") else "stopped"
    if getattr(res, "empty", False):
        return "empty"  # audit B3 #1: a failed or empty model reply is an error, never a pass
    if res.tests_run:
        if res.last_test_ok and getattr(res, "uncovered", None):
            return "untested"  # E-186: the tests passed, but none of them covers a changed file
        return "tests_passed" if res.last_test_ok else "tests_failed"
    return "answered"


def is_connection_error(exc: BaseException) -> bool:
    """The connection to Ollama broke (restart, update, crash), not a model error (E-047)."""
    text = str(exc).lower()
    return (isinstance(exc, ConnectionError) or type(exc).__name__ in ("ConnectError", "RemoteProtocolError",
                                                                      "ReadError")
            or any(s in text for s in ("10054", "10061", "forcibly closed", "connection reset", "connection refused")))


class RemoteGone(Exception):
    """The remote GPU (Kaggle) stopped answering: switch to the laptop, write the report, stop (D-062 B3)."""


def is_remote_slow(exc: BaseException) -> bool:
    """Cloudflare's 524: the tunnel reached the remote, which sent nothing for 120 s. The remote is up; one call
    was too long before its first byte (E-126). Not a reason to end the Kaggle session."""
    text = str(exc).lower()
    return getattr(exc, "status_code", None) == 524 or "error 524" in text or "a timeout occurred" in text


SLOW_NOTE = ("[CodeMitra: your last step took too long and was cut off before it reached the user. Do the same work in "
             "smaller steps: write long files in parts (write_file with the first ~60 lines, then append_file the "
             "rest, ~60 lines per call), and edit one block at a time.]")
# E-141 (live 2026-11-17): a whole document written in ONE tool call sent nothing for 5 min on the laptop (Ollama sends
# a tool call only when it is complete; 9B partly on the CPU at 8.5 tokens/s) and the turn stopped as "Ollama stuck"
STALL_STOP = ("the model sent nothing for {min} min twice. Usually one step was too long for this machine (a whole file "
              "at once): ask for it in parts, e.g. \"write the first section, then add the rest\". If it happens on "
              "short replies too, Ollama may be stuck or out of memory: `/free`, or restart Ollama")


def is_remote_down(exc: BaseException) -> bool:
    """A remote that is gone: a lost connection, a tunnel that no longer resolves, or Cloudflare's 5xx pages."""
    if is_connection_error(exc):
        return True
    text = str(exc).lower()
    status = getattr(exc, "status_code", None)
    return status in (502, 503, 504, 530) or any(s in text for s in (
        "getaddrinfo", "name or service not known", "nodename nor servname", "trycloudflare", "error 1033",
        "connecterror", "timed out", "proxy: "))  # E-141: the Kaggle proxy lost Ollama


def wait_for_ollama(base_url: str | None = None, timeout_s: float = 90, poll_s: float = 3) -> bool:
    """True once Ollama answers again (within timeout_s)."""
    import urllib.request
    url = (base_url or "http://127.0.0.1:11434").rstrip("/").removesuffix("/v1") + "/api/version"
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen(url, timeout=3):
                return True
        except OSError:
            time.sleep(poll_s)
    return False


def is_tool_call_parse_error(exc: BaseException) -> bool:
    """Ollama's 'XML syntax error ...' / 'tool call parsing failed' (ollama.ResponseError) for a broken tool call."""
    text = str(exc)
    return type(exc).__name__ == "ResponseError" and ("XML syntax error" in text or "tool call" in text.lower())
MAX_STEPS = 40
OUTPUT_CAP = 3000  # characters of a tool's output on its record row; the rest goes to the trace (Stage 1.3)

EXTRA_SPECS = [
    {"name": "run_command", "description": "Run ONE command in the project folder (tests, git, pip). No pipes, "
                                           "redirects or cd; use python -m pytest.",
     "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}},
    {"name": "web_search", "description": "Search Wikipedia, Hugging Face, GitHub, arXiv and the Ollama library. "
                                          "Short queries.",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "fetch_url", "description": "Read a web page (Hugging Face and GitHub pages give their README).",
     "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "use_skill", "description": "Open a listed skill.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "run_plan", "description": "Build a plan file task by task until each 'Done when' passes, "
                                        "then run all tests. Runs in the plan's folder.",
     "parameters": {"type": "object", "properties": {"plan_path": {"type": "string"}},
                    "required": ["plan_path"]}},
]


def repair_history(messages: list) -> int:
    """After an interrupted turn: give every tool call a result, so the next model call is valid. Returns how many."""
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    added = 0
    i = 0
    while i < len(messages):
        m = messages[i]
        if isinstance(m, AIMessage) and m.tool_calls:
            j = i + 1
            while j < len(messages) and isinstance(messages[j], ToolMessage):
                j += 1  # add missing results after the ones that exist, in call order
            for tc in m.tool_calls:
                if tc.get("id") not in answered:
                    messages.insert(j, ToolMessage(content="✗ Not run: the turn was interrupted.", tool_call_id=tc["id"]))
                    answered.add(tc.get("id"))
                    added += 1
                    j += 1
        i += 1
    return added


def tool_specs(mode: str) -> list[dict]:
    specs = [s for s in T.TOOL_SPECS if s["name"] != "finish"] + EXTRA_SPECS
    if mode in ("plan", "read-only"):
        specs = [s for s in specs if s["name"] in READ_ONLY_TOOLS]
    return specs


def diff_text(rel: str, old: str | None, new: str, max_lines: int = 80) -> str:
    lines = list(difflib.unified_diff((old or "").splitlines(), new.splitlines(),
                                      fromfile=f"a/{rel}", tofile=f"b/{rel}", lineterm=""))
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"… {len(lines) - max_lines} more diff lines"]
    return "\n".join(lines) if lines else "(no change)"


def _no_activity(label: str):
    import contextlib
    return contextlib.nullcontext()


@dataclass
class Hooks:
    """What the chat needs from the terminal (main.py provides these)."""
    stream: Callable                      # (chunks, step=n) -> ui.StreamResult-like (text, message, stopped, printed)
    show: Callable[[str, dict, str, bool], None]  # (tool, args, output, ok)
    confirm: Callable[[str, str, str], bool]      # (title, detail, question) -> approved
    run_shell: Callable[[str], tuple[str, bool]]  # command -> (output for the model, ok)
    web_search: Callable[[str], str]
    fetch_url: Callable[[str], str]
    on_plan_event: Callable | None = None  # core loop events while run_plan works
    use_skill: Callable[[str], str] | None = None  # (name) -> the skill's SKILL.md text or a ✗ (E-134)
    # v0.9.0 F-2: (request, phase) -> (skill names, their text for this turn's note); None = no skills loaded
    skill_note: Callable[[str, str], tuple[list[str], str]] | None = None
    # (rel, old text or None, new text) -> "yes" | "all" | "no: <reason>"; None = use `confirm` with a plain diff
    confirm_write: Callable[[str, str | None, str], str] | None = None
    confirm_delete: Callable[[object], str] | None = None  # D-121: (deletes.Ask) -> "yes" | "no: <why>"; None = `confirm`
    working: Callable[[str], object] = _no_activity  # (label) -> context manager shown while a tool runs
    # Stage 2.1: the real planner (runnable plan, Go / Change / Save, then the step runner) is there; a propose_plan
    # decide hands the request to it (TurnResult.plan_goal) instead of writing a plan as chat text
    planner: bool = False


@dataclass
class TurnResult:
    text: str = ""
    steps: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    ctx_used: int = 0
    stopped: bool = False
    stop_reason: str = ""
    journal: list = field(default_factory=list)
    tests_run: int = 0
    last_test_ok: bool | None = None
    last_test_summary: str = ""
    remote_gone: bool = False  # the remote GPU stopped mid-turn (D-062 B3)
    first_s: float | None = None  # time to the first answer word or tool call of the turn (D-068)
    unverified: list = field(default_factory=list)  # E-110: claims no tool result of the turn backs (verdict false)
    recalled: str = ""  # E-226: one line for claims from an earlier session's summary, not checked again now
    switch_to: str = ""  # E-114: the phase a phase handed over to (look -> change / plan)
    give_up: str = ""    # E-324: why the turn has to stop now (its fixes make no progress)
    plan_goal: str = ""  # Stage 2.1: the request goes to the real planner and step runner (main runs it)
    uncovered: list = field(default_factory=list)  # E-186: changed code files no test names (passed = unchecked)
    empty: bool = False  # audit B3 #1: the turn ended on an empty model reply (after the one nudge)


def _merged(first: TurnResult, then: TurnResult) -> TurnResult:
    """E-114: one turn that worked in two phases: counts add up, the answer and test state are the last phase's."""
    then.steps += first.steps
    then.tokens_in += first.tokens_in
    then.tokens_out += first.tokens_out
    then.tests_run += first.tests_run
    if then.last_test_ok is None:
        then.last_test_ok, then.last_test_summary = first.last_test_ok, first.last_test_summary
    then.first_s = first.first_s if first.first_s is not None else then.first_s
    return then


class ChatSession:
    def __init__(self, *, workspace: str | Path, llm, hooks: Hooks, mode: str = "approve", num_ctx: int = 131072,
                 harness=None, traces: bool = True):
        self.llm, self.hooks, self.mode, self.num_ctx = llm, hooks, mode, num_ctx
        self.harness = harness if harness is not None else H.load()
        self.ws = T.Workspace(Path(workspace), read_only=())  # in the chat the user may ask for test edits
        self.read_outside = True  # must-have 12; off for score runs (nobody to ask)
        # I-41: .codemitra/memory.md kept after work turns (the terminal chat turns it on; tests and score runs
        # leave it off). memory_llm: () -> the model for the one short "Where we are" call
        self.keep_memory, self.memory_llm = False, None
        self.check_claims = False  # E-327: run the tests when an answer says they pass unchecked (the chat: on)
        self.ws.before_read_outside = self._before_read_outside  # must-have 12 (every path, explain included)
        self.ws.before_delete = self._before_delete  # D-121: in every mode, in the chat and in its builds
        self.ws.spill_dir = self.ws.root / ".codemitra" / "output"
        # every step of every turn, scrubbed, one file per day: follow a session live, replay it later (D-022)
        self.rec = core_loop.Recorder(self.ws.root / ".codemitra" / "runs" / f"chat-{time.strftime('%Y%m%d')}.jsonl",
                                      traces=traces)  # + full model calls for the fine-tune (D-041)
        import uuid
        self.session_id = uuid.uuid4().hex[:12]  # Stage 1.2: on every row and call of this session
        self.rec.ctx["session_id"] = self.session_id
        from app.core import runlog  # D-111 W1: the backend on every row; old project logs pruned (central copy kept)
        self.rec.ctx["backend"] = runlog.backend_name()
        try:
            runlog.ignore_private(self.ws.root)
            runlog.prune(self.ws.root / ".codemitra" / "runs")
        except Exception:
            pass
        self.work = {"spec": "", "feature": "", "task_id": ""}  # Stage 1.2: what the turn belongs to (filled in Stage 2)
        self._used = {"skills": [], "lessons": []}  # Stage 1.6, per turn
        self._gate_done: set = set()  # Stage 2.4, per turn (reset at turn start)
        self._open_fails: dict = {}  # E-356: this turn's failed test runs nothing has cleared
        self._just_asks = False
        self._delete_pending: list[str] = []  # D-121: the names that fit "delete ...", until you say which
        self._turn_args: list = []
        self.last_evidence = ""
        self._snap_cache: dict = {}   # Stage 1.4: file hashes by (size, mtime), so a snapshot rereads only changes
        self._last_end_wall = 0.0     # Stage 1.7: when the last turn ended (your time = the gap to the next start)
        self._session_changed: set[str] = set()  # Stage 1.5: files changed by any turn of this session
        self._session_tests_ok = False           # the session's last test run passed and nothing changed since
        self.turn_no = 0
        self.backend_kind = "laptop"  # laptop | remote: a remote that drops raises RemoteGone (D-062)
        self.gen_tps: float | None = None  # E-141: this machine's measured writing speed (tokens/s), last call
        self.stall_s = STREAM_STALL_S      # E-141: how long a laptop call may send nothing, from that speed
        self.turn_log: list[dict] = []  # {no, user, outcome, files}: the facts for the Kaggle-ended report
        self._plans_run: dict = {}  # (plan path, text hash) -> result, reset every turn (E-050)
        self._last_user = ""  # start of the last turn's message, named when you mark it (E-052)
        self.last_night: dict | None = None  # a /run started after the last turn: /good /bad judge it (E-052)
        self.approve_all = False  # "yes to all" for the rest of this turn
        self._left: dict[str, str | None] = {}  # file -> content CodeMitra left at the end of a turn (corrections, item 0)
        # role routing (D-049..D-051): which tools and MCP servers this role may use; None = all
        self.noticed: list[str] = []  # your corrections found at the start of the last turn (shown once)
        self.role = "chat"
        self.allowed_tools: tuple[str, ...] | None = None
        # D-068 step 0: what the coach needs to see per turn; main sets these before each turn
        self.request_kind = ""      # how the request was sorted (intent.classify, or /plan /do)
        self.path = "loop"          # which path ran it: loop | plan_first | resume_brief (more in later steps)
        self.thinking: bool | None = None  # the model's thinking setting for this role (None = model default)
        self._prev_user_full = ""   # the last request in full, to notice when you ask the same thing again
        self._handed_off = ""       # E-215: the request this turn handed to the planner (its turn is not a new ask)
        self._held_write = False    # E-338: a file the model wrote was refused by a read-only step, not saved since
        self._doc_direct = False    # E-339: this turn writes a document: the chat does it, no plan
        self.pinned = False         # D-115: /project picked the focus
        self._several = (-1e9, False)
        self.focus = ""             # E-126: the project folder this conversation works on (several in one folder)
        self._last_answer_text = ""  # D-079: the last answer and whether it worked on files, for the next verdict
        self._last_did_work = False
        self.answer_on_last_step = False  # D-068 step 2: the last step gets no tools, so a turn always ends answered
        self.last_step_note = LAST_STEP_NOTE  # what the model is told on that last step
        self.deciding = False       # D-071 phased: the first call offers only the phase switches (PHASE_SPECS)
        self.phase_request: dict | None = None  # {"name", "args", "id"} when the model chose a phase
        self.turn_tools: list[tuple[str, bool, str]] = []  # E-110: (name, ok, output) of this turn's tools
        self.deep: dict | None = None        # D-078 1b: a deep dive's progress (searches, pages) in this turn
        self.look_budget: int | None = None  # the step budget of the last phase
        self._test_fails, self._no_tests_said = 0, False  # D-078 #2: failing test runs after changes this turn
        self._best_fails, self._no_gain = None, 0  # E-324: the fewest failures so far; rounds since it got better
        self._last_arm = ""  # E-325: who did the last edit work, the chat ("direct") or the planner ("change")
        self._journal = None  # D-109 C2: this turn's debug journal, from its first failed round
        self._fail_first_done = False  # D-109 C4: the new tests were run on the old code this turn
        self._blocked_by_turn: dict[int, str] = {}  # D-109 C5: turn -> the failure it said it was blocked by
        self._last_auto: tuple[str, bool] | None = None    # the run after the last change, while nothing changed
        self.last_phase: str | None = None       # phased: the phase the last turn worked in (None = talk only)
        self.end_info: dict = {}    # extra fields for this turn's turn_end row (the explainer's budget, files cited)
        self.last_speed: float | None = None  # tokens/s of the last answer (Ollama's eval_count / eval_duration)
        self.best_speed: dict[str, float] = {}  # per machine this session: a much slower answer = spilled to CPU
        self.cancelled = False      # set from another thread (a score case that timed out): stop before the next
                                    # model call or tool, so an abandoned turn does not keep working in the background

    def apply_route(self, route: dict, llm=None, num_ctx: int | None = None, thinking: bool | None = None) -> None:
        """Switch role: model (if given), tools, thinking and read-only paths at once; recorded for the dashboard.
        `thinking` is the effective setting the model was built with (None = the model's default)."""
        self.role = route["role"]
        self.thinking = thinking
        self.allowed_tools = route.get("tools")
        self.ws.read_only = tuple(route.get("read_only") or ())
        if llm is not None:
            self.llm = llm
        if num_ctx:
            self.num_ctx = num_ctx
        self.rec.write("route", turn=self.turn_no, role=self.role, model=route.get("model"), source=route.get("source"),
                       tools=list(self.allowed_tools) if self.allowed_tools is not None else "all",
                       thinking=route.get("thinking"), read_only=list(self.ws.read_only), num_ctx=self.num_ctx)

    # ── what you think of CodeMitra's work (item 0: the strongest self-improvement signals) ────────────────────────
    def note_session(self, **info) -> None:
        """One row per chat session: model, context, memory fit, free RAM/VRAM, CodeMitra version."""
        from app.core import runinfo
        self.rec.write("session", code_version=runinfo.code_version(), workspace=str(self.ws.root),
                       **runinfo.machine(), **info)

    def label_turns(self, llm) -> int:
        """Must-have 9: at exit, the model labels the turns the rules left open (one call); returns how many it
        labelled. Each label is a signal row like the rules' own, marked source "model"."""
        try:
            labels, asked = SIG.model_labels(llm, self.rec.path)
        except ValueError as exc:  # unusable reply: recorded, and nothing is marked done (asked again next exit)
            self.rec.write("model_labels_failed", error=str(exc)[:300])
            return 0
        for lb in labels:
            self.signal(lb["signal"], of_turn=lb["turn"], why=lb["why"], auto=True, source="model", author="mitra")
        if asked:
            self.rec.write("model_labels", turns=asked, labelled=len(labels))
        return len(labels)

    def rate_session(self, stars: int) -> None:
        """D-079: one keypress at exit, 1-5, for the whole session (D-078 phase 3's session rating)."""
        if 1 <= int(stars) <= 5:
            self.rec.write("session_rating", stars=int(stars), turns=self.turn_no, author="user")

    def feedback(self, verdict: str, note: str = "", via: str = "command") -> str:
        """`/good` / `/bad`: your verdict on the last thing CodeMitra did: a /run night started after the last turn, else
        the last turn (the last verdict given counts). The reply names what was marked (E-052)."""
        mark = "👍 good" if verdict == "good" else "👎 bad"
        tail = f": {note}" if note else ""
        if self.last_night:
            n = self.last_night
            self.rec.write("feedback", of_turn=None, of_night=n.get("plan", ""), night_started=n.get("started"),
                           verdict=verdict, note=note[:1000], author="user")
            return f"Night run {Path(n.get('plan', '')).name} marked {mark}{tail}"
        if not self.turn_no:
            return "No turn yet to mark."
        self.rec.write("feedback", of_turn=self.turn_no, verdict=verdict, note=note[:1000], author="user", via=via)
        said = f' ("{self._last_user}")' if self._last_user else ""
        return f"Turn {self.turn_no}{said} marked {mark}{tail}"

    def signal(self, name: str, of_turn: int | None = None, **info) -> None:
        """A quiet sign of what you thought of a turn (D-068): rephrase, interrupt, undo, copy."""
        if name not in SIG.SIGNALS:
            raise ValueError(f"unknown signal {name!r}")
        of = self.turn_no if of_turn is None else of_turn
        if not of:
            return
        self.rec.write("signal", of_turn=of, signal=name, **{"author": "user", **info})  # the model's own labels: "mitra"

    def _start_row(self, user: str) -> dict:
        """The turn_start fields every path shares (D-068 step 0 adds kind, path, backend, thinking, notes).
        Stage 1 also starts the turn's facts here: the project's files (for replay and command-made changes), the
        time since the last turn ended (your time), the clocks for model and tool time, the used lists."""
        from app.core import runinfo
        self.rec.seen = []
        self._gate_done: set = set()  # Stage 2.4: the finish gate's checks already used this turn
        self._turn_args: list = []    # Stage 2.6: (tool, args) of every tool row this turn
        self.last_evidence = ""       # Stage 2.6: the evidence report of this turn (main shows it)
        self._turn_tools_s, self._model_s0 = 0.0, self.rec.model_s
        self._used = {"skills": [], "lessons": []}
        self._wait_s = round(time.time() - self._last_end_wall, 1) if self._last_end_wall else None
        self._start_files = TF.snapshot(self.ws.root, self._snap_cache)
        self._notes_version = SIG.notes_version(self.ws.root)
        return dict(turn=self.turn_no, mode=self.mode, user=str(user)[:2000], harness_version=self.harness.version,
                    model=str(getattr(self.llm, "model", "") or ""), num_ctx=self.num_ctx,
                    code_version=runinfo.code_version(), ram_free_gb=runinfo.ram_free_gb(), role=self.role,
                    request_kind=self.request_kind, path=self.path, backend=self.backend_kind,
                    thinking=self.thinking, notes_version=self._notes_version, files=self._start_files,
                    engine=core_loop.ENGINE, **self.work)  # D-086: which loop ran this turn

    def _end_facts(self, text: str, journal: list, *, last_test_ok: bool | None = None, stop_reason: str = "",
                   outcome: str = "", recalled: str = "") -> dict:
        """Stage 1.4-1.8, at turn end: a `change` row per changed file (tool writes with their diff, command-made
        changes by hash), a `claim` row (what the reply claimed, the evidence, a verdict), and the turn_end fields:
        model / tools / wait seconds, what was used, the mistake tags. Never raises: the record must not break a turn.
        The claims found are kept in `_last_found` (the screen shows the false ones). `recalled`: the earlier-session
        thread summaries this turn's model saw (E-226)."""
        self._last_found = []
        try:
            rows = TF.change_rows(journal, self.ws.root, getattr(self, "_start_files", None),
                                  TF.snapshot(self.ws.root, self._snap_cache))
            for r in rows:
                self.rec.write("change", turn=self.turn_no, **r)
            ran = [ok for n, ok, _ in self.turn_tools if n == "run_command"]
            earlier = {"changed": bool(self._session_changed), "tests_ok": self._session_tests_ok}
            found = grounding.claims(text, self.turn_tools, changed=bool(rows), earlier=earlier, recalled=recalled,
                                     documents=bool(rows) and all(r["rel"].lower().endswith(NO_TEST_EXT) for r in rows)) if text.strip() else []
            for s, _path in deletes.still_there(text, self.ws.root):  # D-121: the disk decides, in every phase
                found = [c for c in found if c["text"] != s[:300]] + [{"kind": "deleted", "text": s[:300],
                                                                       "verdict": "false"}]
            self._last_found = found
            tests_now = [ok for n, ok, _ in self.turn_tools if n == "run_tests"]
            if tests_now:  # the session's last test result, and whether anything changed after it
                # audit B3 #5: a change after the passing run (same turn) leaves the code unchecked
                self._session_tests_ok = bool(tests_now[-1]) and not grounding.stale_tests(self.turn_tools)
            elif rows:
                self._session_tests_ok = False
            self._session_changed |= {r["rel"] for r in rows}
            if rows:  # Stage 2.6: what changed, what ran, what is not checked, from the records (not the model)
                runs = [a for n, a in self._turn_args if n in ("run_tests", "run_command")]
                tools_run = [t for t in self.turn_tools if t[0] in ("run_tests", "run_command")]
                kinds = [n for n, _, _ in self.turn_tools]
                last_change = max((i for i, n in enumerate(kinds) if n in CHANGE_TOOLS), default=-1)
                last_run = max((i for i, n in enumerate(kinds) if n in ("run_tests", "run_command")), default=-1)
                self.last_evidence = EV.report(rows, tools_run, found, args_of=runs,
                                               has_tests=T.has_tests(self.ws.root),
                                               uncovered=T.uncovered(self.ws.root, [r["rel"] for r in rows
                                                                                   if r.get("via") != "command"
                                                                                   and not r.get("deleted")]),
                                               ran_after_last_change=last_run > last_change or last_change < 0)
                if self.last_evidence:
                    self.rec.write("evidence", turn=self.turn_no, text=self.last_evidence)
            verdict = grounding.verdict(found)
            if text.strip():
                tests = [ok for n, ok, _ in self.turn_tools if n == "run_tests"]
                self.rec.write("claim", turn=self.turn_no, claims=found, verdict=verdict,
                               evidence={"changed": [r["rel"] for r in rows], "tests_run": len(tests),
                                         "last_test_ok": tests[-1] if tests else None, "commands_run": len(ran),
                                         "last_command_ok": ran[-1] if ran else None})
            nv = getattr(self, "_notes_version", "none")
            lessons = ([f"notes:{nv}"] if nv and nv != "none" else []) + \
                ([f"harness:v{self.harness.version}"] if self.harness.version else [])
            used = {"skills": sorted(set(self._used["skills"]) | set(getattr(self, "_skills_given", set()))),
                    "lessons": lessons}
            asked = asks_change(self._prev_user_full) and self.request_kind != "question"
            tags = TF.mistake_tags(claims_verdict=verdict, asked_change=asked, did_work=bool(rows) or any(ran),
                                   last_test_ok=last_test_ok, tools=self.turn_tools, kinds=list(self.rec.seen),
                                   stop_reason=stop_reason, outcome=outcome)
            return dict(model_s=round(self.rec.model_s - getattr(self, "_model_s0", 0.0), 2),
                        tools_s=round(getattr(self, "_turn_tools_s", 0.0), 2), wait_s=getattr(self, "_wait_s", None),
                        used=used, tags=tags, changed_by_commands=[r["rel"] for r in rows if r["via"] == "command"])
        except Exception as exc:  # noqa: BLE001
            return {"facts_error": f"{type(exc).__name__}: {exc}"[:300]}
        finally:
            self._last_end_wall = time.time()

    def _new_turn(self, user: str) -> None:
        """Count a turn; if you asked the same thing again, the turn before gets a rephrase signal."""
        self.turn_no += 1
        self._turn_wall = time.time()  # D-104 B1: a file modified since then was changed in this turn
        self.ws.rules_given.clear()  # D-109 C1: each turn gets a project rule again when it touches its files
        handed, self._handed_off = self._handed_off, ""
        # E-215: the planner's turn for a request the chat just handed it is the same ask, not you asking again
        same_ask = bool(handed) and " ".join(handed.split()) == " ".join(str(user).split())
        rephrased = bool(not same_ask and self._prev_user_full
                         and SIG.is_rephrase(self._prev_user_full, str(user)))
        if rephrased:
            self.signal("rephrase", of_turn=self.turn_no - 1)
        elif self.turn_no > 1 and not same_ask:  # D-079: the next message is the verdict on the last answer, with no extra work
            said = SIG.implicit_label(self._last_answer_text, str(user), self._last_did_work)
            if said is None and is_go_ahead(str(user)) and offered_phase(self._last_answer_text):
                said = ("happy", "said yes to the offer")
            if said:
                self.signal(said[0], of_turn=self.turn_no - 1, why=said[1], auto=True)
        self._prev_user_full = str(user)
        named = self._named_project(str(user))
        if named and named != self.focus:  # "we are talking about neon chomp": the focus follows the user
            self.focus, self.pinned = named, False
            self.rec.write("focus", turn=self.turn_no, folder=named, by="user")
        elif self.focus and not named and _NEW_PROJECT.search(str(user)):  # E-332: the last project is not this one
            self.focus, self.pinned = "", False
            self.rec.write("focus", turn=self.turn_no, folder="", by="user")
        said = " ".join(str(user).split())
        self._last_user = said if len(said) <= 50 else said[:49] + "…"

    def _projects(self) -> list[str]:
        """The project folders of a workspace that holds several (E-126), [] when the root is one project."""
        if not T.is_multi_project(self.ws.root):
            return []
        try:
            return sorted(d.name for d in self.ws.root.iterdir() if d.is_dir() and not d.name.startswith((".", "_"))
                          and d.name not in T._TEST_SKIP and d.name not in T.SHARED_DIRS
                          and d.name not in ("mitra-home", "codemitra-home"))
        except OSError:
            return []

    def several_projects(self) -> bool:
        """For the status line, drawn twice a second: looked up at most every 10 seconds."""
        now = time.monotonic()
        if now - self._several[0] > 10:
            self._several = (now, T.is_multi_project(self.ws.root))
        return self._several[1]

    def work_on(self, folder: str) -> None:
        """`/project`: you picked it, so a file CodeMitra touches elsewhere does not move it; naming another does."""
        self.focus, self.pinned = folder, bool(folder)
        self.rec.write("focus", turn=self.turn_no, folder=folder, by="project")

    def _named_project(self, text: str) -> str:
        """The project folder the message names ("neon chomp", "neon_chomp/", "brick breaker"), or ''."""
        low = re.sub(r"[_\-/\\.]+", " ", (text or "").lower())
        hits = [d for d in self._projects() if re.search(r"\b" + re.escape(re.sub(r"[_\-.]+", " ", d.lower()))
                                                          + r"\b", low)]
        return hits[0] if len(hits) == 1 else ""

    def _touch_project(self, name: str, args: dict) -> None:
        """A file changed or read in a project folder makes that folder the focus (E-126)."""
        path = str(args.get("path") or "")
        if self.pinned or not path or name not in CHANGE_TOOLS + ("read_file", "make_dir"):
            return
        folder = T.project_dir(self.ws.root, path)
        if folder and folder != self.focus and (name != "read_file" or not self.focus):
            self.focus = folder
            self.rec.write("focus", turn=self.turn_no, folder=folder, by=name)
        elif folder and name in CHANGE_TOOLS:
            self.focus = folder

    def project_of(self, path: str) -> str:
        return T.project_dir(self.ws.root, str(path))

    def focus_note(self) -> str:
        """One line that keeps the model on the project being worked on, when the folder holds several."""
        others = [d for d in self._projects() if d != self.focus]
        if not self.focus or not others:
            return ""
        return (f"[CodeMitra: we are working on {self.focus}/ (the project changed or named last). Read and change "
                f"files there; {', '.join(o + '/' for o in others[:4])} are other projects: touch them only if the "
                "user names them.]")

    def _remember_asked(self, user: str) -> None:
        """I-41: "remember that I use uv" is saved by code, not left to the model."""
        if not self.keep_memory:
            return
        from app.core import project_memory as PM
        fact = PM.asked_to_remember(user)
        if fact:
            try:
                self.rec.write("remembered", turn=self.turn_no, fact=fact,
                               saved=PM.remember(self.ws.root, fact, "auto")[:200])
            except OSError:
                pass

    def _keep_memory(self, res: TurnResult, user: str, outcome: str, where: bool = True) -> None:
        """I-41: after a turn that changed files, the Files lines (from the record) and, with one short model call,
        "Where we are". Never breaks a turn."""
        if not (self.keep_memory and res.journal):
            return
        from app.core import project_memory as PM
        try:
            PM.record_files(self.ws.root, [e["path"] for e in res.journal], outcome)  # E-196: verdict per file
            if where and self.memory_llm is not None:
                llm = self.memory_llm() if self.backend_kind == "laptop" else self.llm
                with self.hooks.working("Updating project memory"):
                    ok = PM.update_where(self.ws.root, llm, user, res.text or "", self._turn_facts(res))
                self.rec.write("memory", turn=self.turn_no, where_updated=ok)
        except Exception as exc:  # noqa: BLE001
            self.rec.write("memory", turn=self.turn_no, error=f"{type(exc).__name__}: {exc}"[:300])

    def _turn_facts(self, res: TurnResult) -> str:
        """What this turn really did, from its tool results: files changed, refused changes, the last test run."""
        changed = sorted({Path(e["path"]).name for e in res.journal})
        refused = [n for n, ok, _ in self.turn_tools if not ok and n in CHANGE_TOOLS]
        tests = [(ok, out) for n, ok, out in self.turn_tools if n == "run_tests"]
        parts = [f"changed {', '.join(changed)}" if changed else "changed no files"]
        if refused:
            parts.append(f"{len(refused)} change(s) not made")
        if tests:
            parts.append("the last test run " + ("passed" if tests[-1][0] else
                                                 f"failed ({T.test_summary(tests[-1][1])[:80]})"))
        return "; ".join(parts)

    def note_request(self, user: str, kind: str, path: str, outcome: str, seconds: float = 0.0, **info) -> None:
        """A request handled outside the chat loop (resume brief, plan first) is still a numbered turn in the records,
        with its kind, path and outcome, so /good, /bad and the coach see it like any other (D-068)."""
        self.request_kind, self.path = kind, path
        self._new_turn(user)
        self.last_night = None
        self.rec.write("turn_start", **self._start_row(user))
        end = dict(turn=self.turn_no, steps=0, stopped=False, reason="", text="", tokens_in=0, tokens_out=0,
                   ctx_used=0, seconds=round(seconds, 1), outcome=outcome, changed=[])
        end.update(info)  # e.g. choice, rounds, steps_passed, or the planner error as `reason`
        end.update(self._end_facts(str(end.get("text") or ""), [], outcome=outcome))
        self.rec.write("turn_end", **end)
        self.request_kind, self.path = "", "loop"

    def night_started(self, plan: Path, started: float) -> None:
        """/run started a night: /good /bad judge it (E-052), and the files it may change are no longer watched for
        your corrections, since the night changes them, not you (E-057)."""
        self.last_night = {"plan": str(plan), "started": started}
        project = Path(plan).resolve().parent
        for path in list(self._left):
            if Path(path).resolve().is_relative_to(project):
                del self._left[path]

    def _remember_left(self, journal: list) -> None:
        for entry in journal:
            path = entry.get("path")
            if not path:
                continue
            self._left[path] = _read_small(Path(path))

    def _check_corrections(self, of_turn: int) -> int:
        """Files CodeMitra changed that differ now from what it left: you corrected them. Recorded with a short diff."""
        found = 0
        for path, left in list(self._left.items()):
            now = _read_small(Path(path))
            if now == left:
                continue
            found += 1
            rel = _rel(path, self.ws.root)
            if now is None and Path(path).exists():
                diff, added, removed = "(binary, too big or private: no diff kept)", 0, 0
            else:
                diff, added, removed = _short_diff(rel, left, now)
            self.noticed.append(rel)
            self.rec.write("user_edit", of_turn=of_turn, path=rel, deleted=not Path(path).exists(),
                           added=added, removed=removed, diff=diff, author="user")
            self._left[path] = now
        return found

    def _before_read_outside(self, path: str) -> bool:
        """Must-have 12: a file outside the project is read only after the user says yes, in every mode (auto too);
        once per folder per session. Recorded either way."""
        if not getattr(self, "read_outside", True):
            return False
        ok = bool(self.hooks.confirm(f"Read outside the project: {path}",
                                     "CodeMitra only reads it (never changes it); yes covers the files directly in "
                                     "this folder for the rest of the session (not its subfolders; in your home "
                                     "folder or a drive root, only this file).", f"Let CodeMitra read {path}?"))
        self.rec.write("outside_read", turn=self.turn_no, path=path, allowed=ok, author="user")
        return ok

    def _before_delete(self, ask) -> str:
        """D-121: a delete is always asked, also in auto mode and after "yes to all"."""
        if self.mode in ("plan", "read-only"):
            return "no: This mode only reads."
        if self.hooks.confirm_delete is not None:
            answer = self.hooks.confirm_delete(ask) or "no"
        else:
            title = f"Run {ask.what}" if ask.kind == "script" else f"Delete {ask.what}"
            answer = "yes" if self.hooks.confirm(title, "\n".join(ask.detail()), ask.question()) is True else "no"
        self.rec.write("approval", turn=self.turn_no, what="delete", path=ask.what, how=ask.kind, files=ask.files,
                       used_by=ask.used_by[:8], similar=ask.similar[:5], lines=ask.lines[:5], answer=answer[:200])
        if answer != "yes":
            self.rec.write("declined", turn=self.turn_no, tool="delete_file" if ask.kind != "script" else "run_script",
                           path=ask.what, reason=answer[3:].strip()[:200], author="user")
        return answer

    # approval for edits in ask mode
    def _before_write(self, rel: str, old: str | None, new: str) -> None:
        if self.mode != "approve" or self.approve_all:
            return
        if self.hooks.confirm_write is not None:
            answer = self.hooks.confirm_write(rel, old, new)
            if answer == "all":
                self.approve_all = True
                return
            if answer == "yes":
                return
            reason = answer.split(":", 1)[1].strip() if ":" in answer else ""
            self.rec.write("declined", turn=self.turn_no, tool="edit", path=rel, reason=reason[:500], author="user")
            raise T.ToolError(f"The user declined the change to {rel}."
                              + (f" Their reason: {reason}" if reason else " Ask what they want instead."))
        title = f"{'Edit' if old is not None else 'Create'} {rel}"
        if not self.hooks.confirm(title, diff_text(rel, old, new), f"{title}?"):
            self.rec.write("declined", turn=self.turn_no, tool="edit", path=rel, reason="", author="user")
            raise T.ToolError(f"The user declined the change to {rel}. Ask what they want instead.")

    def _run(self, name: str, args: dict, plan_runner) -> tuple[str, bool]:
        """Run one tool, timed (Stage 1.3): its seconds go on its record row and into the turn's tool time."""
        t = time.monotonic()
        try:
            return self._run_tool(name, args, plan_runner)
        finally:
            self._last_tool_s = round(time.monotonic() - t, 3)
            self._turn_tools_s = getattr(self, "_turn_tools_s", 0.0) + self._last_tool_s

    def _tool_row(self, step: int, name: str, args: dict, ok: bool, out: str, **extra) -> None:
        """Stage 1.3: the record row of one tool call: its time, its output (the full text goes to the trace when the
        row keeps only the first OUTPUT_CAP characters), and for MCP the server and tool."""
        row = dict(turn=self.turn_no, step=step, name=name, args=args, ok=ok, output=out[:OUTPUT_CAP],
                   output_chars=len(out), seconds=getattr(self, "_last_tool_s", 0.0), **extra)
        if name == "use_skill" and ok:
            self._used["skills"].append(str(args.get("name") or ""))
        if len(out) > OUTPUT_CAP:
            self.rec.tool_output(out, turn=self.turn_no, step=step, name=name)
        self.rec.write("tool", **row)
        self._turn_args.append((name, dict(args or {})))  # Stage 2.6: what ran, for the evidence report

    def _run_tool(self, name: str, args: dict, plan_runner) -> tuple[str, bool]:
        if self.mode in ("plan", "read-only") and name not in READ_ONLY_TOOLS:
            return f"✗ {name} is not available in plan mode (read-only). Describe the change instead.", False
        if self.allowed_tools is not None and name not in self.allowed_tools:  # the role's promise, enforced (E-055)
            self._held_write = self._held_write or name in CHANGE_TOOLS  # E-338: written, not saved
            if self.path == "phased" and self.last_phase:  # E-126: a phase, not a limit of CodeMitra or the "interface"
                nxt = " or ".join(PHASE_NEXT.get(self.last_phase, ())) or "a different phase"
                return (f"✗ {name} is not part of this {self.last_phase.replace('_', ' ')} step. If the user asked "
                        f"for it, call {nxt} to switch; never tell the user you cannot change files. "
                        f"Available now: {', '.join(self.allowed_tools) or 'none'}."), False
            return (f"✗ {name} is not available to the {self.role} role. "
                    f"Available: {', '.join(self.allowed_tools) or 'none'}."), False
        try:
            if name == "run_command" and deletes.is_delete_command(str(args.get("command", ""))):
                return deletes.USE_TOOL, False  # E-363: `rm` was refused with no way left to delete
            if name == "run_command":
                script = deletes.script_of(str(args.get("command", "")), self.ws.root)
                if script is not None:  # E-349: also when `python` is trusted or the mode is auto
                    try:
                        deletes.check_script(self.ws, script)
                    except T.ToolError as exc:
                        return f"✗ {exc}", False
                # D-104 B4: a backup first, so /undo can take back the files the command changes
                out, ok = shell_backup.run_with_backup(self.ws, str(args.get("command", "")), self.hooks.run_shell)
                if not ok:
                    out += T.crash_hint(out)  # where it crashed and what to do next (E4)
                if "user declined" in out:
                    self.rec.write("declined", turn=self.turn_no, tool="run_command",
                                   command=str(args.get("command", ""))[:500], reason="", author="user")
                return out, ok
            if name == "web_search":
                with self.hooks.working(f"Searching: {str(args.get('query', ''))[:50]}"):
                    out = self.hooks.web_search(str(args.get("query", "")))
                return out, not out.startswith("✗")
            if name == "fetch_url":
                with self.hooks.working(f"Reading {str(args.get('url', ''))[:60]}"):
                    out = self.hooks.fetch_url(str(args.get("url", "")))
                return out, not out.startswith("✗")
            if name == "use_skill":
                if self.hooks.use_skill is None:
                    return "✗ No skills here.", False
                out = self.hooks.use_skill(str(args.get("name", "")))
                return out, not out.startswith("✗")
            if name == "run_plan":
                return plan_runner(str(args.get("plan_path", "plan.md")))  # never the model's test command (E-050)
        except Exception as exc:
            return f"✗ {name} failed: {type(exc).__name__}: {exc}", False
        label = {"run_tests": "Running tests"}.get(name)
        if label:
            with self.hooks.working(label):
                out, run = core_loop.run_tool(self.ws, name, args)
        else:
            out, run = core_loop.run_tool(self.ws, name, args)
        ok = run.passed if run is not None else not out.startswith("✗")
        return out, ok

    def _run_plan(self, plan_path: str, test_command: str = "python -m pytest -q") -> tuple[str, bool]:
        """E-050: the same check as /run, run inside the plan's folder (its git, its paths), the project's test
        command (never the model's), and one run per unchanged plan per turn."""
        from app.core import plans
        path = self.ws.path(plan_path)
        if not path.is_file():
            return f"✗ No plan file at {plan_path}.", False
        text = path.read_text(encoding="utf-8")
        folder = path.resolve().parent
        _, problem = plans.check_text(text, folder.name)
        if problem:
            return (f"✗ {plan_path} cannot run: {problem} Fix the plan first (format: `### T1: title`, `- Files:`, "
                    "`- Do:`, `- Done when: `<test command>` passes`, `- Needs: T1` or -)."), False
        key = (str(path.resolve()), hash(text))
        if key in self._plans_run:
            return (f"✗ {plan_path} already ran in this turn and has not changed since ({self._plans_run[key]}). "
                    "Running it again gives the same result: tell the user what failed, or change the plan or the "
                    "code first."), False
        _, tasks = core_loop.parse_plan(text)
        if self.mode == "approve" and not self.hooks.confirm(
                f"Run plan {self.ws.rel(path)}", "\n".join(f"{t.id}: {t.title}" for t in tasks),
                f"Build {len(tasks)} tasks in {folder}? CodeMitra edits files without asking during the run."):
            return "✗ The user declined to run the plan.", False
        if self.ws.journal is None:
            self.ws.journal = []
        # the same journal (absolute paths): /undo and the corrections check see the plan's changes too (E-064)
        ws = self.ws if folder == self.ws.root else T.Workspace(folder, read_only=self.ws.read_only,
                                                                  spill_dir=self.ws.spill_dir, journal=self.ws.journal,
                                                                  before_delete=self.ws.before_delete)
        saved_hook, ws.before_write = ws.before_write, None
        try:
            with self.hooks.working("Building the plan"):
                out = core_loop.run_plan(text, ws, self.llm,
                                         full_test_command=test_command, on_event=self.hooks.on_plan_event,
                                         record_dir=ws.root / ".codemitra" / "runs" / "plan", num_ctx=self.num_ctx,
                                         harness=self.harness)
        finally:
            ws.before_write = saved_hook
        self._plans_run[key] = f"{out['passed_tasks']}/{out['total_tasks']} tasks passed"
        lines =[f"Plan: {out['passed_tasks']}/{out['total_tasks']} tasks passed; all tests: {out['final_tests']}"]
        for tid, res in out["tasks"].items():
            lines.append(f"- {tid}: {res['status']} ({res['tests']}) {res['summary'][:120]}")
        return "\n".join(lines), out["final_tests_passed"]

    def reply(self, messages: list, kind: str, llm, notes: str = "") -> TurnResult:
        """The one-call path (D-068 step 1): `llm` is the same model with thinking off; no tools; your notes and a
        short instruction for the kind of request go in just before your message. Recorded as path "reply"."""
        saved = (self.llm, self.allowed_tools, self.request_kind, self.path, self.thinking)
        note = REPLY_NOTES.get(kind, REPLY_NOTES["general"])
        call = list(messages[:-1]) + [SystemMessage(content=(notes + "\n\n" if notes else "") + note), messages[-1]]
        self.llm, self.allowed_tools, self.request_kind, self.path, self.thinking = llm, (), kind, "reply", False
        try:
            res = self.turn(call, max_steps=1)
        finally:
            self.llm, self.allowed_tools, self.request_kind, self.path, self.thinking = saved
        tail = call[len(messages) + 1:]  # after your message: the answer, then maybe the claim note (E-126)
        answers = [i for i, m in enumerate(tail) if isinstance(m, AIMessage)]
        if answers:  # the history keeps your message and the answer, not the instruction (audit #5: also with a note)
            messages.append(tail[answers[-1]])
            messages.extend(m for m in tail[answers[-1] + 1:]
                            if isinstance(m, HumanMessage) and m.content.startswith(CLAIM_NOTE[:30]))
        return res

    def phased(self, messages: list, notes: str = "", talk_llm=None, talk_ctx: int = 0) -> TurnResult:
        """D-071 phased: decide first (talk in text, or pick look / change / plan with no real tools), then act in that
        phase with only its tools, its note and its budget, all inside one turn. Recorded as path "phased".
        D-074: `talk_llm` (the laptop model, context `talk_ctx`) takes the decide call while the work runs on the
        remote; the caller passes it only when the whole conversation fits the laptop's context."""
        saved = (self.path, self.answer_on_last_step, self.last_step_note, self.allowed_tools)
        note = SystemMessage(content=notes) if notes else None
        if note is not None:
            messages.insert(len(messages) - 1, note)
        self.path, self.phase_request = "phased", None
        self.last_phase = None  # the phase this turn worked in; None = it only talked (Kaggle starts on work only)
        self._talk = (talk_llm, talk_ctx) if talk_llm is not None else None
        try:
            return self.turn(messages, body=self._phased_body)
        finally:
            self.path, self.answer_on_last_step, self.last_step_note, self.allowed_tools = saved
            self.deciding, self.phase_request, self._talk = False, None, None
            messages[:] = [m for m in messages if m is not note and not (isinstance(m, HumanMessage) and m.content in (
                ONE_LAST_STEP_NOTE, LAST_STEP_NOTE, EMPTY_ANSWER_NOTE))]

    def _phased_body(self, messages: list, res: TurnResult, max_steps: int) -> TurnResult:
        self.deciding = True
        # E-101: the small-talk and ask-back rules sit in the system prompt, far from the message; a 9B forgot them
        # (B2, B3 in the A/B). The reminder goes next to the message for the decide call only.
        asks_search = is_deep(self._prev_user_full) or bool(_WEB_ASK.search(self._prev_user_full or ""))
        at = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        user = str(messages[at].content)
        before = _last_answer(messages, at)
        offered = offered_phase(before)
        go_note = ""
        self._doc_direct = is_document(self._prev_user_full or user)
        self._just_asks = only_a_question(self._prev_user_full or user) and bool(
            _LOOK_FIRST.search(self._prev_user_full or user)) or bool(
            _TELL_ME.search(self._prev_user_full or user) and not _THEN_DO.search(self._prev_user_full or user))
        gone, targets = self._delete_targets(self._prev_user_full or user, before)
        if self.hooks.planner and not gone and self.request_kind == "big" and not (offered and is_go_ahead(user)) \
                and not self._doc_direct:
            # E-150 (Stage 2.1 live check, qwen3.5 9B): for "add PDF export with a download button and tests" and
            # "build a pac-man game with tests" the decide picked look_at_code, never propose_plan, and both ran as
            # one long turn (8-9 min, false done / failing tests). The rules sorted both as "big": that decides
            res.plan_goal = user
            self._handed_off = str(user)
            self.deciding = False
            self.rec.write("phase", turn=self.turn_no, step=0, name="propose_plan", to_planner=True, by="kind")
            return res
        if gone:  # D-121: what to do is known: no decide call that only says "I'll delete it"
            self.deciding = False
            self.phase_request = {"name": "make_change", "args": {"what": user[:300]}, "id": None}
            self.rec.write("phase", turn=self.turn_no, step=0, name="make_change", args={"delete": gone}, by="delete")
        elif offered and is_go_ahead(user):  # E-125: a yes to work CodeMitra offered starts it, no decide call
            self.deciding = False
            name, offer = offered
            self._doc_direct = is_document(offer)
            self.phase_request = {"name": name, "args": {"what": offer}, "id": None}
            self.rec.write("phase", turn=self.turn_no, step=0, name=name, args={"what": offer}, go_ahead=True)
            go_note = GO_NOTE.format(offer=offer[:300])
        else:
            res = self._decide(messages, res, at, asks_search)
            if not self.phase_request and repeats(res.text, before):  # E-125: the same answer again
                # one more decide call that is told what the user answered (a "maybe tomorrow" must not start work)
                self.rec.write("repeat", turn=self.turn_no, offered=offered[0] if offered else "")
                note = HumanMessage(content=REPEAT_NOTE.format(user=user[:300]))
                messages.append(note)
                try:
                    res = self._decide(messages, res, len(messages) - 1, asks_search, retry=True)
                finally:
                    messages[:] = [m for m in messages if m is not note]
        said = self._prev_user_full or user or ""
        if (not self.phase_request and not text_phase(res.text) and self._doc_direct and asks_change(said) and "?" not in said
                and not asks_only(said) and not _WH_QUESTION.search(said)
                and ("?" not in (res.text or "")[-200:] or (offered_phase(res.text) or ("",))[0] == "make_change")):
            # E-342 (replay 2026-12-24): "complete the PRD" was answered with "I'll take my time ... I'll begin now." and
            # the turn ended. What to do is known, so it is done, however the talk was worded, also "Shall I begin?" (you
            # asked for it already); a real question to you waits
            self.phase_request = {"name": "make_change", "args": {"what": said[:300]}, "id": "document"}
            self.rec.write("phase", turn=self.turn_no, step=res.steps, name="make_change", args={}, document=True)
        if not self.phase_request and promises_action(res.text) and not asks_only(self._prev_user_full):
            # E-133 (practice 2026-11-15, mbpp/68 and spider/network_1/899): the decide call answered "I'll create
            # query.sql with the query now" in text, picked no phase, and the turn ended with no file written
            self.rec.write("promise", turn=self.turn_no, step=res.steps, text=(res.text or "")[-300:])
            note = HumanMessage(content=PROMISE_NOTE.format(said=promised(res.text)[:200]))
            messages.append(note)
            try:
                res = self._decide(messages, res, len(messages) - 1, asks_search, retry=True)
            finally:
                messages[:] = [m for m in messages if m is not note]
        if not self.phase_request and text_phase(res.text):
            phase_name, what = text_phase(res.text)
            self.phase_request = {"name": phase_name, "args": {"what": what}, "id": "text-phase"}
            self.rec.write("phase", turn=self.turn_no, step=res.steps, name=phase_name, args={"what": what},
                           from_text=True)
        if not self.phase_request and says_cannot(res.text) and (
                self._held_write or asks_change(self._prev_user_full or user)):
            # E-143: "I can't directly create an .xlsx file" to a request to make one: it can (a script it runs)
            # E-147 (xlsx ladder 2026-11-18): deciding again after the nudge picked a web search for "how to create
            # excel with python" and said "I can't" again; a clear change request goes straight to the change phase
            self.rec.write("cannot", turn=self.turn_no, step=res.steps, text=(res.text or "")[-300:])
            self.phase_request = {"name": "make_change", "args": {"what": (user or "")[:300]}, "id": "after-cannot"}
            self.rec.write("phase", turn=self.turn_no, step=res.steps, name="make_change", args={}, after_cannot=True)
            go_note = "\n".join(x for x in (go_note, HELD_NOTE if self._held_write else CANT_NOTE) if x)
        if not self.phase_request:
            return res  # talked: one call
        asked = name = self.phase_request["name"]
        if name == "look_at_code" and asks_change(user) and not _WH_QUESTION.search(user or ""):
            # E-142 (practice 2026-11-18): "Add pytest tests for discount()", "Make it return 0.0 for an empty list":
            # the decide call picked a look, the look read the file and answered with how to fix it, nothing changed.
            # The change phase reads files too, so a clear change request starts there
            name = "make_change"
            self.rec.write("phase_override", turn=self.turn_no, asked="look_at_code", to=name)
        self._skills_given: set[str] = set()  # v0.9.0: a skill is loaded at most once per turn
        self._unrun_script = ""  # E-145 (practice 2026-11-18, delete-rows): kept across a look -> change switch
        self._trial_arm = ""
        if name not in PHASES:  # it called a real tool by name: the phase that has it
            # E-126: a read to start a change ("fix it" -> read_file) is the change phase, which reads too
            wants_change = (asks_change(user) and not only_a_question(user)) or bool(go_note) or (is_go_ahead(user) and asks_change(before[-300:]))
            name = ("make_change" if name in ("edit_file", "write_file", "append_file", "make_dir", "delete_file", "run_command",
                                              "run_plan") or (wants_change and name not in ("web_search",
                                                                                            "fetch_url"))
                    else "look_up" if name in ("web_search", "fetch_url") else "look_at_code")
        self._delete_direct = bool(gone) or asked == "delete_file" or (
            asked == "run_command" and deletes.is_delete_command(
                str((self.phase_request.get("args") or {}).get("command", ""))))
        if self._delete_direct and self.may_change():
            name = "make_change"  # D-121: a delete is one asked step, not a plan with a test (E-353, E-354)
        if self._just_asks and name in ("make_change", "propose_plan") and not self._delete_direct:
            # E-355 / E-361: a question ends in an answer, also right after a stopped piece of work
            name = "look_at_code"
            self.rec.write("phase_override", turn=self.turn_no, asked=asked, to=name)
        name = self._edit_route(name, user)
        if name == "propose_plan" and self.hooks.planner:
            # Stage 2.1 (SPEC_DRIVEN S0): a bigger build goes to the real planner and the step runner (one task at a
            # time, each checked), not a chat-text plan whose "yes" starts one long free-form turn (E-125 / E-126)
            args = self.phase_request.get("args") or {}
            res.plan_goal = user  # the planner gets your whole request, not the model's one-line summary of it
            self._handed_off = str(user)
            res.text = ""
            self.rec.write("phase", turn=self.turn_no, step=res.steps, name="propose_plan", to_planner=True,
                           goal=str(args.get("goal") or args.get("what") or "")[:300])
            return res
        phase = PHASES[name]
        self.last_phase = name
        self.allowed_tools = phase["tools"]
        note, budget_name = phase["note"], phase["budget"]
        if name == "look_up" and is_deep(self._prev_user_full):  # D-078 1b: a deep dive digs
            searches, pages = self.harness.limit("deep_min_searches"), self.harness.limit("deep_min_pages")
            self.deep = {"searches": 0, "pages": 0, "min_searches": searches, "min_pages": pages}
            note, budget_name = DEEP_NOTE.format(searches=max(searches, 2), pages=max(pages, 2)), "deep_max_steps"
        if asked not in PHASES and asked in READ_ONLY_TOOLS | {"run_tests"} and (
                phase["tools"] is None or asked in phase["tools"]):  # the change phase (None) has every tool
            self._run_decided(messages, asked)  # E-109: the query it asked for runs, it is not dropped
        elif name == "look_up":
            self._search_first(messages, user)  # E-271: the search this phase exists for is run by code
        if gone and name == "make_change":  # E-351: two that fit: the user says which
            note = deletes.done_note(self._delete_first(targets, res)) if targets else deletes.request_note(gone)
        focus = self.focus_note()  # E-126: stay on the project being worked on
        skills_text = self._turn_skills(name)
        knowledge = self._knowledge_note()  # D-104 C
        messages.append(HumanMessage(content="\n".join(x for x in (go_note, focus, note, skills_text, knowledge) if x)))
        self.answer_on_last_step, self.last_step_note = True, ONE_LAST_STEP_NOTE
        budget = self.harness.limit(budget_name) if budget_name else 1
        self.look_budget = budget
        acted = _merged(res, self._turn(messages, TurnResult(journal=res.journal), budget))  # the decide call counts
        hops = 0
        while acted.switch_to and hops < MAX_PHASE_SWITCHES:  # E-114: looked first, now changes (or plans)
            hops += 1
            name, acted.switch_to = self._edit_route(acted.switch_to, user), ""
            if name == "propose_plan" and self.hooks.planner:  # E-290: looked first, then a change: plan it too
                acted.plan_goal, acted.text = user, ""
                self._handed_off = str(user)
                self.rec.write("phase", turn=self.turn_no, step=acted.steps, name=name, to_planner=True, switched=True)
                return acted
            phase = PHASES[name]
            self.last_phase, self.allowed_tools = name, phase["tools"]
            self.rec.write("phase", turn=self.turn_no, step=acted.steps, name=name, args={}, switched=True)
            messages.append(HumanMessage(content="\n".join(x for x in (phase["note"], self._turn_skills(name)) if x)))
            budget = self.harness.limit(phase["budget"]) if phase["budget"] else 1
            more = self._turn(messages, TurnResult(journal=acted.journal), budget)
            acted = _merged(acted, more)
        return self._continue_items(messages, acted, user)

    def may_change(self) -> bool:
        """E-338: a change tool called in a read-only step may go on in the change step: you asked for a change or said
        yes, or each write is asked about anyway (ask mode). Never after a question or "only tell me"."""
        said = self._prev_user_full or ""
        if self.mode in ("plan", "read-only") or asks_only(said) or only_a_question(said):
            return False
        if asks_change(said):
            return True
        if "?" in said:
            return False
        return self.mode == "approve" or (is_go_ahead(said) and not re.search(r"\b(show|check|see|look|read)\b", said, re.I))

    def _edit_route(self, name: str, user) -> str:
        """D-111 W5: Chat itself does not edit, except as the "direct" arm of the small-edit trial (logged with its
        outcome; after 30 the better arm is kept, or Change when close). E-290: asked at every way into the change
        phase, once per turn."""
        if name != "make_change" or not self.hooks.planner:
            return name
        if getattr(self, "_delete_direct", False):
            return name  # D-121
        if self._doc_direct:
            self._last_arm = "direct"
            return name  # E-339: a document needs no tests and no plan of steps
        if not self._trial_arm and self._last_arm == "direct" and refers_back(user):
            return name  # E-325: "continue" goes on with the chat's own work, which it has in front of it
        if not self._trial_arm:
            from app.core import router as ROUTER
            self._trial_arm = ROUTER.edit_arm(self.ws.root, self.turn_no, str(user))
            self._last_arm = self._trial_arm
            self.rec.write("edit_trial", turn=self.turn_no, arm=self._trial_arm)
        return "propose_plan" if self._trial_arm == "change" else name

    def _continue_items(self, messages: list, acted: TurnResult, user: str) -> TurnResult:
        """E-187: the change phase answered "Now moving to Problem 7..." after a change whose tests did not fail: it
        goes on in the same turn, one round per item, until it answers without moving on, stops changing files, a
        test fails, the user stops it, or MAX_CONTINUES rounds."""
        rounds, seen, progressed = 0, len(acted.journal), bool(acted.journal)
        while (rounds < MAX_CONTINUES and self.last_phase == "make_change" and progressed and not acted.stopped
               and not acted.remote_gone and acted.last_test_ok is not False and not asks_only(user)):
            said = announced_next(acted.text)
            if not said:
                break
            rounds += 1
            self.rec.write("continue", turn=self.turn_no, step=acted.steps, round=rounds, said=said[:200])
            self.allowed_tools, self._gate_done = PHASES["make_change"]["tools"], set()
            messages.append(HumanMessage(content=CONTINUE_NOTE.format(said=said[:200])))
            more = self._turn(messages, TurnResult(journal=acted.journal),
                              self.harness.limit(PHASES["make_change"]["budget"]))
            acted = _merged(acted, more)
            progressed, seen = len(acted.journal) > seen, len(acted.journal)
        return acted

    def _finish_gate(self, text: str, res: TurnResult, step: int) -> str:
        """Stage 2.4: the change phase's answer passes every check in FG.ORDER, or gets the first failing check's
        note (each check once per turn, at most FG.MAX_REFUSALS refusals). Returns the note, or "" to accept.
        Each refusal is recorded as a `gate` row (and its older row kind, which the mistake tags read)."""
        done: set = self._gate_done
        if len(done) >= FG.MAX_REFUSALS:
            return ""
        request = self._prev_user_full or ""

        def refuse(check: str, note: str, legacy: str = "", **detail) -> str:
            done.add(check)
            self.rec.write("gate", turn=self.turn_no, step=step, check=check, **detail)
            if legacy:
                self.rec.write(legacy, turn=self.turn_no, step=step, **detail)
            return note

        there = deletes.still_there(text, self.ws.root) if "not_deleted" not in done else []
        if there:  # D-121: "X has been deleted" with X on the disk
            return refuse("not_deleted", deletes.still_there_note(there), files=[p for _, p in there[:6]])
        if "no_work" not in done and not res.journal and (
                promises_action(text) or claims_made(text) or says_cannot(text)):
            # E-133: "I'll create query.sql now" with nothing written; E-143: "I've created marks.xlsx" / "I can't"
            kind = "promise" if promises_action(text) else "nothing_written"
            return refuse("no_work", CHANGE_PROMISE_NOTE if kind == "promise" else NOTHING_WRITTEN_NOTE, kind,
                          text=text[-300:])
        outputs = wants_output_file(request)
        unrun = getattr(self, "_unrun_script", "")
        if "script_not_run" not in done and unrun and outputs:
            # E-145: "in inventory.xlsx add a column": a script written, never run, "done"
            return refuse("script_not_run", SCRIPT_NOT_RUN_NOTE.format(
                script=Path(unrun).as_posix(), what=", ".join(f"`{o}`" for o in outputs[:3])), "script_not_run",
                script=unrun, outputs=outputs[:4])
        runs = [(n, ok, out) for n, ok, out in self.turn_tools if n in ("run_tests", "run_command")]
        module = FG.missing_module(runs[-1][2], self.ws.root, declared=FG.declared_libraries(request)) if runs and not runs[-1][1] else ""
        if "environment" not in done and module:
            # E-152: a missing library looked like failing code; retrying the code cannot fix it
            return refuse("environment", FG.env_note(module), module=module)
        if "tests_failed" not in done and res.last_test_ok is False:
            said = grounding.claims(text, self.turn_tools, changed=bool(res.journal))
            if any(c["verdict"] == "false" and c["kind"] in ("tests", "done", "runs") for c in said):
                return refuse("tests_failed", FG.tests_failed_note(res.last_test_summary),
                              summary=res.last_test_summary[:200])
        if "stale_tests" not in done and res.journal and grounding.stale_tests(self.turn_tools):
            # D-102 P2: "all tests pass" from a run made before the last change
            said = grounding.claims(text, self.turn_tools, changed=True)
            if any(c["verdict"] == "false" and c["kind"] in ("tests", "done", "runs") for c in said):
                return refuse("stale_tests", FG.STALE_NOTE)
        gone = missing_outputs(text, self.ws.root) if "missing_output" not in done else []
        if gone:  # E-144: "Created `expenses.xlsx`" with no such file
            scripts = [Path(e["path"]).name for e in res.journal if str(e.get("path", "")).endswith(".py")]
            return refuse("missing_output", missing_note(gone, scripts), "missing_output", files=gone[:6])
        named = FG.named_missing(request, self.ws.root) if "task_files" not in done and res.journal else []
        if named:  # D-104 B1 (a): "write report.md" asked, the turn changed files, but not that one
            return refuse("task_files", FG.task_files_note(named), files=named[:6])
        claimed = (FG.named_unchanged(text, res.journal, self.ws.root, since=getattr(self, "_turn_wall", None))
                   if "named_unchanged" not in done else [])
        if claimed:  # D-104 B1 (b): "I updated utils.py" with no change to it this turn
            return refuse("named_unchanged", FG.unchanged_note(claimed), files=claimed[:6])
        bad = FG.broken_json(res.journal, self.ws.root) if "broken_json" not in done else []
        if bad:
            return refuse("broken_json", FG.json_note(bad), files=[b[0] for b in bad[:6]])
        if "recheck" not in done and res.journal and FG.wants_recheck(request) and not asks_only(request):
            return refuse("recheck", FG.recheck_note(request))
        if "blocked" not in done and FG.says_blocked(text):
            return self._blocked_gate(text, refuse)
        return ""

    def _blocked_gate(self, text: str, refuse) -> str:
        """D-109 C5 (Q9): "I am blocked" is accepted for a user decision, an outside cause, or the same cause three
        turns running (recorded as `blocked` rows with why); otherwise the reason goes back and the turn goes on."""
        cause = FG.blocked_cause(self.turn_tools)
        self._blocked_by_turn[self.turn_no] = cause
        streak = all(self._blocked_by_turn.get(self.turn_no - k) == cause for k in range(FG.BLOCKED_STREAK))
        outside = FG.outside_cause(self.turn_tools)
        why = ("user_decision" if FG.asks_decision(text) else "outside" if outside else "same_cause" if streak else "")
        if why:
            self.rec.write("blocked", turn=self.turn_no, accepted=why, cause=(outside or cause)[:200])
            return ""
        self.rec.write("blocked", turn=self.turn_no, accepted="", cause=cause[:200])
        return refuse("blocked", FG.blocked_note(self.turn_tools), cause=cause[:200])

    def _knowledge_note(self) -> str:
        """D-104 C: the About-you and mail notes that fit this turn's message (words only, no model call); recorded
        once per turn. Only the phased prompt leaves them out of the system prompt."""
        found = KN.notes_for(self._prev_user_full or "")
        from app.core import handoff_note  # D-111 W2: the last 3 handoff notes stay in mind
        try:
            recent = handoff_note.in_mind(self.ws.root)
        except Exception:  # noqa: BLE001 - E-316: old notes never stop a turn
            recent = ""
        if recent:
            found = [*found, ("handoff", recent)]
        if not found:
            return ""
        if getattr(self, "_knowledge_turn", None) != self.turn_no:
            self._knowledge_turn = self.turn_no
            self.rec.write("knowledge", turn=self.turn_no, names=[n for n, _ in found])
        return "\n\n".join(text for _, text in found)

    def _turn_skills(self, phase: str) -> str:
        """v0.9.0 F-2: the skills that fit this request in this phase, as text for the phase note; each one once per
        turn, each use recorded (which skill, which phase) for the with / without comparison."""
        if self.hooks.skill_note is None:
            return ""
        try:
            names, text = self.hooks.skill_note(self._prev_user_full or "", phase)
        except Exception as exc:  # noqa: BLE001 - a broken skill must not break the turn
            self.rec.write("skill_error", turn=self.turn_no, phase=phase, error=str(exc)[:300])
            return ""
        given = getattr(self, "_skills_given", set())
        new = [n for n in names if n not in given]
        if not new or not text:
            return ""
        self._skills_given = given | set(new)
        self.rec.write("skill", turn=self.turn_no, phase=phase, names=new, chars=len(text))
        return text

    def _decide(self, messages: list, res: TurnResult, at: int, asks_search: bool, retry: bool = False) -> TurnResult:
        """The decide call (D-071): talk in text, or pick a phase. The talk reminder sits right before message `at`
        (E-101) and is taken out after; on the laptop model when D-074 says so."""
        self.deciding = True
        focus = self.focus_note()  # only in a folder of several projects (E-126)
        notes = self._knowledge_note()  # D-104 C
        reminder = HumanMessage(content=DECIDE_NOTE + (DECIDE_SEARCH_NOTE if asks_search else "")
                                + (" " + focus if focus else "") + ("\n\n" + notes if notes else ""))
        messages.insert(at, reminder)
        work = (self.llm, self.num_ctx, self.backend_kind)
        talk = getattr(self, "_talk", None)
        if talk:  # D-074: talking is on the laptop; only the work goes to the remote GPU
            self.llm, self.num_ctx, self.backend_kind = talk[0], talk[1], "laptop"
            self.rec.write("talk_route", turn=self.turn_no, backend="laptop", num_ctx=talk[1], work=work[2])
        try:
            if retry:
                res = _merged(res, self._turn(messages, TurnResult(journal=res.journal), 1))  # audit B3 #3
            else:
                res = self._turn(messages, res, 1)
        finally:
            self.deciding = False
            self.llm, self.num_ctx, self.backend_kind = work
            messages[:] = [m for m in messages if m is not reminder]
        return res

    def _delete_targets(self, said: str, before: str = "") -> tuple[list[str], list[str]]:
        """D-121: (the names a delete request or your answer to "which one?" can mean, the ones it surely means)."""
        pending, self._delete_pending = self._delete_pending, []
        if self.mode in ("plan", "read-only") or only_a_question(said) or asks_only(said):
            return [], []
        picked = deletes.chosen(said, pending) or (deletes.offered(before, self.ws.root) if is_go_ahead(said) else [])
        if picked:
            return picked, picked
        found = deletes.asked_for(said, self.ws.root) or []
        low = said.lower().replace("\\", "/")
        named = len(found) == 1 or all(f.lower() in low or (re.search(r"[/._-]", f.rstrip("/"))
                                                            and f.rstrip("/").lower() in low) for f in found)
        if found and not named:
            self._delete_pending = found
        return found, found if named else []

    def _delete_first(self, targets: list[str], res: TurnResult) -> list[str]:
        """D-121 (live 2026-12-24: "The calculator/ folder has been deleted successfully", no tool called): code runs
        delete_file, which asks you; the model only tells the result. "No, I meant X" asks about X."""
        self.ws.journal = res.journal  # this turn's own list, set before the first model step, so /undo finds it
        results, todo, seen = [], list(targets), set()
        while todo and len(seen) < 10:
            path = todo.pop(0)
            if path in seen:
                continue
            seen.add(path)
            args = {"path": path}
            out, ok = self._run("delete_file", args, self._run_plan)
            meant = re.search(r"They meant (\S+): call", out)
            if meant:
                todo.insert(0, meant.group(1))
            self.hooks.show("delete_file", args, out, ok)
            self.turn_tools.append(("delete_file", ok, out))
            self._tool_row(1, "delete_file", args, ok, out, from_decide=True)
            results.append(out)
        return results

    def _run_decided(self, messages: list, name: str) -> None:
        """E-109 (live 2026-11-11): the decide step called web_search with "DPDP Act India SME compliance deadline";
        the switch answered "ok" without running it, the look-up phase never searched it, and the answer said
        "Confirmed". A read-only tool named in the decide step now runs first, and its result replaces the
        placeholder the switch wrote."""
        args, call_id = self.phase_request.get("args") or {}, self.phase_request.get("id")
        if name == "run_tests" and self.focus and "folder" not in args:
            args = {**args, "folder": self.focus}  # E-126
        out, ok = self._run(name, args, self._run_plan)
        if ok:
            self._touch_project(name, args)
        self.hooks.show(name, args, out, ok)
        self.turn_tools.append((name, ok, out))
        self._tool_row(1, name, args, ok, out, from_decide=True)
        for i, m in enumerate(messages):
            if isinstance(m, ToolMessage) and m.tool_call_id == call_id:
                messages[i] = ToolMessage(content=out + self._deep_progress(name, ok), tool_call_id=call_id)
                break

    def _search_first(self, messages: list, user: str) -> None:
        """E-271 (live 2026-12-16): "pull all the recent work on harness, self improving agents": the model chose
        look_up, was told to search, and answered from memory ("I searched ... here's what I found", stale and partly
        wrong). Prompts asking it to search had been added three times (E-102, E-112, E-118). The root: the one step
        this phase exists for was left to the model. Now code runs it on entry with the model's own words (else your
        message); the result replaces the switch's "ok" (or comes before the phase note), and the model goes on from
        real results: open pages, search again, answer."""
        args, call_id = self.phase_request.get("args") or {}, self.phase_request.get("id")
        query = " ".join(str(args.get("what") or args.get("query") or user or "").split())[:200]
        if not query:
            return
        q = {"query": query}
        out, ok = self._run("web_search", q, self._run_plan)
        self.hooks.show("web_search", q, out, ok)
        self.turn_tools.append(("web_search", ok, out))
        self._tool_row(1, "web_search", q, ok, out, from_decide=True)
        content = out + self._deep_progress("web_search", ok)
        for i, m in enumerate(messages):
            if isinstance(m, ToolMessage) and call_id and m.tool_call_id == call_id:
                messages[i] = ToolMessage(content=content, tool_call_id=call_id)
                return
        messages.append(HumanMessage(content=f"[CodeMitra: web_search \"{query}\" ran first. Results:]\n{content}"))

    def _test_after_change(self, res: TurnResult, step: int) -> str:
        """D-078 #2 (must-have 5): after a step that changed code, run the project's tests and hand the model the
        result: passed (say so), failed (the failures, fix the cause, round N of M), or failed M times (stop and tell
        the user honestly). A project without tests gets "not checked: say so". Returns the note for the model."""
        rounds = self.harness.limit("auto_test_rounds")
        if rounds <= 1:
            return ""
        folder = self.focus  # E-126: the tests of the project that changed, never another project's
        where = f"this project ({folder}/)" if folder else "this project"
        if not T.has_tests(self.ws.path(folder) if folder else self.ws.root):
            if self._no_tests_said:
                return ""
            self._no_tests_said = True
            return (f"[CodeMitra: {where} has no tests, so your change was not checked by running tests. Tell the "
                    "user plainly that it is untested.]")
        out, ok = self._run("run_tests", {"folder": folder} if folder else {}, self._run_plan)
        if out.startswith("✗") and "not available" in out:
            return ""  # this role cannot run tests
        summary = (T.test_summary(out) or out.strip().splitlines()[0] if out.strip() else "no output")[:200]
        res.tests_run += 1
        res.last_test_ok, res.last_test_summary = ok, summary
        self._note_tests({"folder": folder} if folder else {}, ok, summary)
        self.hooks.show("run_tests", {"after_change": True}, out, ok)
        self.turn_tools.append(("run_tests", ok, out))
        self._tool_row(step, "run_tests", {"folder": folder} if folder else {}, ok, out, after_change=True)
        self._last_auto = (out, ok)
        res.uncovered = T.uncovered(self.ws.root, self._turn_changed(res))
        if ok:
            self._test_fails, self._best_fails, self._no_gain = 0, None, 0
            weak = self._fail_first(res, folder)
            if weak:  # D-109 C4 (Q10): the new tests pass on the code before the change: they test nothing new
                names = ", ".join(f"`{w}`" for w in weak[:3])
                return (f"[CodeMitra: the tests passed ({summary}), but {names} also pass on the code as it was "
                        "before your change, so they do not test what you changed. Add a test that fails without "
                        "your change and run it, or tell the user plainly that the change is untested. Never call "
                        "it tested.]")
            if res.uncovered:  # E-186: a passing run that tests none of the changed files checked nothing
                names = ", ".join(f"`{u}`" for u in res.uncovered[:3])
                return (f"[CodeMitra: the tests ran after your change and passed ({summary}), but no test covers "
                        f"{names}, so that change is untested. Write a test for it with the expected results and "
                        "run it, or tell the user plainly that it is untested. Never call it tested or passed.]")
            return (f"[CodeMitra: the tests ran after your change and passed ({summary}). When you are done, tell the "
                    "user what you changed and this result.]")
        self._test_fails += 1
        if self._journal is None:  # D-109 C2 (Q16): from the first failed round, each round is written down
            self._journal = DJ.Journal(self.ws.root, self._prev_user_full or "")
        self._journal.add(DJ.hypothesis(res.text), ", ".join(self._turn_changed(res)) or "(no file)", summary)
        journal = self._journal.for_prompt()
        count = T.fail_count(out)
        better = self._best_fails is not None and count < self._best_fails
        self._no_gain = 0 if better or self._best_fails is None else self._no_gain + 1
        self._best_fails = count if self._best_fails is None else min(count, self._best_fails)
        # E-324 (live 2026-12-23: told to stop after 3 rounds, the model went on for 38 minutes): code stops it. It
        # goes on past `rounds` only while each try leaves fewer failing tests, and never past twice that
        if self._no_gain >= rounds - 1 or self._test_fails >= 2 * rounds or (self._test_fails >= rounds and not better):
            res.give_up = f"{STUCK_STOP} ({self._test_fails} tries, {summary[:160]})"
            return (f"[CodeMitra: the tests still fail after {self._test_fails} rounds of fixes ({summary}). Stop "
                    "changing code. Tell the user honestly what still fails, why you think it fails (use the journal "
                    f"below: which hypotheses the results ruled out), and what you would try next.{journal}]")
        return (f"[CodeMitra: the tests ran after your change and failed ({summary}). Round {self._test_fails} of "
                f"{max(rounds, self._test_fails)}{', fewer failures than before' if better else ''}. The failures:\n{out.strip()[:1500]}\n{journal}Read the failing line. Before your next "
                "change write one line `Cause: <what is wrong and why>`, then fix that cause; the tests run again "
                "after your next change.]")

    def _fail_first(self, res: TurnResult, folder: str) -> list[str]:
        """D-109 C4: once per turn, after the first passing run: the test files this turn wrote that pass whole on the
        code before its source changes (`app/core/fail_first.py`, run in a copy)."""
        if self._fail_first_done:
            return []
        from app.core import fail_first as FFirst
        if not [r for r in self._turn_changed(res) if FFirst.is_test_file(r)]:
            return []
        self._fail_first_done = True
        with self.hooks.working("Checking the new tests on the old code"):
            weak = FFirst.passing_on_original(self.ws, res.journal, folder)
        self.rec.write("fail_first", turn=self.turn_no, passing_on_old=weak)
        return weak

    def _turn_changed(self, res: TurnResult) -> list[str]:
        """The files this turn wrote, relative to the workspace (E-186)."""
        out = []
        for e in res.journal:
            try:
                out.append(Path(e["path"]).resolve().relative_to(self.ws.root.resolve()).as_posix())
            except (KeyError, ValueError, OSError):
                continue
        return out

    def _nothing_to_read(self, name: str, out: str) -> str:
        """E-124 (first practice run: 2 of 20 tasks): asked to write solution.py in an empty folder, the model chose to
        look, found nothing, read the missing file 4 times and answered "I couldn't create the files due to tool
        limits". In the look phase, an empty folder or a missing file tells it how to create one."""
        if self.last_phase != "look_at_code" or self.path != "phased":
            return ""
        empty = name == "list_files" and out.strip() in ("(empty)", "")
        missing = name == "read_file" and "is not a file" in out
        if not (empty or missing):
            return ""
        what = "This folder is empty" if empty else "That file does not exist yet"
        return (f"\n\n[CodeMitra: {what}. If the user asked you to write or create it, call make_change now: it gives "
                "you the tools to create files.]")

    def _deep_progress(self, name: str, ok: bool) -> str:
        """D-078 1b: in a deep dive, each search or page result tells the model how far it is, until it has searched
        and read enough. A nudge on the result, not after an answer (the answer is already on screen by then)."""
        deep = getattr(self, "deep", None)
        if not deep or not ok or name not in ("web_search", "fetch_url"):
            return ""
        deep["searches" if name == "web_search" else "pages"] += 1
        if deep["min_searches"] > 1 and deep["searches"] < deep["min_searches"]:
            return (f"\n\n[CodeMitra: deep dive: {deep['searches']} of {deep['min_searches']} searches done. Search again "
                    "with different words (try each name on its own) before you answer.]")
        if deep["min_pages"] > 1 and deep["pages"] < deep["min_pages"]:
            return (f"\n\n[CodeMitra: deep dive: {deep['pages']} of {deep['min_pages']} pages read. Open the best results "
                    "with fetch_url before you answer.]")
        return ""

    def converse(self, messages: list, notes: str = "") -> TurnResult:
        """One CodeMitra (D-071): the model decides whether to talk, look or change; every tool the role allows is
        offered; the step budget ends with an answer (the last step has no tools). Recorded as path "one". `notes`:
        your notes again, only when they changed since the start (they are in the system prompt)."""
        saved = (self.path, self.answer_on_last_step, self.last_step_note)
        note = SystemMessage(content=notes) if notes else None
        if note is not None:
            messages.insert(len(messages) - 1, note)
        self.path, self.answer_on_last_step, self.last_step_note = "one", True, ONE_LAST_STEP_NOTE
        try:
            return self.turn(messages)
        finally:
            self.path, self.answer_on_last_step, self.last_step_note = saved
            messages[:] = [m for m in messages if m is not note and not (
                isinstance(m, HumanMessage) and m.content == ONE_LAST_STEP_NOTE)]

    def explain(self, messages: list, notes: str = "") -> TurnResult:
        """A question about the project's code (D-068 step 2): read-only tools, a budget of `explain_max_steps`
        (6), and the last step has no tools, so it always ends with an answer. The history keeps what was read, so
        a follow-up question can build on it; the instruction itself is taken out again. Recorded as path
        "explain" with the steps used, whether the budget ran out, the files read and the files cited."""
        budget = self.harness.limit("explain_max_steps")
        saved = (self.allowed_tools, self.request_kind, self.path, self.answer_on_last_step)
        note = SystemMessage(content=(notes + "\n\n" if notes else "") + EXPLAIN_NOTE.format(steps=budget))
        messages.insert(len(messages) - 1, note)
        self._explain_from = len(messages) - 1
        self.allowed_tools, self.request_kind, self.path, self.answer_on_last_step = (
            EXPLAIN_TOOLS, "question", "explain", True)
        self.end_info = {"budget": budget}
        try:
            res = self.turn(messages, max_steps=budget)
        finally:
            self.allowed_tools, self.request_kind, self.path, self.answer_on_last_step = saved
            self.end_info = {}
            messages[:] = [m for m in messages if m is not note and not (
                isinstance(m, HumanMessage) and m.content == LAST_STEP_NOTE)]
        return res

    def _explain_info(self, messages: list, res: TurnResult) -> dict:
        read = []
        for m in messages[getattr(self, "_explain_from", 0):]:  # this turn only
            for tc in getattr(m, "tool_calls", None) or []:
                p = str((tc.get("args") or {}).get("path") or "").replace("\\", "/")
                if tc.get("name") == "read_file" and p and p not in read:
                    read.append(p)
        return {"budget_hit": res.steps >= self.end_info.get("budget", 0), "files_read": read[:20],
                "files_cited": cited_files(res.text, self.ws.root)[:20],
                "line_refs": bool(_LINE_REF.search(res.text or "")), "asked": res.text.rstrip().endswith("?")}

    def turn(self, messages: list, *, max_steps: int | None = None, body=None) -> TurnResult:
        """Run the loop on `messages` (the user's message is already the last one). Appends to `messages`."""
        res = TurnResult()
        max_steps = max_steps or self.harness.limit("chat_max_steps")
        self._plans_run = {}
        self.last_night = None
        t0 = time.monotonic()
        user = next((m.content for m in reversed(messages) if isinstance(m, HumanMessage)), "")
        self._new_turn(str(user))
        self.turn_tools, self.deep = [], None
        self._open_fails = {}
        self._test_fails, self._no_tests_said, self._last_auto = 0, False, None
        self._best_fails, self._no_gain = None, 0
        self._journal, self._fail_first_done = None, False
        self._check_corrections(of_turn=self.turn_no - 1)  # attributed to the turn they correct
        self.rec.write("turn_start", **self._start_row(str(user)))
        self._remember_asked(str(user))
        try:
            res = (body or self._turn)(messages, res, max_steps)
        except RemoteGone as exc:  # D-062 B3: not the model's failure; the chat switches to the laptop and reports
            res.stopped, res.remote_gone = True, True
            res.stop_reason = f"the remote GPU stopped answering ({exc})"
            repair_history(messages)
            self.rec.write("turn_end", turn=self.turn_no, steps=res.steps, stopped=True, reason=res.stop_reason,
                           text="", tokens_in=res.tokens_in, tokens_out=res.tokens_out, ctx_used=res.ctx_used,
                           seconds=round(time.monotonic() - t0, 1), outcome="kaggle_ended",
                           changed=[e["path"] for e in res.journal], first_s=res.first_s,
                           **self._end_facts("", res.journal, last_test_ok=res.last_test_ok,
                                             stop_reason=res.stop_reason, outcome="kaggle_ended"))
            self._remember_left(res.journal)
            self._keep_memory(res, str(user), "kaggle_ended", where=False)  # E-196: no call to a remote that is gone
            self.turn_log.append({"no": self.turn_no, "user": str(user)[:300], "outcome": "kaggle_ended",
                                  "files": [e["path"] for e in res.journal]})
            return res
        except BaseException as exc:  # interrupted (esc / ctrl+c) or crashed: still recorded, the analyzer counts it
            self.rec.write("turn_end", turn=self.turn_no, steps=res.steps, stopped=True, interrupted=True,
                           reason=f"interrupted ({type(exc).__name__})", text="", tokens_in=res.tokens_in,
                           outcome="interrupted" if isinstance(exc, KeyboardInterrupt) else "error",
                           tokens_out=res.tokens_out, seconds=round(time.monotonic() - t0, 1),
                           changed=[e["path"] for e in res.journal], first_s=res.first_s,
                           **self._end_facts("", res.journal, last_test_ok=res.last_test_ok,
                                             stop_reason=f"interrupted ({type(exc).__name__})",
                                             outcome="interrupted" if isinstance(exc, KeyboardInterrupt) else "error"))
            if isinstance(exc, KeyboardInterrupt):
                self.signal("interrupt", steps=res.steps)
            self._remember_left(res.journal)
            self._keep_memory(res, str(user), "interrupted", where=False)
            raise
        self._check_test_claim(messages, res)
        if res.last_test_ok and self._open_fails:  # E-356: one run failed, another one passed: not "tests passed"
            res.last_test_ok, res.last_test_summary = False, next(iter(self._open_fails.values()))
        facts = self._end_facts(res.text or "", res.journal, last_test_ok=res.last_test_ok,
                                stop_reason=res.stop_reason, outcome=turn_outcome(res),
                                recalled=recalled_text(messages))
        # audit: the screen's "Unverified" is the record's false claims (one rule set); E-226: recalled ones apart
        found = self._last_found
        claims = grounding.false_claims(found)
        res.recalled = grounding.recalled_line(found)
        if claims:  # E-110: a "confirmed" / "tests pass" no tool result of this turn backs
            res.unverified = claims
            self.rec.write("grounding", turn=self.turn_no, claims=[c[:300] for c in claims],
                           tools=[n for n, _, _ in self.turn_tools])
            # E-126: the claim stays in the history, so the next turn built on it ("did you do that fix?" got a
            # second false answer); the facts go right after it
            messages.append(HumanMessage(content=CLAIM_NOTE.format(
                claims="; ".join(f'"{c[:160]}"' for c in claims[:3]), facts=self._turn_facts(res))))
        self.rec.write("turn_end", turn=self.turn_no, steps=res.steps, stopped=res.stopped, reason=res.stop_reason,
                       text=res.text[:2000], tokens_in=res.tokens_in, tokens_out=res.tokens_out,
                       ctx_used=res.ctx_used, seconds=round(time.monotonic() - t0, 1), outcome=turn_outcome(res),
                       changed=[e["path"] for e in res.journal], first_s=res.first_s,
                       **({**self.end_info, **self._explain_info(messages, res)} if self.end_info else {}),
                       **facts)
        self._remember_left(res.journal)
        if getattr(self, "_trial_arm", "") == "direct":  # D-111 W5: the direct arm's outcome, from code
            from app.core import router as ROUTER
            ROUTER.log_outcome(self.ws.root, turn_outcome(res), files=len(res.journal))
            self._trial_arm = ""
        self._keep_memory(res, str(user), turn_outcome(res))
        self.turn_log.append({"no": self.turn_no, "user": str(user)[:300], "outcome": turn_outcome(res),
                              "files": [e["path"] for e in res.journal]})
        self._last_answer_text, self._last_did_work = res.text or "", bool(res.journal or res.tests_run)
        return res

    def _turn(self, messages: list, res: TurnResult, max_steps: int) -> TurnResult:
        """One turn on a LangGraph graph + middleware (chat_lc.py, D-086 phase 2; D-090 removed the classic turn)."""
        return core_loop._lc("chat_lc").turn(self, messages, res, max_steps)

    SLOW_FRACTION = 0.5  # slower than half this machine's best answer this session: shown in orange

    def _note_speed(self, meta: dict) -> None:
        """Generation speed from Ollama's own timing (thinking included, prompt reading and loading not)."""
        n, ns = int(meta.get("eval_count") or 0), int(meta.get("eval_duration") or 0)
        if n < 10 or ns <= 0:
            return  # too short to say anything
        self.last_speed = n / (ns / 1e9)
        key = self.backend_kind
        self.best_speed[key] = max(self.best_speed.get(key, 0.0), self.last_speed)

    @property
    def speed_is_slow(self) -> bool:
        best = self.best_speed.get(self.backend_kind, 0.0)
        return bool(self.last_speed and best and self.last_speed < best * self.SLOW_FRACTION)

    def _trace(self, messages, streamed, specs, step: int) -> None:
        reply = streamed.message if streamed.message is not None else AIMessage(content=streamed.text or "")
        self.rec.trace(messages, reply, tools=specs, model=str(getattr(self.llm, "model", "") or ""),
                       num_ctx=self.num_ctx, seconds=getattr(streamed, "seconds", None),
                       thinking=getattr(streamed, "thinking", "") or "", turn=self.turn_no, step=step,
                       stopped=bool(streamed.stopped), harness_version=self.harness.version, role=self.role)

    def _stream(self, chunks, step: int):
        import inspect

        try:
            takes_step = "step" in inspect.signature(self.hooks.stream).parameters
        except (TypeError, ValueError):
            takes_step = False
        t = time.monotonic()
        out = self.hooks.stream(chunks, step=step) if takes_step else self.hooks.stream(chunks)
        if getattr(out, "seconds", None) is None:  # Stage 1.2: every call has its time, whatever the screen hook gives
            try:
                out.seconds = round(time.monotonic() - t, 3)
            except AttributeError:
                pass
        return out

    def _note_tests(self, args: dict, ok: bool, summary: str) -> None:
        """E-356: a failed run stays open until the same tests, or all tests of that folder or project, pass."""
        folder, path = str(args.get("folder") or "").strip("/"), str(args.get("path") or "").strip("/")
        if not path and not args.get("keyword"):
            path = ""
        else:
            path = f"{path}|{args.get('keyword') or ''}"
        if not ok:
            self._open_fails[(folder, path)] = summary[:200]
        elif not path:
            for key in [k for k in self._open_fails if not folder or k[0] == folder or k[1].startswith(folder + "/")]:
                del self._open_fails[key]
        else:
            self._open_fails.pop((folder, path), None)

    def _check_test_claim(self, messages: list, res: TurnResult) -> None:
        """E-327 (live 2026-12-23: "all tests passing" twice, 12 were failing): an answer that says the tests pass in a
        turn that ran none is checked now: the tests run once, with a short limit, and their result is shown and
        recorded with the turn. Never raises: a check must not break a finished turn."""
        try:
            if (not self.check_claims or res.stopped or res.journal or not (res.text or "").strip()
                    or any(n in ("run_tests", "run_command") for n, _, _ in self.turn_tools)):
                return
            earlier = {"changed": bool(self._session_changed), "tests_ok": self._session_tests_ok}
            said = grounding.claims(res.text, self.turn_tools, earlier=earlier, recalled=recalled_text(messages))
            if not any(c["kind"] == "tests" and c["verdict"] in ("false", "recalled") for c in said):
                return
            folder = self.focus
            if not T.has_tests(self.ws.path(folder) if folder else self.ws.root):
                return
            allowed, self.allowed_tools = self.allowed_tools, None
            self.ws.test_timeout_s = CLAIM_CHECK_S
            try:
                args = {"folder": folder} if folder else {}
                out, ok = self._run("run_tests", args, self._run_plan)
            finally:
                self.allowed_tools, self.ws.test_timeout_s = allowed, 0
            res.tests_run += 1
            res.last_test_ok, res.last_test_summary = ok, (T.test_summary(out) or "")[:200]
            self._note_tests(args, ok, res.last_test_summary)
            self.hooks.show("run_tests", {"claim_check": True}, out, ok)
            self.turn_tools.append(("run_tests", ok, out))
            self._tool_row(res.steps, "run_tests", args, ok, out, claim_check=True)
        except Exception as exc:  # noqa: BLE001
            self.rec.write("claim_check_error", turn=self.turn_no, error=f"{type(exc).__name__}: {exc}"[:300])

    def _wrap_up(self, messages: list, res: TurnResult, reason: str) -> TurnResult:
        """The loop was cut short: one call without tools, so the user still hears what was done (E-024)."""
        res.stopped, res.stop_reason = True, reason
        self.rec.write("stopped", turn=self.turn_no, reason=reason)
        if self.cancelled:  # nobody is waiting for this turn any more: no wrap-up call
            return res
        messages.append(HumanMessage(content=(
            f"[CodeMitra stopped the tools: {reason}.] Tell the user in a few short lines what you did, "
            "what failed and what is left. Do not call tools.")))
        streamed = self._stream(self.llm.stream(for_model(messages)), res.steps + 1)
        reply = streamed.message if streamed.message is not None else AIMessage(content=streamed.text)
        self.rec.trace(messages, reply, tools=[], model=str(getattr(self.llm, "model", "") or ""),
                       num_ctx=self.num_ctx, seconds=getattr(streamed, "seconds", None),
                       thinking=getattr(streamed, "thinking", "") or "", turn=self.turn_no, step=res.steps + 1,
                       purpose="wrap_up", harness_version=self.harness.version)
        messages.append(reply)
        res.text = streamed.text
        return res
