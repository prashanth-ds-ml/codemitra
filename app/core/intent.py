"""Sorting a request before any model call (D-065 P3, D-068 step 1): resume | chat | writing | general | question |
small | big.

Rules, not a model: cheap, instant, predictable. `/plan <task>` and `/do <task>` override them.
- resume:   "where did we stop?" → answered from the resume brief, no model call
- chat:     small talk ("hi", "thanks") → one call, no tools (D-068 step 1)
- writing:  a mail, message, summary, rewrite, translation (and "make it shorter" after one) → one call, no tools
- general:  a question that names nothing in the project ("difference between LoRA and QLoRA") → one call, no tools
- question: asks about something, no change verb → a normal turn (outlines keep it small)
- small:    one clear change → a normal turn, as before
- big:      several changes, or a whole feature / app / refactor → plan first
"""
from __future__ import annotations

import re
from pathlib import Path

from app.core.resume import is_resume_question

CHANGE_VERBS = {"add", "fix", "implement", "build", "create", "make", "write", "refactor", "rename", "remove",
                "delete", "update", "change", "move", "convert", "migrate", "integrate", "setup", "improve",
                "optimize", "optimise", "rewrite", "extend", "replace", "redesign", "develop", "port", "upgrade"}
BIG_WORDS = {"app", "application", "game", "feature", "features", "system", "module", "modules", "api", "website",
             "page", "pages", "refactor", "redesign", "rewrite", "whole", "entire", "full", "complete", "project",
             "end-to-end", "pipeline", "dashboard", "backend", "frontend", "migrate", "migration"}
QUESTION_START = ("what", "why", "how", "where", "when", "which", "who", "explain", "show me", "tell me", "describe",
                  "is ", "are ", "does ", "do ", "did ", "summarize", "summarise", "list ", "compare")
_WORD = re.compile(r"[a-z][a-z\-]*")


# D-068 step 1: everyday requests take the one-call reply path (no tools, thinking off)
EVERYDAY = ("chat", "writing", "general")
SMALL_TALK = {"hi", "hello", "hey", "hii", "yo", "thanks", "thank", "thx", "ok", "okay", "cool", "great", "nice",
              "good", "morning", "afternoon", "evening", "night", "bye", "cheers", "mitra", "codemitra", "there", "you", "how",
              "are", "doing", "what's", "whats", "up", "sup", "awesome", "perfect", "done", "fine", "welcome",
              "namaste", "yes", "no", "sure", "alright", "much", "a", "lot", "it", "is", "that", "works", "worked",
              "very", "so", "and", "again", "all", "the", "for", "help", "your"}
WRITING_NOUNS = {"mail", "email", "e-mail", "mails", "emails", "message", "messages", "letter", "post", "tweet",
                 "announcement", "invite", "invitation", "memo", "note", "reply", "response", "bio", "caption",
                 "slack", "whatsapp", "linkedin", "cover", "proposal", "summary", "minutes", "agenda", "apology",
                 "wish", "wishes", "greeting", "paragraph", "sentence", "prd", "spec", "blog", "article", "essay",
                 "story", "poem", "cv", "sop"}
WRITING_VERBS = {"draft", "compose", "proofread", "rephrase", "paraphrase", "translate", "summarise", "summarize",
                 "polish", "reword", "shorten", "tldr"}
REFINE = re.compile(r"^(make it|now make it|can you make it|a bit|slightly|more|less|shorter|longer|simpler|"
                    r"too long|too short|too formal|too casual|add (a|the|my)|remove (the|my)|change the tone|"
                    r"in hindi|in telugu|in english|sign it|without)\b")
DAILY = re.compile(r"^(plan my|help me plan|make (a|my) (to-?do|todo|schedule|checklist)|prioriti[sz]e (my|these))\b")
# ideas: general when they name nothing in the project; "brainstorm ways to make the game harder" is about it
IDEAS = re.compile(r"^(give me (ideas|names|a list|suggestions)|brainstorm|suggest|any ideas|ideas (for|to|on))\b")
# talking an idea through, not building it yet (live 2026-11-11: "build a web app ... can we brainstrom on this" and
# "i feel ... once we get a base model i want to setup a web app ..." were planned as features)
DISCUSS = re.compile(r"\b(brainst(or|ro)m(ing)?|discuss|discussion|think (deep|deeply|through|about|it through|this through)|"
                     r"what do you think|your thoughts|thoughts on|pros and cons|trade-?offs?)\b")
