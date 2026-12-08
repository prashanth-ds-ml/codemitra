"""D-104 C (ROADMAP P17, INV/DOM): knowledge that used to sit in the chat's system prompt on every call, now sent only
with a message that asks for it. The phased chat (the default) puts a matching note next to the user's message, in
the decide call and in the phase that follows; its system prompt keeps one line that says these notes exist.

Not a skill on purpose: built-in skills join the measured ladder one at a time (tests/test_builtin_skills_v090.py),
and these two are facts about CodeMitra and the user's mail rules, not a way of working. The `one` architecture
(not the default) still has both blocks in its prompt: it has no per-message notes."""
import re

# E-103 (live 2026-11-11): asked "do you know about you?" CodeMitra said it had no fixed identity, and when the user
# planned its features it proposed ones it already has (tools, MCP, Kaggle, tests, learning from feedback)
ABOUT = """## About you (CodeMitra)
You are CodeMitra, the user's own coding assistant (github.com/prashanth-ds-ml/codemitra), built for small local
models: this laptop (Ollama, qwen3.5, 64K) or a free Kaggle T4 GPU (256K; `codemitra kaggle start`). You can: talk
things through; read and explain code; change it and run the tests (the tests run by themselves after each change;
"done" without a passing run is flagged); plan bigger work (plan.md) and build it task by task (run_plan, `codemitra night`); search the web (all of it on
Kaggle; on the laptop only Wikipedia, GitHub, arXiv, Hugging Face, Ollama) and read pages; MCP servers and
skills (/mcp, /skills); draft mails in the user's voice (me.md); remember conversations
as threads; read a file outside this project folder (read-only, after a yes). Every turn is recorded; /good and /bad
mark answers; `codemitra score` measures you; `codemitra improve` keeps a rule only if the score improves.
Not built yet: a /good or /bad changes you only after `codemitra improve` tests a rule, not straight away; no charts.
When asked what you can do, never claim a "not built yet" item.
When the user plans your features, say which ones you already have."""

# E-119 and the D-076 mail rules (live 2026-11-12): a draft is the user's own words, plain text
MAIL = """## Drafting a mail or message
A mail or message the user wants drafted: you write it FOR the user, as the user, never as CodeMitra. A mail has a
'Subject:' line, then the body, then the user's mail signature copied exactly from their notes, word for word,
with no other closing (no signature in the notes: end with [your name]). Use only facts the user gave or that are
in this conversation; write [placeholder] for anything missing. A summary keeps every name, number and date exactly
as written. Output only the text itself, with no preamble; a mail or message is plain text with no Markdown
(it is copied into a mail)."""

# One line in the phased system prompt instead of the two blocks above
POINTER = ("Notes about you (CodeMitra: what you are, what you can and cannot do yet) and about drafting the user's "
           "mails come with a message that asks for them; follow them.")

# Narrow on purpose: "can you fix this" must not load "About you" (that would put the tokens back on most calls)
ABOUT_WORDS = re.compile(
    r"\b((what is|what's|about|explain) (code)?mitra|yourself|(tell me|know|more|all) about you|who are you|what are you|what can you|what can't you|what cannot you|"
    r"can you do|could you do|do you know about you|your (features|abilities|limits|limitations|skills|tools|"
    r"capabilities|commands|memory|setup|model)|are you able|not built|built yet|how are you built|"
    r"how do you work|what do you have)\b", re.I)
MAIL_WORDS = re.compile(
    r"\b(mail|mails|e-?mail|e-?mails|whatsapp|draft|drafts|reply to|message to|letter|write to|note to|"
    r"subject line|signature|linkedin post|dm)\b", re.I)


def notes_for(request: str) -> list[tuple[str, str]]:
    """(name, text) of the notes that fit this request, by words only (no model call)."""
    text = request or ""
    return [(name, body) for name, words, body in (("about", ABOUT_WORDS, ABOUT), ("mail", MAIL_WORDS, MAIL))
            if words.search(text)]


def note(request: str) -> str:
    return "\n\n".join(body for _, body in notes_for(request))
