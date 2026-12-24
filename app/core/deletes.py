"""D-121: the one way CodeMitra deletes (E-349..E-352, E-362, E-363), in the chat and in a build.

    look     what would go (every file, hidden ones and the folder's own Git history too), what else in the project
             uses it, and what has a similar name
    ask      always, also in auto mode and after "yes to all"; with nobody to ask (a night build), nothing is deleted
    move     one rename into `.codemitra/trash/`: everything goes or nothing does, read-only files included
    check    it is really gone; `/undo` moves it back

A script or command that deletes files itself is found by `in_script` / `is_delete_command` and does not run unasked.
A test file that deletes is not looked at (tests clean up after themselves).
"""
from __future__ import annotations

import ast
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.core import tools as T
from app.plural import counted

MAX_COUNT = 20_000        # files counted in a folder; more are "over 20,000"
MAX_LOOK = 3000           # project files searched for a use of what is deleted
MAX_LOOK_BYTES = 500_000
_CODE = (".py", ".pyi", ".js", ".ts", ".tsx", ".jsx", ".html", ".toml", ".cfg", ".ini", ".json", ".yml", ".yaml",
         ".sh", ".ps1", ".bat")
_PLAIN = {"the", "a", "an", "this", "that", "my", "our", "old", "whole", "entire", "all", "of", "it", "app", "folder", "file",
          "directory", "dir", "project", "completely", "fully", "please", "now", "for", "me", "too", "from", "disk"}
_OURS = {".git", ".codemitra", ".mitra"}


@dataclass
class Ask:
    """What the user is asked about: a delete of ours, or a script / command that deletes by itself."""
    what: str                       # "calculator/" or "tools/clean.py"
    kind: str = "folder"            # file | folder | script
    path: str = ""                  # absolute
    files: int = 1
    history: bool = False           # the folder has its own Git history
    used_by: list[str] = field(default_factory=list)  # "calculator_app/html/backend.py:116"
    similar: list[str] = field(default_factory=list)  # "calculator_app/"
    lines: list[str] = field(default_factory=list)    # a script's deleting lines

    def size(self) -> str:
        if self.kind != "folder":
            return ""
        n = f"over {MAX_COUNT:,} files" if self.files > MAX_COUNT else counted(self.files, "file")
        return n + (", with its own Git history" if self.history else "")

    def detail(self) -> list[str]:
        """The lines above the question."""
        if self.kind == "script":
            return ["It deletes files by itself:", *(f"  {x}" for x in self.lines[:5]),
                    "What it deletes may not all come back with /undo."]
        out = [self.path + (f" · {self.size()}" if self.size() else "")]
        if self.used_by:
            more = f" and {len(self.used_by) - 3} more" if len(self.used_by) > 3 else ""
            out.append(f"⚠ still used by {', '.join(self.used_by[:3])}{more}: that may stop working")
        if self.similar:
            out.append(f"Not touched: {', '.join(self.similar[:3])} (similar name)")
        out.append("/undo brings it back.")
        return out

    def question(self) -> str:
        return f"Run {self.what}?" if self.kind == "script" else f"Delete {self.what}?"


# ── look ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _is_link(p: Path) -> bool:
    return p.is_symlink() or bool(getattr(p, "is_junction", lambda: False)())