MUSING = re.compile(r"^(so )?(i feel|i think|i guess|i might|i was thinking|i want to|i'?d like to|maybe|what if|"
                    r"once we|we can|we could|imagine|suppose|ok lets say|lets say|let'?s say)\b")
BUILD_NOW = re.compile(r"\b(build it|build this|start building|go ahead|implement it|implement this|let'?s build|"
                       r"lets build|create it|do it|start coding|write the code)\b")
# folder names that are also everyday words: "a web app" in a discussion does not mean the web/ folder
GENERIC_NAMES = frozenset({"web", "app", "api", "data", "model", "models", "src", "docs", "static", "templates",
                           "scripts", "config", "server", "client", "main", "utils", "frontend", "backend", "database"})
# deep dive 2026-11-11: follow-ups keep the working turn's tools ("still not working" after a fix was answered with
# no tools at all; "why?" after a code question was answered without reading the code)
FOLLOW_UP = re.compile(r"^(no\b|nope\b|not that|still\b|try again|again\b|i meant|that'?s (wrong|not)|wrong\b|"
                       r"it (still|doesn'?t|does not|didn'?t|is still)|same (error|issue|problem)|use\b|instead\b|"
                       r"and\b|also\b|what about|why\b|how come|but\b|so\b|then\b|ok,? but|okay,? but)")
# something is broken: the working loop (it can run things), not the read-only explainer
FAILING = re.compile(r"\b(fail(s|ing|ed)?|broken|not working|doesn'?t work|does not work|crash(es|ed|ing)?|"
                     r"traceback|exception)\b")
# audit B3 #4: a reported bug ("add() gives wrong result", "I get ZeroDivisionError"); the debug flow uses these too
BUG = re.compile(r"\b(fail(s|ing|ed)?|broken|not working|doesn'?t work|does not work|crash(es|ed|ing)?|exception|"
                 r"bug|bugs|wrong (answer|result|output|value|number)s?|(is|are|was|looks|gives|shows) wrong|"
                 r"incorrect(ly)?)\b", re.I)
ERROR_NAME = re.compile(r"\b[A-Z]\w*(?:Error|Exception)\b")  # case-sensitive: "ValueError", not "error"
HOW_TO = ("how do i", "how can i", "how to", "how should i", "how would i", "how do we", "how can we")
NEED = re.compile(r"^(i|we) (need|want) (a|an|you to|to (build|make|write|create|add|have|get))\b")
SMALL_VERBS = {"rename", "remove", "delete", "move", "run", "commit", "revert", "install", "push"}
# picking one of the options CodeMitra just gave ("go with option 2", "the first idea", "let's do 3")
PICK = re.compile(r"\b(option|idea|approach|choice|number|no\.?) ?#?\d\b|\b(first|second|third|fourth|fifth|last) "
                  r"(one|idea|option|approach)\b|^(go with|let'?s do|lets do|do|pick|take|choose|use) \S+$|"
                  r"^(go with|let'?s (do|go with)|lets (do|go with)|pick|take|choose) (option |idea |#)?\d\b")
# the plan and the docs are edited in place (a small change), not planned first (D-068 step 2b)
DOC_TARGET = re.compile(r"\b(the|our|my|this) (plan|roadmap|todo list|to-?do|readme|docs|notes)\b|"
                        r"\b(plan|readme|notes|todo|tasks|roadmap|changelog)\.md\b")
# a question that names these is about the project (explainer / chat loop), not general knowledge
PROJECT_WORDS = {"this", "our", "code", "codebase", "project", "repo", "repository", "file", "files", "function",
                 "functions", "class", "classes", "method", "test", "tests", "bug", "error", "errors", "module",
                 "script", "here", "mitra", "codemitra", "folder", "game", "app", "commit", "branch", "diff", "logic",
                 "variable", "import", "config", "readme", "traceback", "exception", "fails",
                 "failing", "crash", "crashes", "build", "setup", "kaggle", "we",
                 # "where is the score stored?" asks where in this code, not general knowledge
                 "defined", "implemented", "stored", "handled", "configured", "declared", "initialized",
                 "initialised", "changed", "changes"}


