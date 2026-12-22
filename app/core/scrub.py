"""Replace secrets with *** before text is logged, shown or sent to a model.

Pattern-based, so it is a safety net, not a guarantee: it catches the common
key formats and NAME=value pairs whose name says "secret".
"""

from __future__ import annotations

import re

MASK = "***"

# Words that mark a name (env var, dict key, JSON key) as holding a secret.
_SECRET_WORDS = ("key", "token", "secret", "password")

# Known token formats. Order matters: the PEM block goes first so its body is
# masked as one piece, and sk-ant- before the shorter sk- form.
_TOKEN_PATTERNS = [
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        re.DOTALL,
    ),
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    # audit #9: these were only in share.py; now one list (share.py imports it)
    re.compile(r"\bKGAT_[A-Za-z0-9]{10,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
]
TOKEN_PATTERNS = _TOKEN_PATTERNS  # the known key formats, also for share.py

# "Bearer <token>": keep the word so the reader still sees what was there.
_BEARER = re.compile(r"\b(Bearer\s+)[A-Za-z0-9._~+/\-]+=*", re.IGNORECASE)

_NAME = r"[A-Za-z0-9_.\-]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Za-z0-9_.\-]*"

# NAME=value / NAME: value (env files, YAML, shell). The value must be a literal
# (quoted string or a bare word that is not a call or attribute), so code such as
# `api_key = self.key` or `token = get_token()` is left alone.
_ASSIGN = re.compile(
    r"(?i)\b(" + _NAME + r")(\s*[=:]\s*)"
    r"(\"[^\"\n]*\"|'[^'\n]*'|(?![A-Za-z_][\w.]*\s*[(.\[])[^\s\"',;(){}\[\]<>]+(?=[\s,;)}\]]|$))"
)

# "name": "value" in JSON.
_JSON_PAIR = re.compile(r"(?i)(\"" + _NAME + r"\"\s*:\s*)\"[^\"\n]*\"")


_IDENT = re.compile(r"[A-Za-z_]\w*")

# E-313: secrets as they are typed in a command (`! <command>` is logged). Each is (before the secret, the secret).
_VALUE = r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s\"']+)"
_TYPED = [
    re.compile(r"(?i)(--(?:[\w-]*-)?(?:password|passwd|passphrase|token|secret|api-?key|access-?key)(?:[ \t]+|=))" + _VALUE),
    re.compile(r"(\b(?:[A-Z0-9]+_)+(?:PASS|PASSWD|PWD|PASSPHRASE)=)" + _VALUE),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.\-]*://[^\s:/@\"']*:)([^\s@/\"']+)(?=@)"),                  # postgres://user:pw@host
    re.compile(r"(\bcurl\b[^\n]*?\s(?:-u|--user)[ =]?[\"']?[^\s:\"']+:)([^\s\"']+)"),
    re.compile(r"(\bmysql(?:dump|admin)?\b[^\n]*?\s-p)([^\s\"']+)"),
    re.compile(r"(?i)(\b(?:x-[\w-]*(?:key|token|secret)|api-key|private-token)[ \t]*:[ \t]*)(?=[^\s\"']*\d)([^\s\"']+)"),
    re.compile(r"(?i)(\bauthorization[\"']?\s*[:=]\s*[\"']?basic\s+)([A-Za-z0-9+/]+=*)"),
]
# after `--token` in a sentence or a help text: a word, a placeholder or a variable, not a secret
_NOT_SECRET = re.compile(r"[$%<{\[(\-*].*|[A-Z_]+[\]\)]?|\d{1,9}|(?:to|is|and|or|for|in|with|the|a|an|as|if|when|from|"
                         r"on|flag|option|argument|value|instead|was|must|can|are|not)[.,;:]?|True|False|None|true|false|"
                         r"null", re.S)


def _mask_typed(m: re.Match) -> str:
    value = m.group(2)
    quote = value[0] if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0] else ""
    if _NOT_SECRET.fullmatch(value.strip("\"'")) or not value.strip("\"'"):
        return m.group(0)
    return m.group(1) + quote + MASK + quote


def _is_secret_name(name: str) -> bool:
    low = name.lower()
    return any(word in low for word in _SECRET_WORDS)


# E-283: an exception's name is not a secret's name (`KeyError: 'quantity'`, `KeyboardInterrupt: ...`).
_EXCEPTION_NAME = re.compile(r"[A-Za-z_.]*(?:Error|Exception|Warning|Interrupt)")


def _mask_assign(m: re.Match) -> str:
    value = m.group(3)
    if _EXCEPTION_NAME.fullmatch(m.group(1)):
        return m.group(0)
    # Keep quotes so the line still parses the same way.
    if value[:1] in "\"'" and len(value) >= 2:
        return m.group(1) + m.group(2) + value[0] + MASK + value[0]
    if value in ("True", "False", "None", "null", "true", "false", MASK):
        return m.group(0)
    # Short numbers are counts and limits (`max_tokens=4096`), not secrets.
    if value.isdigit() and len(value) < 10:
        return m.group(0)
    # In code (lower/mixed-case names) a bare short identifier is a variable or a
    # type hint (`token: str`, `key = default_key`), not a secret. Env-style
    # UPPER names keep the strict rule: any bare value is masked.
    if not m.group(1).isupper() and _IDENT.fullmatch(value) \
            and not (len(value) >= 16 and any(c.isdigit() for c in value)):
        return m.group(0)
    return m.group(1) + m.group(2) + MASK