def _words(name: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", re.sub(r"\.\w+$", "", name.lower())) if w]


def similar(full: Path) -> list[str]:
    """Names beside it that hold all its words, or the other way round: calculator and calculator_app."""
    mine, out = set(_words(full.name)), []
    try:
        beside = sorted(full.parent.iterdir())
    except OSError:
        return []
    for p in beside:
        other = set(_words(p.name))
        if p == full or p.name.startswith(".") or p.is_dir() != full.is_dir() or not mine or not other:
            continue
        if mine <= other or other <= mine:
            out.append(p.name + ("/" if p.is_dir() else ""))
    return out


def used_by(root: Path, full: Path) -> list[str]:
    """Code outside it that imports it or names its path, as path:line (the first use in each file)."""
    name = full.name
    stem = re.escape(name if full.is_dir() else full.stem)
    pats = [rf"^\s*from\s+(?:[\w.]*\.)?{stem}(?:\.[\w.]+)?\s+import\b", rf"^\s*import\s+(?:[\w.]+\.)?{stem}\b",
            rf"^\s*from\s+[\w.]+\s+import\s+(?:.*,\s*)?{stem}\b"]
    if not full.is_dir() and full.suffix not in (".py", ".pyi"):
        pats = []
    pats.append(rf"(?<![\w-]){re.escape(name)}[/\\]" if full.is_dir() else rf"(?<![\w.-]){re.escape(name)}(?![\w-])")
    rx, out = re.compile("|".join(pats)), []
    for n, f in enumerate(T.walk_files(root)):
        if n > MAX_LOOK:
            break
        if f.suffix.lower() not in _CODE or f == full or full in f.parents:
            continue
        try:
            if f.stat().st_size > MAX_LOOK_BYTES:
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if rx.search(line):
                    out.append(f"{f.relative_to(root).as_posix()}:{i}")
                    break
        except OSError:
            continue
    return out


def look(ws: T.Workspace, path: str) -> Ask:
    raw = (path or "").strip().strip("\"'")
    if not raw or raw in (".", "./", ".\\"):
        raise T.ToolError("Say which file or folder to delete; the whole project is never deleted.")
    full = ws.path(raw)
    if full == ws.root:
        raise T.ToolError("The whole project is never deleted.")
    if _OURS & set(full.relative_to(ws.root).parts):
        raise T.ToolError(f"'{raw}' belongs to Git or to CodeMitra; it is not deleted.")
    given = Path(raw) if Path(raw).is_absolute() else ws.root / raw
    if _is_link(given):
        raise T.ToolError(f"'{raw}' is a link to another place; CodeMitra does not delete links.")
    if not full.exists():
        raise T.ToolError(f"'{raw}' does not exist." + ws.suggest(raw))
    ws.check_writable(full)
    rel = ws.rel(full)
    if full.is_file():
        return Ask(rel, "file", str(full), used_by=used_by(ws.root, full), similar=similar(full))
    n = 0
    for _dir, _dirs, files in os.walk(full):
        n += len(files)
        if n > MAX_COUNT:
            break
    return Ask(rel + "/", "folder", str(full), files=n, history=(full / ".git").exists(),
               used_by=used_by(ws.root, full), similar=similar(full))


# ── ask, move, check ──────────────────────────────────────────────────────────────────────────────────────────

def allowed(ws: T.Workspace, ask: Ask) -> None:
    """Raises ToolError unless the user says yes to exactly this."""
    if ws.before_delete is None:
        raise T.ToolError(f"Nothing was deleted: {ask.what} needs the user's yes and nobody is here to ask. Leave it, "
                          "go on with the rest, and say it is still to be deleted.")
    answer = str(ws.before_delete(ask) or "no")
    if answer != "yes":
        why = answer.split(":", 1)[1].strip() if ":" in answer else ""
        raise T.ToolError("Nothing was deleted: the user said no." + (f" {why}" if why else "")
                          + ("" if why.startswith("They meant") else " Do not try another way to delete it."))


def _trash(root: Path, full: Path) -> Path:
    base = root / ".codemitra" / "trash"
    base.mkdir(parents=True, exist_ok=True)
    ignore = base / ".gitignore"
    if not ignore.exists():  # an older project's .codemitra/.gitignore does not know this folder
        ignore.write_text("*\n", encoding="utf-8")
    stamp, n = time.strftime("%Y%m%d-%H%M%S"), 0
    while True:
        slot = base / (stamp + (f"-{n}" if n else ""))
        try:
            slot.mkdir()
            return slot / full.name
        except FileExistsError:
            n += 1


def delete(ws: T.Workspace, path: str) -> str:
    """The `delete_file` tool."""
    ask = look(ws, path)
    allowed(ws, ask)
    full = Path(ask.path)
    before = None
    if ask.kind == "file":
        try:
            before = full.read_bytes().decode("utf-8") if full.stat().st_size <= 1_000_000 else None
        except (OSError, UnicodeDecodeError):
            before = None
    dest = _trash(ws.root, full)
    try:
        os.rename(full, dest)
    except OSError as exc:
        try:
            dest.parent.rmdir()
        except OSError:
            pass
        raise T.ToolError(f"Nothing was deleted: Windows or another program holds {ask.what} open ({exc.strerror or exc}). "
                          "Tell the user to close what uses it (an editor, a terminal in that folder), then try again."
                          ) from None
    if os.path.lexists(full):
        raise T.ToolError(f"{ask.what} is still there after the delete. Tell the user.")
    if ws.journal is not None:
        ws.journal.append({"kind": "create_file", "path": str(full), "existed": True, "before": before, "after": None,
                           "via": "delete", "trash": str(dest), "files": ask.files, "folder": ask.kind == "folder"})
    ws.changed.add(ask.what.rstrip("/"))
    size = f" ({ask.size()})" if ask.size() else ""
    out = f"Deleted {ask.what}{size}. Checked: it is gone, hidden files too. /undo brings it back."
    if ask.used_by:
        out += (f"\nStill used by: {', '.join(ask.used_by[:8])}. Tell the user what stops working; do not delete or "
                "change those without asking.")
    return out


def put_back(entry: dict) -> bool:
    """Undo one delete; False when the entry is not one. Raises OSError with a plain reason when it cannot."""
    if not entry.get("trash"):
        return False
    src, dest = Path(entry["trash"]), Path(entry["path"])
    if not src.exists():
        raise OSError(f"`{src}` is no longer there, so `{dest.name}` cannot come back")
    if dest.is_dir() and not any(p for p in dest.rglob("*") if not p.is_dir()):
        for d in sorted((p for p in dest.rglob("*")), key=lambda p: len(p.parts), reverse=True):
            d.rmdir()
        dest.rmdir()  # an empty folder of the same name is in the way
    if os.path.lexists(dest):
        raise OSError(f"`{dest}` exists again; the deleted one is kept in `{src}`")
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.rename(src, dest)
    try:
        src.parent.rmdir()
    except OSError:
        pass
    return True


# ── scripts and commands that delete ──────────────────────────────────────────────────────────────────────────

_EXES = {"rm", "del", "erase", "rmdir", "rd", "remove-item", "ri", "unlink", "shred"}
_IN_TEXT = re.compile(r"(?:^|[\s\"'&|;(])(?:rm\s+-|rm\s+\S|del\s+[/\w]|erase\s+\S|rmdir\s|rd\s+/|remove-item\b)", re.I)
_METHODS = {"rmtree", "unlink", "rmdir", "removedirs", "send2trash"}
_BARE = {"rmtree", "remove", "unlink", "rmdir", "removedirs", "send2trash"}


def is_delete_command(command: str) -> bool:
    """`rm x`, `del x`, `cmd /c rmdir x`, `powershell Remove-Item x`."""
    words = [w.strip("\"'").lower() for w in (command or "").split()]
    if not words:
        return False
    exe = re.sub(r"\.exe$", "", re.split(r"[/\\]", words[0])[-1])
    if exe in _EXES:
        return True
    return exe in ("cmd", "powershell", "pwsh", "bash", "sh") and any(w in _EXES for w in words[1:])


def in_script(text: str) -> list[str]:
    """The lines of a Python script that delete files, as "5: shutil.rmtree(...)"."""
    rows = (text or "").splitlines()
    try:
        tree = ast.parse(text or "")
    except (SyntaxError, ValueError):
        return []  # it does not run either
    bare = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
            and n.module in ("os", "shutil", "send2trash") for a in n.names if a.name in _BARE}
    os_names = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
                if a.name == "os"}
    hits = set()
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        if isinstance(f, ast.Name) and f.id in bare:
            hits.add(n.lineno)
        elif isinstance(f, ast.Attribute):
            owner = f.value.id if isinstance(f.value, ast.Name) else ""
            if f.attr in _METHODS or (f.attr == "remove" and owner in os_names):
                hits.add(n.lineno)
            elif f.attr in ("system", "popen", "run", "call", "check_call", "check_output", "Popen"):
                for a in n.args[:1]:
                    words = ([a.value] if isinstance(a, ast.Constant) and isinstance(a.value, str) else
                             [e.value for e in getattr(a, "elts", []) if isinstance(e, ast.Constant)
                              and isinstance(e.value, str)])
                    said = " ".join(words)
                    if is_delete_command(said) or _IN_TEXT.search(said):
                        hits.add(n.lineno)
    return [f"{i}: {rows[i - 1].strip()[:110]}" for i in sorted(hits)]