# "ok", "yes", "go" right after a working turn answer CodeMitra's question ("shall I run the tests?"): not small talk
ANSWERS = {"yes", "no", "sure", "ok", "okay", "alright", "go", "do", "please", "proceed", "fine", "done", "ahead",
           "continue", "carry", "on", "start", "now", "let's", "lets", "with", "yep", "yeah", "nope"}


def _small_talk(words: list[str], previous: str) -> bool:
    if not (0 < len(words) <= 6 and all(w in SMALL_TALK for w in words)):
        return False
    working = previous not in ("", "resume") + EVERYDAY
    return not (working and set(words) & ANSWERS)


def _writing(words: list[str], low: str, raw: str) -> bool:
    ws = set(words)
    if ws & WRITING_VERBS:
        # "summarise this module" asks about code; summarising pasted text or a mail is writing
        return not (ws & {"module", "function", "class", "file", "code", "repo", "project", "codebase"}) \
            or "\n" in raw.strip()
    if ws & WRITING_NOUNS and (ws & {"write", "draft", "compose", "send", "reply", "respond", "prepare", "make",
                                     "create", "give", "need", "help", "turn", "convert", "rewrite"}
                              or low.startswith(("a ", "an ", "mail ", "email ", "reply "))):
        if re.search(r"\b(mail|email|message|reply|response|note|summary)s? (function|endpoint|class|test|tests|api|"
                     r"script|module|file|handler|parser|template|model|field|table)\b", low):
            return False  # "add a reply endpoint": code
        if ws & {"prd", "spec", "blog", "article", "essay", "poem", "cv", "sop", "proposal", "memo"}:
            return True  # "write a prd for a chat app": a document about an app, not the app
        # "a mail to my manager ... for a family function" is a mail; "send an email when the test fails" is code
        to_person = re.search(r"\bto (my|the|our|a|an) (manager|team|boss|client|customer|hr|friend|colleagues?|"
                              r"lead|teacher|landlord|professor|recruiter|vendor)\b", low)
        return bool(to_person) or not (ws & {"function", "endpoint", "class", "test", "tests", "api", "script",
                                             "module", "file", "app", "application", "website", "tool", "bot",
                                             "generator", "cli", "service"})
    return False


def project_words(root: Path) -> frozenset:
    """Names in the workspace (files, folders, stems; two levels): a question naming one is about the project."""
    out: set[str] = set()
    try:
        for p in list(Path(root).iterdir())[:200]:
            if p.name.startswith(".") or p.name in ("node_modules", "__pycache__", "venv"):
                continue
            out.update({p.name.lower(), p.stem.lower()})
            if p.is_dir():
                for q in list(p.iterdir())[:100]:
                    out.update({q.name.lower(), q.stem.lower()})
    except OSError:
        pass
    return frozenset(w for w in out if len(w) > 2)


CLI_COMMANDS = ("score", "kaggle", "report", "dashboard", "solve", "night", "harness", "improve", "coach", "cases", "practice", "init",
                "status", "config", "models", "test", "mcp", "logs", "remote")


def terminal_command(text: str) -> str:
    """'codemitra score --remote' typed in the chat: a terminal command (the CLI), not a request. Returns it, or ''."""
    t = " ".join((text or "").strip().strip("`").split())
    m = re.match(r"^\$?\s*(?:code)?mitra\s+(" + "|".join(CLI_COMMANDS) + r")\b[^\n]{0,80}$", t, re.I)
    return t if m else ""


_BARE_KAGGLE = re.compile(r"^/?kaggle(?:\s+(?:status|start|stop|setup|check|use\s+(?:now|when-needed|never)))?$", re.I)