def scrub(text: str) -> str:
    """Return `text` with secrets replaced by ***."""
    if not text:
        return text
    for pattern in _TOKEN_PATTERNS:
        text = pattern.sub(MASK, text)
    text = _BEARER.sub(lambda m: m.group(1) + MASK, text)
    text = _JSON_PAIR.sub(lambda m: m.group(1) + '"' + MASK + '"', text)
    text = _ASSIGN.sub(_mask_assign, text)
    for pattern in _TYPED:
        text = pattern.sub(_mask_typed, text)
    return text


def secret_spans(text: str) -> list[dict]:
    """D-086 #9: secrets in text that is about to be SENT to a remote model, as PIIMiddleware matches
    ({type, value, start, end}). Stricter than scrub(): only known token formats, Bearer values and env-style
    UPPER_CASE assignments (.env lines), never code like `token = "abc"` in a test the model has to read."""
    if not text:
        return []
    out: list[dict] = []
    for pattern in _TOKEN_PATTERNS:
        out += [{"type": "secret", "value": m.group(0), "start": m.start(), "end": m.end()}
                for m in pattern.finditer(text)]
    for m in _BEARER.finditer(text):
        out.append({"type": "secret", "value": m.group(0)[len(m.group(1)):], "start": m.start() + len(m.group(1)),
                    "end": m.end()})
    for m in _ASSIGN.finditer(text):
        if m.group(1).isupper() and _mask_assign(m) != m.group(0):
            value = m.group(3).strip("\"'")
            if value:
                start = m.start(3) + (1 if m.group(3)[:1] in "\"'" else 0)
                out.append({"type": "secret", "value": value, "start": start, "end": start + len(value)})
    out.sort(key=lambda x: x["start"])
    kept, end = [], -1
    for x in out:  # overlapping matches (a token inside an assignment) count once
        if x["start"] >= end:
            kept.append(x)
            end = x["end"]
    return kept


def scrub_obj(obj):
    """Scrub every string inside dicts/lists/tuples; blank values under secret-looking keys.

    Returns a new object; the input is not changed.
    """
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, dict):
        out = {}
        for key, value in obj.items():
            # Only strings are blanked: numbers under such keys are counts
            # (`prompt_tokens`), and nested dicts/lists are walked instead.
            if isinstance(key, str) and _is_secret_name(key) and isinstance(value, str) and value:
                out[key] = MASK
            else:
                out[key] = scrub_obj(value)
        return out
    if isinstance(obj, list):
        return [scrub_obj(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(scrub_obj(v) for v in obj)
    return obj


# E-191: model-written code (tests, scripts) ran with the user's whole environment, so a test could read
# KAGGLE_KEY or GITHUB_TOKEN. Children started for the model get the environment without these.
_SECRET_ENV_PREFIXES = ("KAGGLE_", "GH_", "GITHUB_", "OPENAI_", "ANTHROPIC_", "OPENROUTER_", "NVIDIA_", "HF_",
                        "HUGGING", "AWS_", "AZURE_", "GOOGLE_", "GEMINI_", "MISTRAL_", "GROQ_", "COHERE_",
                        "CODEMITRA_REMOTE", "CODEMITRA_KAGGLE")
_SECRET_ENV_WORDS = ("key", "token", "secret", "password", "passwd", "credential", "auth")
_KEEP_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA",
             "LOCALAPPDATA", "WINDIR", "PROGRAMFILES", "PROGRAMDATA"}


def is_secret_env(name: str) -> bool:
    up, low = name.upper(), name.lower()
    if up in _KEEP_ENV:
        return False
    return up.startswith(_SECRET_ENV_PREFIXES) or any(w in low for w in _SECRET_ENV_WORDS)


def _url_has_path(value: str) -> bool:
    """`https://x.trycloudflare.com/<token>` has a path; `http://127.0.0.1:11434` and `localhost:11434/` do not."""
    from urllib.parse import urlsplit
    v = str(value or "").strip()
    return bool(urlsplit(v if "://" in v else "http://" + v).path.strip("/"))


def child_env(base: dict | None = None, **extra: str) -> dict:
    """The environment for a process that runs code the model wrote: `base` (default os.environ) without secrets."""
    import os
    env = {k: v for k, v in (os.environ if base is None else base).items() if not is_secret_env(k)}
    host = next((k for k in env if k.upper() == "OLLAMA_HOST"), None)
    if host and _url_has_path(env[host]):  # audit #8: a Kaggle URL carries its token as the path
        del env[host]
    env.update(extra)
    return env