def script_of(command: str, root: Path) -> Path | None:
    """The project's Python file a command runs (`python x.py`, `python -m x`), or None."""
    from app.agents import shell as S
    try:
        parts = S._split_command(command or "")
    except ValueError:
        return None
    if not parts or not re.match(r"(?i)^(python|python3|py|uv)(\.exe)?$", re.split(r"[/\\]", parts[0])[-1]):
        return None
    for i, a in enumerate(parts[1:], 1):
        if a == "-m" and i + 1 < len(parts):
            p = Path(root) / (parts[i + 1].replace(".", "/") + ".py")
            return p if p.is_file() else None
        if a.lower().endswith(".py"):
            p = Path(a) if Path(a).is_absolute() else Path(root) / a
            return p if p.is_file() else None
    return None


def check_script(ws: T.Workspace, file: Path) -> None:
    """Before a script runs: one that deletes files runs only after the user's yes (raises ToolError)."""
    try:
        lines = in_script(file.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return
    if not lines:
        return
    try:
        name = file.resolve().relative_to(ws.root).as_posix()
    except ValueError:
        name = str(file)
    try:
        allowed(ws, Ask(name, "script", str(file), lines=lines))
    except T.ToolError as exc:
        raise T.ToolError(f"{name} was not run: it deletes files ({lines[0]}). {exc} To delete a file or folder, use "
                          "delete_file.") from None


USE_TOOL = ("✗ Not run: use the delete_file tool with the path (a file or a whole folder). It asks the user, and /undo "
            "brings it back.")


# ── a request to delete ───────────────────────────────────────────────────────────────────────────────────────

_ASKED = re.compile(r"^\W*(?:(?:ok(?:ay)?|yes|now|then|so|please|just|can you|could you|will you|go ahead and|i want "
                    r"(?:you )?to|let'?s)[\s,]+)*(?:delete|remove|erase|get rid of)\s+(.+)", re.I | re.S)
_PART_OF = re.compile(r"\b(from|in|inside|within|lines?|function|method|class|button|import|comment|text|word|bug|"
                      r"error|warning|feature|column|row)\b", re.I)


def asked_for(text: str, root: Path) -> list[str] | None:
    """The project's files and folders a request to delete can mean ("delete the calculator app" → calculator/ and
    calculator_app/); None when it is no such request (removing a line or a feature is an edit)."""
    m = _ASKED.match(text or "")
    if not m:
        return None
    what = m.group(1).strip().splitlines()[0]
    exact, near = [], []
    root = Path(root)
    for w in re.findall(r"[\w./\\-]+", what):
        as_a_name = bool(re.search(r"[/\\._-]", w.strip(".")))  # "calculator" in "the calculator app" is only a word
        w = w.replace("\\", "/").strip("./")
        if w and as_a_name and (root / w).exists():
            w += "/" if (root / w).is_dir() else ""
            exact += [w] if w not in exact else []
    if exact:
        return exact
    if _PART_OF.search(what):
        return None
    said = set(_words(re.sub(r"\.\w+\b", "", what)))
    loose = set()  # every word that is part of a found name
    try:
        for p in sorted(root.iterdir()):
            words = set(_words(p.name))
            if p.name.startswith(".") or not words:
                continue
            if words <= said or (words & said and words - said <= _PLAIN):
                loose |= words
                near.append(p.name + ("/" if p.is_dir() else ""))
    except OSError:
        return None
    if said - loose - _PLAIN:
        return None  # "delete the calculator history": something else is meant, the model reads the request
    return near or None


def chosen(text: str, pending: list[str]) -> list[str]:
    """Your answer to "which one?": "the calculator folder, not calculator_app" → calculator/; [] when it is no answer."""
    t = (text or "").lower()
    if not pending or "?" in t or re.search(r"\b(neither|none|nothing|cancel|stop|don'?t|do not|wait|never ?mind)\b", t):
        return []
    if re.search(r"\b(both|all of (them|it)|all)\b", t):
        return list(pending)
    names = {p.rstrip("/").lower(): p for p in pending}
    token = r"([\w./\\-]*\w)"
    kept = {w.replace("\\", "/") for w in re.findall(rf"\b(?:not|keep|except|leave|but)\s+(?:the\s+)?{token}", t)}
    said = {w.replace("\\", "/") for w in re.findall(token, t)}
    pick = [p for n, p in names.items() if n in said and n not in kept]
    if not pick and kept & set(names):
        pick = [p for n, p in names.items() if n not in kept]
    if not pick:
        for i, word in enumerate((r"1|1st|first", r"2|2nd|second", r"3|3rd|third")[:len(pending)]):
            if re.search(rf"\b(?:{word})\b", t):
                pick.append(pending[i])
    return pick


def offered(answer: str, root: Path) -> list[str]:
    """What a yes deletes after "Do you want me to remove the calculator/ folder and keep only calculator_app/?"."""
    asks = [s for s in re.split(r"(?<=[.!?])\s+|\n+", re.sub(r"[*`]", "", answer or ""))
            if s.rstrip().endswith("?")]
    if not asks or not re.search(r"\b(delete|remove|erase)\b", asks[-1], re.I) or _PART_OF.search(asks[-1]):
        return []
    ask = asks[-1].replace("\\", "/")
    kept = {k.rstrip("/") for k in re.findall(r"\b(?:keep|not|leave)\s+(?:only\s+|just\s+)?(?:the\s+)?([\w./-]*[\w/])", ask, re.I)}
    out = []
    for w in re.findall(r"[\w./-]*[\w/]", ask):
        name = w.strip("./") if not w.startswith("/") else ""
        if name and re.search(r"[/._-]", w.strip(".")) and name not in kept and (Path(root) / name).exists():
            name += "/" if (Path(root) / name).is_dir() else ""
            out += [name] if name not in out else []
    return out


_SAYS_GONE = re.compile(r"\b(?:(?:has|have|had) been (?:\w+ )?(?:deleted|removed|erased)|(?:is|are|was|were) (?:now |\w+ly )?"
                        r"(?:deleted|removed|gone)|i(?:'ve| have)? (?:\w+ly )?(?:deleted|removed|erased))\b|"
                        r"^\W*(?:\w+ly )?(?:deleted|removed|erased)\b", re.I)
_NOT_GONE = re.compile(r"\b(not|n't|nothing|no longer|unable|will|would|should|once|after|before|if|when|let me|cannot)\b|"
                       r"\?\s*$", re.I)


def says_deleted(text: str) -> list[str]:
    """The sentences that say something was deleted."""
    from app.core import grounding
    return [s for s in grounding._sentences((text or "").replace("’", "'")) if _SAYS_GONE.search(s) and not _NOT_GONE.search(s)]


def still_there(text: str, root: Path) -> list[tuple[str, str]]:
    """(sentence, path) for every "X has been deleted" whose X is still on the disk (live 2026-12-24: "The calculator/
    folder has been deleted successfully", with no tool called). A line removed from a file is an edit, not this."""
    out = []
    for s in says_deleted(text):
        if _PART_OF.search(s):
            continue
        named = [w.strip("./") for w in re.findall(r"[\w./\\-]*\w/?", s) if re.search(r"[/\\._]", w.strip("."))]
        real = [w for w in named if w and (Path(root) / w).exists()]
        if real and len(real) == len(named):  # "Deleted a/, b/ is untouched" names one that is gone: true
            out.append((s, real[0]))
    return out


def still_there_note(found: list[tuple[str, str]]) -> str:
    return (f"[CodeMitra: you said `{found[0][1]}` was deleted, but it is still on the disk: nothing deleted it. Call "
            "delete_file for it now if the user asked for that; if not, tell the user plainly it was not deleted.]")


def done_note(results: list[str]) -> str:
    return ("[CodeMitra: delete_file has run for this request:\n" + "\n".join(results) + "\nTell the user this result in "
            "one or two plain sentences, and what still uses it if it says so. Change nothing else and call no tool.]")


def request_note(found: list[str]) -> str:
    return (f"[CodeMitra: the user asks to delete something, and {' and '.join(found)} fit what they said. Do not "
            "choose and delete nothing yet: ask which one they mean, in one short question, and stop there.]")