def chat_command(text: str, commands) -> str:
    """Audit 2026-12-10: the chat's own command typed as text: "codemitra kaggle status" (the terminal form) or a bare
    "kaggle status" went to the model as a question. Returns the `/…` form to put in the input box, or ''.
    `commands`: the chat's command words ("/kaggle", "/status", ...). Nothing runs: the user presses Enter."""
    t = " ".join((text or "").strip().strip("`").split())
    m = re.match(r"^\$?\s*(?:code)?mitra\s+(\S.*)$", t, re.I)
    if m:
        rest = m.group(1)
        word = "/" + rest.split()[0].lower()
        return "/" + rest if word in commands and len(rest.split()) <= 4 else ""
    return "/" + t.lstrip("/").lower() if _BARE_KAGGLE.match(t) else ""


_GIT_FILLER = (r"it|this|that|them|everything|all|my|our|the|latest|code|changes|commits|work|now|to|from|into|"
               r"github|git ?hub|origin|remote|repo|repository|main|master|branch|please|up|down|again|new|recent")
_GIT_ASK = re.compile(r"^(?:please\s+|pls\s+|can you\s+|could you\s+|now\s+|ok\s+|okay\s+|lets?\s+|let'?s\s+)*(?:git\s+)?"
                      r"(push|pull)\b((?:\s+(?:" + _GIT_FILLER + r"))*)\s*(?:please)?[.!?]*$", re.I)


def git_command(text: str) -> str:
    """D-099: "push it to github", "pull the latest" → "/push" / "/pull"; anything more ("push the button…") → ''."""
    m = _GIT_ASK.match(" ".join((text or "").strip().split()))
    return f"/{m.group(1).lower()}" if m else ""


_POLITE = r"^(?:please\s+|pls\s+|can you\s+|could you\s+|now\s+|ok\s+|okay\s+|lets?\s+|let'?s\s+|just\s+)*"
_UNDO = re.compile(_POLITE + r"(undo|revert|roll ?back|take (?:it|that|this|those|them) back)\b((?:\s+(?:it|that|this|"
                   r"those|these|them|the|last|latest|change|changes|edit|edits|you|just|made|did|please|now|"
                   r"everything|all|of|your|what|again))*)\s*(?:please)?[.!?]*$", re.I)
_TESTS = re.compile(_POLITE + r"(?:run|rerun|check)\s+(?:the\s+|all\s+(?:the\s+)?|my\s+)?tests?(?:\s+(?:again|now|please))*"
                    r"[.!?]*$", re.I)
_TRY = re.compile(_POLITE + r"(?:run|start|launch|open|try|test)\s+(?:it|this|that|the\s+app|the\s+application|"
                  r"the\s+program|the\s+game|the\s+gui|the\s+ui|the\s+site|the\s+website|the\s+server|the\s+project|"
                  r"the\s+calculator|my\s+app|our\s+app|it\s+out|the\s+code)(?:\s+(?:again|now|please|for\s+me))*"
                  r"[.!?]*$", re.I)


def quick_command(text: str) -> str:
    """D-099 / D-100: a plain request that is one command, run by code with no model call: push / pull, undo
    ("undo that", "revert everything" = /undo all), the tests ("run the tests" = /test), starting the app ("run it",
    "open the app" = /try). Anything more specific stays a request for the model."""
    t = " ".join((text or "").strip().split())
    if git_command(t):
        return git_command(t)
    m = _UNDO.match(t)
    if m:
        return "/undo all" if re.search(r"\b(everything|all)\b", m.group(2) or "", re.I) else "/undo"
    if _TESTS.match(t):
        return "/test"
    if _TRY.match(t):
        return "/try"
    return ""


def is_pasted_spec(raw: str) -> bool:
    """E-125 (live 2026-11-13): a pasted Neon Chomp PRD (300+ lines, Markdown headings) was sorted as writing because
    it names "prd". A long pasted document with several headings, whose first line does not ask to write, rewrite or
    summarise it, describes something to build."""
    lines = [x for x in (raw or "").splitlines() if x.strip()]
    if len(lines) < 15 or sum(1 for x in lines if re.match(r"\s*#{1,4}\s+\S", x)) < 3:
        return False
    first = set(_WORD.findall(lines[0].lower()))
    return not first & (WRITING_VERBS | {"write", "rewrite", "review", "improve", "edit", "fix", "explain",
                                         "check", "critique", "feedback", "what", "how", "why"})


_LEAD = re.compile(r"^(?:(?:please|pls|kindly|now|ok|okay|so|alright|then|also|and|just|hey|mitra|codemitra|"
                   r"lets|let'?s)[,!.]?\s+)*")
_ASK_TO = re.compile(r"^(?:can|could|would|will) you (?:please |pls |also |now |just )*([a-z]+)")
_WANT_TO = re.compile(r"^(?:i|we) (?:need|want|would like|'d like) you to (?:please |also |now |just )*([a-z]+)")
_NEED_NOUN = re.compile(r"^(?:i|we) need (?:a|an|to ([a-z]+))\b")


def instructs(low: str) -> bool:
    """E-272 / E-273 (live 2026-12-16): is the message an instruction to change or build something now, as opposed to
    a question, a musing or a request to talk? Only an instruction goes straight to the planner: "i am just thinking
    if you can install and setup ..." and "i want you to go look at yourself and tell me what would make you complete"
    were sized "big" and planned. Mood, not size: the message opens with a change verb ("build a ...", "please add
    ..."), or asks for one ("can you build ...", "i want you to add ...", "i need a ..."), or says build it now."""
    t = _LEAD.sub("", low.strip())
    verbs = CHANGE_VERBS | SMALL_VERBS
    first = _WORD.findall(t)[:1]
    if first and first[0] in verbs:
        return True
    for rx in (_ASK_TO, _WANT_TO):
        m = rx.match(t)
        if m and m.group(1) in verbs:
            return True
    m = _NEED_NOUN.match(t)
    if m and (m.group(1) is None or m.group(1) in verbs):
        return True
    return bool(BUILD_NOW.search(low))


def _names_code(raw: str, words: list[str], named: set) -> bool:
    """The message points at the project's code (a path, a file or folder name, "the code", "tests")."""
    return bool(any(c in raw for c in "/\\`") or named - GENERIC_NAMES
                or set(words) & {"code", "codebase", "repo", "repository", "project", "file", "files",
                                 "function", "module", "class", "tests", "test"})


def _sized_big(raw: str, words: list[str], verbs: list[str]) -> bool:
    """Several changes, a long request, or a whole app / feature / refactor."""
    return (len(set(verbs)) >= 2 or len(words) > 35 or raw.count("\n") >= 2
            or any(w in BIG_WORDS for w in words))


def is_idea(text: str, kind: str) -> bool:
    """E-272: a message sorted to be talked through (general / question) that is sized like a build: "i am just
    thinking if you can install and setup ... a memory graph". Its answer ends by offering to build; a yes to that
    offer is planned with the discussion (main), not run as one long turn (E-150)."""
    low = " ".join((text or "").lower().split())
    if kind not in ("general", "question") or not low or instructs(low):
        return False
    prose = " ".join(t for t in low.split() if not any(c in t for c in "/\\._`"))
    words = _WORD.findall(prose)
    verbs = [w for w in words if w in CHANGE_VERBS | SMALL_VERBS] + (["make"] if NEED.match(low) else [])
    return _sized_big(text, words, verbs)


def classify(text: str, previous: str = "", project_words: frozenset | set = frozenset()) -> str:
    """`previous`: the kind of the last request (a "make it shorter" after a mail is writing). `project_words`: names
    in the workspace (files, folders), so a question that names one is about the project."""
    raw = (text or "").strip()
    low = " ".join(raw.lower().split())
    if not low:
        return "question"
    if is_resume_question(low):
        return "resume"
    prose = " ".join(t for t in low.split() if not any(c in t for c in "/\\._`"))  # not file names
    words = _WORD.findall(prose)
    short = re.findall(r"[a-z']+", low)
    if _small_talk(short, previous):
        return "chat"
    if previous not in ("", "resume") + EVERYDAY and 0 < len(short) <= 6 and set(short) <= SMALL_TALK | ANSWERS:
        return "small"  # "ok" / "yes go ahead" answers the working turn's question: continue it with its tools
    if previous in ("small", "big") and len(short) <= 15 and FOLLOW_UP.match(low):
        return "small"  # "still not working", "try again", "no, use pytest": keep working on it, with tools
    if previous == "question" and len(short) <= 12 and FOLLOW_UP.match(low) and not CHANGE_VERBS & set(short):
        return "question"  # "why?", "and where is the score kept?": the explainer, building on what it read
    if previous in ("question", "small", "big") and len(short) <= 8 and PICK.search(low) and not low.endswith("?"):
        return "small"  # "go with option 2" after CodeMitra's ideas: build the one you picked, with tools
    if DAILY.match(low):
        return "general"
    named = set(re.findall(r"[a-z0-9_\-]+", low)) & {w.lower() for w in project_words}
    about = bool(any(c in raw for c in "/\\`") or "." in "".join(t for t in low.split() if not t.endswith("."))
                 or set(words) & PROJECT_WORDS or named)
    if IDEAS.match(low):
        return "question" if about else "general"  # ideas about the project: look at it first (explainer)
    if previous == "general" and BUILD_NOW.search(low) and len(short) <= 12:
        return "big"  # "ok lets build it" after talking an idea through: plan it first (with the discussion)
    starts_with_change = bool(words) and words[0] in CHANGE_VERBS
    # "can you fix the crash? think it through" asks for a change, not a discussion
    asks_change = re.search(r"\b(please|can you|could you|and|then)\s+(also\s+)?(" + "|".join(CHANGE_VERBS) + r")\b",
                            low)
    if not BUILD_NOW.search(low) and not starts_with_change and not asks_change and (
            DISCUSS.search(low) or (previous in ("general", "question") and MUSING.match(low))):
        # a new idea is talked through in one answer; only one that names the code reads it first (explainer)
        return "question" if _names_code(raw, words, named) else "general"  # "build it" then plans it
    if previous == "writing" and REFINE.match(low):
        return "writing"
    if is_pasted_spec(raw):
        return "big"  # E-125: a pasted PRD / spec is something to build, not a document to write
    if _writing(words, low, raw):
        return "writing"
    if low.startswith(HOW_TO):
        return "question" if about else "general"  # asks how; "fix it" then does it
    if FAILING.search(low) and not low.startswith(QUESTION_START):
        return "small"  # "the tests are failing, can you check": the loop can run them, the explainer cannot
    verbs = [w for w in words if w in CHANGE_VERBS | SMALL_VERBS] + (["make"] if NEED.match(low) else [])
    if not verbs and not low.startswith(QUESTION_START) and not low.endswith("?") and (
            ERROR_NAME.search(raw) or (BUG.search(low) and (about or re.search(r"\w\(", raw)))):
        return "small"  # audit B3 #4: "mean([]) gives the wrong answer", "I get ZeroDivisionError": the debug flow
    if not verbs:  # a follow-up that points back ("what is option 2 exactly?", "why that?") stays on the project
        back = previous == "question" and re.search(r"\b(option|idea|approach|it|that|those|these|them|one)\b", low)
        return "question" if about or back else "general"
    asks = low.startswith(QUESTION_START) and not low.startswith(("how about", "can you", "could you"))
    if asks and not re.search(r"\b(please|can you|could you|let's|lets)\b", low) and len(set(verbs)) == 1 \
            and low.endswith("?"):
        return "question"  # "what does the fix in X change?" asks; "add a test" does
    if DOC_TARGET.search(low) and len(set(verbs)) == 1 and not set(verbs) & {"build", "implement", "develop"}:
        return "small"  # "update the plan with a level system": edit plan.md, do not plan a new feature
    if len(set(verbs)) == 1 and verbs[0] in SMALL_VERBS:
        return "small"  # "rename paddle to player in the game", "run the tests", "commit the changes"
    big = _sized_big(raw, words, verbs)
    if big and not instructs(low):
        # E-272 / E-273: big but not asked for: talk it through and offer to plan ("yes" then plans it, with the talk)
        return "question" if _names_code(raw, words, named) else "general"
    return "big" if big else "small"
