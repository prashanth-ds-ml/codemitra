"""The core loop's tools (M1): small, workspace-confined, built for small models.

    list_files · read_file · search · write_file · edit_file · run_tests · finish

Rules the tools enforce (not the prompt):
- every path stays inside the workspace (fail closed, E-003);
- a file must be read before it is edited, and it must not have changed since (dsh fs-observation-policy);
- `tests/` is read-only: the builder makes tests pass, it never edits them;
- edit_file matches exactly first, then ignoring indentation and trailing spaces (forgiving match);
- test output is trimmed to head + tail for the model; the full output is saved to a file (spill policy).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".codemitra", ".mitra", ".mypy_cache",
             ".ruff_cache", "dist", "build"}
MAX_READ_LINES = 400
MAX_OUTPUT_CHARS = 4000
TEST_TIMEOUT_S = 120


class ToolError(Exception):
    """A mistake the model can fix; the message is sent back as the tool result."""


@dataclass
class Workspace:
    root: Path
    test_command: str = "python -m pytest -q"
    read_only: tuple[str, ...] = ("tests",)
    seen: dict[str, float] = field(default_factory=dict)  # path -> mtime when last read or written
    spill_dir: Path | None = None
    changed: set[str] = field(default_factory=set)
    # before_write(rel, old_text_or_None, new_text): raise ToolError to refuse (the chat's ask mode uses it)
    before_write: object = None
    # D-121: (deletes.Ask) -> "yes" or "no: <why>", asked before anything is deleted; None = nobody to ask: no delete
    before_delete: object = None
    journal: list | None = None  # undo entries in the /undo format, when the caller wants them
    # must-have 12: (absolute path) -> bool, asked before reading anything outside the project; None = never
    before_read_outside: object = None
    allowed_outside: set = field(default_factory=set)  # folders the user allowed this session (asked once each)
    python: str = ""  # E-132: the Python its tests use when the caller knows it (the benchmark's own)
    pythonpath: str = ""  # D-100: a folder its tests import from too (the workspace root of a project in it)
    test_timeout_s: int = 0  # E-327: a shorter limit for the chat's own quick check; 0 = TEST_TIMEOUT_S
    rules_given: set = field(default_factory=set)  # D-109 C1: project rules already given (the chat clears it per turn)

    def __post_init__(self):
        self.root = Path(self.root).resolve()

    def read_path(self, rel: str) -> Path:
        """A path to READ: inside the project as `path()`; outside it only after the user says yes (read-only,
        must-have 12). Secret files are never read, inside or out."""
        raw = (rel or "").strip().strip("\"'")
        try:
            if raw.startswith("~") and callable(self.before_read_outside):
                raise ToolError("a home path")  # path() would read '~/x' as a folder named ~ in the project
            full = self.path(rel)
        except ToolError:
            if not callable(self.before_read_outside):
                raise
            p = Path(os.path.expanduser(raw))
            full = (p if p.is_absolute() else self.root / p).resolve()
            if self._inside(full) is not None:
                raise
            if is_secret_path(full):
                raise ToolError(f"'{raw}' looks like a secret (keys, tokens, passwords): CodeMitra never reads it.") \
                    from None
            if not full.exists():
                raise ToolError(f"'{raw}' does not exist." + self.suggest(raw)) from None
            # a yes covers the files directly in that folder, never its subfolders; in the home folder or a drive
            # root only that one file (review: one yes in ~ opened every project and AppData)
            folder = full if full.is_dir() else full.parent
            broad = folder == Path.home().resolve() or folder == Path(folder.anchor)
            key = full if broad else folder
            if key not in self.allowed_outside:
                if not self.before_read_outside(str(full)):
                    raise ToolError(f"The user did not allow reading {full} (outside the project). Work with the "
                                    "project's files, or ask them for what you need.") from None
                self.allowed_outside.add(key)
            return full
        if is_secret_path(full) and not full.name.lower().endswith((".example", ".sample", ".template")):
            # E-131: inside the project too: keys never go into the chat, the traces or the Kaggle tunnel
            raise ToolError(f"'{self.rel(full)}' holds secrets (keys, tokens, passwords): CodeMitra does not read it. "
                            "Ask the user for the names it needs, never the values.")
        return full

    def show(self, full: Path) -> str:
        """How a path is named to the model: relative inside the project, absolute outside it."""
        return self.rel(full) if self._inside(full) is not None else str(full)

    # ── paths ────────────────────────────────────────────────────────────
    def path(self, rel: str) -> Path:
        rel = (rel or ".").strip().strip("\"'")
        p = Path(rel)
        if p.is_absolute() or rel.startswith(("/", "\\")):  # '/logs/x' has no drive on Windows: rooted, not ours
            inside = self._inside(p)
            if inside is not None:  # an absolute path into this workspace: use it
                return inside
            raise ToolError(f"Use a path relative to the workspace, not '{rel}'." + self.suggest(rel))
        parts = p.parts
        if len(parts) > 1 and parts[0].lower() == self.root.name.lower() and not (self.root / parts[0]).exists():
            p = Path(*parts[1:])  # E-019: model repeated the workspace folder name
        full = (self.root / p).resolve()
        try:
            full.relative_to(self.root)
        except ValueError:
            raise ToolError(f"'{rel}' is outside the workspace." + self.suggest(rel)) from None
        return full

    def _inside(self, p: Path) -> Path | None:
        try:
            full = p.resolve()
            full.relative_to(self.root)
            return full
        except (ValueError, OSError):
            return None

    def suggest(self, rel: str) -> str:
        """' Did you mean brick-breaker/plan.md?' when a file in the workspace matches the end of a wrong path
        (D-065 P0: seven calls to made-up /logs/brick-breaker/... paths), else ''."""
        parts = [x for x in Path(rel.replace("\\", "/")).parts if x not in ("/", "\\") and not x.endswith(":\\")]
        for i in range(len(parts)):
            cand = self.root.joinpath(*parts[i:])
            if parts[i:] and cand.exists():
                return f" Did you mean '{cand.relative_to(self.root).as_posix()}'?"
        if parts:
            name = parts[-1]
            hits = []
            for found in walk_files(self.root):
                if found.name.lower() != name.lower():
                    continue
                hits.append(found.relative_to(self.root).as_posix())
                if len(hits) > 3:
                    break
            if hits:
                return " Did you mean " + " or ".join(f"'{h}'" for h in hits[:3]) + "?"
        return " Use list_files to see what exists."

    def rel(self, full: Path) -> str:
        return full.relative_to(self.root).as_posix() or "."

    def check_writable(self, full: Path) -> None:
        rel = self.rel(full)
        for ro in self.read_only:
            if rel == ro or rel.startswith(ro + "/"):
                raise ToolError(f"'{rel}' is a test file; tests are read-only. Change the code so the tests pass.")
        name = full.name.lower()
        if name.startswith(".env") or name.endswith((".pem", ".key")):
            raise ToolError(f"'{rel}' looks like a secret file; CodeMitra does not write those.")


def read_exact(path: Path) -> str:
    """A text file as it is on disk, line endings included (E-254: read_text turns CRLF into LF)."""
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        return f.read()


def write_exact(path: Path, text: str) -> None:
    """Write `text` with no line-ending translation (E-254: on Windows write_text turned an LF file into CRLF)."""
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _commit(ws: Workspace, full: Path, new_text: str) -> None:
    """Write a file after the approval hook, recording an undo entry."""
    rel = ws.rel(full)
    raw = read_exact(full) if full.exists() else None  # E-254: the line endings as they are, for /undo
    old = raw.replace("\r\n", "\n") if raw is not None else None  # the text diffs and evidence compare
    if callable(ws.before_write):
        ws.before_write(rel, old, new_text)
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(new_text, encoding="utf-8")
    if ws.journal is not None:
        ws.journal.append({"kind": "create_file", "path": str(full), "existed": old is not None,
                           "before": old, "after": new_text,
                           **({"before_raw": raw} if raw is not None and raw != old else {})})
    ws.seen[rel] = full.stat().st_mtime
    ws.changed.add(rel)


# ── tools ────────────────────────────────────────────────────────────────────

# E-131: names that hold keys, not every file with "token" in it (tokenizer.py, secret_santa.py are code)
_SECRET_NAMES = re.compile(r"^(\.env(\..+)?|.*\.(pem|key|p12|pfx)|id_(rsa|ed25519|ecdsa|dsa)(\.pub)?|\.netrc|"
                           r"\.git-credentials|\.pypirc|\.npmrc|credentials(\.json)?|kaggle\.json|access_token|"
                           r"(client_)?secrets?\.(json|ya?ml|toml|txt)|(auth_)?tokens?\.(json|txt))$", re.I)
_SECRET_DIRS = {".ssh", ".aws", ".gnupg", ".kaggle", ".azure", ".docker", ".kube"}


def is_secret_path(p: Path) -> bool:
    """Keys, tokens and password files, and the folders that hold them: never read outside the project."""
    return bool(_SECRET_NAMES.match(p.name)) or any(part.lower() in _SECRET_DIRS for part in p.parts)


# must-have 11: the installed package, read in the project's own Python (not CodeMitra's), never from memory
_PKG_SCRIPT = r"""
import importlib, importlib.metadata as md, inspect, json, sys
name = sys.argv[1].strip()
out = {"python": sys.executable}
dist_name = name.split(".")[0]
try:
    d = md.distribution(dist_name)
    out["version"], out["summary"] = d.version, (d.metadata.get("Summary") or "")
except md.PackageNotFoundError:
    out["version"] = None
target = name.replace("-", "_")
if out.get("version"):
    # E-158 (live 2026-11-20): the package fpdf2 installs the module fpdf; importing "fpdf2" failed and the model
    # spent two rounds "fixing" a library that was fine. Import what the package really provides.
    mods = []
    try:
        mods = [m for m, ds in md.packages_distributions().items() if dist_name.lower() in (x.lower() for x in ds)]
    except Exception:
        pass
    mods = [m for m in mods if not m.startswith("_")]
    if mods and target not in mods and "." not in name:
        target = sorted(mods, key=len)[0]
        out["module"] = target
try:
    m = importlib.import_module(target)
    out["file"] = getattr(m, "__file__", "") or ""
    out["version"] = out.get("version") or str(getattr(m, "__version__", "") or "") or None
    out["doc"] = "\n".join((inspect.getdoc(m) or "").splitlines()[:6])
    out["names"] = [n for n in dir(m) if not n.startswith("_")][:60]
except Exception as exc:
    out["import_error"] = f"{type(exc).__name__}: {exc}"[:300]
print(json.dumps(out))
"""
PKG_TIMEOUT_S = 30


def package_info(ws: Workspace, name: str) -> str:
    name = (name or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,80}", name):
        raise ToolError("Give a package or module name, for example 'pygame' or 'fastapi.testclient'.")
    top = name.split(".")[0].replace("-", "_")
    own = [f for f in (ws.root / f"{top}.py", ws.root / top / "__init__.py") if f.is_file()]
    if own:  # review: importing the project's own module runs its code (a game window, file writes) in a read tool
        return f"'{name}' is this project's own code ({ws.rel(own[0])}): read_file it instead."
    py = project_python(ws.root)
    if py == sys.executable and top not in getattr(sys, "stdlib_module_names", ()):
        # review: CodeMitra's private Python is not the project's; its packages would mislead
        return (f"This project has no Python of its own yet, so nothing is installed for it. `pip install {top}` "
                "makes the project's .venv and installs it there.")
    import tempfile
    try:  # run outside the project folder, so only installed packages (and the standard library) are imported
        with tempfile.TemporaryDirectory() as away:
            p = subprocess.run([py, "-c", _PKG_SCRIPT, name], cwd=away, capture_output=True, text=True,
                               timeout=PKG_TIMEOUT_S, encoding="utf-8", errors="replace")
        info = json.loads((p.stdout or "").strip().splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError) as exc:
        raise ToolError(f"Could not ask the project's Python ({py}) about '{name}': {exc}") from None
    where = ws.show(Path(info["python"])) if info.get("python") else py
    if not info.get("version") and info.get("import_error"):
        return (f"'{name}' is not installed for the project's Python ({where}). Install it with "
                f"`pip install {name.split('.')[0]}` (it goes into the project's Python), or use what is installed.")
    lines = [f"{name} {info.get('version') or '(version unknown)'} · installed for {where}"
             + (f" · {info['summary']}" if info.get("summary") else "")]
    if info.get("module"):  # E-158: the package's import name is not its install name
        lines.append(f"Import it as `import {info['module']}` (the package {name} provides the module "
                     f"{info['module']}; `import {name}` does not exist).")
    if info.get("import_error"):
        lines.append(f"Installed, but importing it failed: {info['import_error']}")
    if info.get("doc"):
        lines.append("Module doc: " + info["doc"])
    if info.get("names"):
        lines.append("Public names: " + ", ".join(info["names"]))
    if info.get("file"):
        lines.append(f"Source: {info['file']} (read_file it for exact signatures)")
    return "\n".join(lines)


def list_files(ws: Workspace, path: str = ".") -> str:
    base = ws.read_path(path)
    if not base.exists():
        raise ToolError(f"'{path}' does not exist." + ws.suggest(path))
    if base.is_file():
        return ws.show(base)
    if ws._inside(base) is None:  # outside the project (allowed): one level, no secrets
        names = sorted(e.name + ("/" if e.is_dir() else "") for e in base.iterdir() if not is_secret_path(e))
        return f"{base} (outside the project, read-only)\n" + ("\n".join(names[:300]) or "(empty)")
    lines: list[str] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        depth = len(Path(dirpath).relative_to(base).parts)
        if depth > 4:
            dirnames[:] = []
            continue
        for name in sorted(filenames):
            lines.append(ws.rel(Path(dirpath) / name))
        if len(lines) > 300:
            lines.append("… (more files not shown)")
            break
    if lines:
        return "\n".join(lines)
    if base == ws.root:
        return "(empty)"  # a new project: CodeMitra's own .codemitra is always there
    hidden = sorted(d.name + "/" for d in base.iterdir() if d.is_dir() and d.name in SKIP_DIRS)
    # E-359: "(empty)" for a folder that still held .git was read as "the folder is deleted"
    return (f"(the folder is there, with no files to show; not shown: {', '.join(hidden)})" if hidden
            else "(the folder is there and empty)")


def read_file(ws: Workspace, path: str, start: int = 1, end: int = 0) -> str:
    full = ws.read_path(path)
    if not full.is_file():
        raise ToolError(f"'{path}' is not a file." + ws.suggest(path))
    text = full.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    name = ws.show(full)
    if ws._inside(full) is not None:
        ws.seen[name] = full.stat().st_mtime  # only project files can be edited after a read
    if int(start or 1) <= 1 and not int(end or 0) and len(lines) > OUTLINE_OVER:
        return outline(name, text)  # D-065 P2: a map of a large file, then read only the part needed
    start = max(1, int(start or 1))
    end = int(end or 0) or min(len(lines), start + MAX_READ_LINES - 1)
    shown = lines[start - 1:end]
    body = "\n".join(f"{i:4} | {line}" for i, line in enumerate(shown, start))
    more = f"\n… {len(lines) - end} more lines (read_file with start={end + 1})" if end < len(lines) else ""
    return f"{name} ({len(lines)} lines)\n{body}{more}" if lines else f"{name} (empty file)"


OUTLINE_OVER = 150     # lines: a larger file read without a range gives its outline first (D-065 P2)
OUTLINE_MAX = 80       # outline entries shown
HEAD_LINES = 20        # plus the first lines (imports, constants)
_DEF_LINE = re.compile(r"^\s*(export\s+)?(default\s+)?(async\s+)?(def|class|function|interface|type|struct|enum|fn|func|"
                       r"impl|trait|module)\b")


def outline_entries(rel: str, text: str) -> list[tuple[int, str]]:
    """(line, entry) for the definitions of a file: Python via ast (classes, functions, methods), Markdown headings,
    other code by a definition pattern."""
    lines = text.splitlines()
    if rel.endswith(".py"):
        import ast
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        if tree is not None:
            out = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out.append((node.lineno, f"def {node.name}({ast.unparse(node.args)})"))
                elif isinstance(node, ast.ClassDef):
                    out.append((node.lineno, f"class {node.name}"))
                    for sub in node.body:
                        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            out.append((sub.lineno, f"    def {sub.name}({ast.unparse(sub.args)})"))
            return out
    if rel.lower().endswith((".md", ".markdown", ".rst", ".txt")):
        return [(i, line.strip()) for i, line in enumerate(lines, 1) if line.startswith("#")]
    return [(i, line.strip()[:120]) for i, line in enumerate(lines, 1) if _DEF_LINE.match(line)]


def outline(rel: str, text: str) -> str:
    lines = text.splitlines()
    entries = outline_entries(rel, text)
    head = "\n".join(f"{i:4} | {line}" for i, line in enumerate(lines[:HEAD_LINES], 1))
    shown = "\n".join(f"{i:4} : {entry}" for i, entry in entries[:OUTLINE_MAX])
    more = f"\n     … {len(entries) - OUTLINE_MAX} more" if len(entries) > OUTLINE_MAX else ""
    return (f"{rel} ({len(lines)} lines: large, so its outline first. Read only the part you need: read_file with "
            f"start and end, e.g. start={entries[0][0] if entries else 1} end="
            f"{min(len(lines), (entries[0][0] if entries else 1) + 60)}.)\n"
            f"First lines:\n{head}\n"
            + (f"Outline (line : definition):\n{shown}{more}" if entries else "(no definitions found: read a part)"))


def walk_files(base: Path, skip: set[str] | None = None):
    """The files under `base`, folder by folder in name order; a skipped folder (.venv, .git, ...) is never entered."""
    skip = SKIP_DIRS if skip is None else skip
    for d, dirs, names in os.walk(base):
        dirs[:] = sorted(x for x in dirs if x not in skip)
        for name in sorted(names):
            yield Path(d) / name


SEARCH_SECONDS = 15           # a search says so when it stops here, and what to do
SEARCH_MAX_BYTES = 5 * 2**20  # a bigger file is searched only when `path` names it


def search(ws: Workspace, pattern: str, path: str = ".") -> str:
    base = ws.path(path)
    try:
        rx = re.compile(pattern)
    except re.error:
        rx = re.compile(re.escape(pattern))
    hits: list[str] = []
    files = [base] if base.is_file() else [] if set(Path(ws.rel(base)).parts) & SKIP_DIRS else walk_files(base)
    until, done, big, stopped = time.monotonic() + SEARCH_SECONDS, 0, 0, False
    for f in files:
        if time.monotonic() > until:
            stopped = True
            break
        if is_secret_path(f) and not f.name.lower().endswith((".example", ".sample", ".template")):
            continue  # E-131: a search never prints a key from .env or a credentials file
        try:
            if f != base and f.stat().st_size > SEARCH_MAX_BYTES:
                big += 1
                continue
            data = f.read_bytes()
            done += 1
            if b"\0" in data[:8192]:
                continue  # a picture, a database, a compiled file: no lines to search
            for n, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{ws.rel(f)}:{n}: {line.strip()[:160]}")
                    if len(hits) >= 60:
                        return "\n".join(hits) + "\n… (more matches not shown)"
        except OSError:
            continue
    notes = ""  # E-321: a search that did not see everything never reads like "it is not there"
    if big:
        notes += f"\n({big} file{'s' * (big > 1)} over 5 MB not searched; name one as `path` to search it.)"
    if stopped:
        notes += (f"\n⚠ Stopped after {SEARCH_SECONDS} s with {done:,} files searched: this folder is big. Not everything "
                  "was searched; give a `path` (a subfolder) to search there.")
    return ("\n".join(hits) if hits else f"No matches for '{pattern}'" + (" so far." if stopped else ".")) + notes


def make_dir(ws: Workspace, path: str) -> str:
    """Create a folder (and its parents) inside the workspace. Without it the model tried `mkdir` in the shell,
    was refused, and told the user it could not create folders (2026-11-06 session)."""
    full = ws.path(path)
    ws.check_writable(full / "x")
    existed = full.is_dir()
    full.mkdir(parents=True, exist_ok=True)
    return f"{'Folder already exists' if existed else 'Created folder'}: {ws.rel(full)}"


def syntax_note(rel: str, text: str) -> str:
    """A warning when a written .py / .json / .toml file does not parse, so the model fixes it right away
    (2026-11-06: CodeMitra wrote level.toml as Markdown bullets)."""
    suffix = rel.rsplit(".", 1)[-1].lower() if "." in rel else ""
    from app.core import plans
    if plans.is_plan_file(rel):  # a plan CodeMitra writes must run with /run (D-055)
        return plans.write_note(rel, text)
    try:
        if suffix == "py":
            compile(text, rel, "exec")
        elif suffix == "json":
            import json
            json.loads(text)
        elif suffix == "toml":
            import tomllib
            tomllib.loads(text)
        else:
            return ""
    except SyntaxError as exc:
        return f"\n⚠ {rel} is not valid Python: line {exc.lineno}: {exc.msg}. Fix it before going on."
    except ValueError as exc:  # json.JSONDecodeError and tomllib.TOMLDecodeError are ValueErrors
        kind = "JSON" if suffix == "json" else "TOML"
        return f"\n⚠ {rel} is not valid {kind}: {exc}. Fix it before going on."
    if suffix == "py":  # parses: now the errors that crash it at run time (A2 / E4)
        problems = flake(text, rel)
        if problems:
            shown = "; ".join(problems[:5]) + (f" (+{len(problems) - 5} more)" if len(problems) > 5 else "")
            return f"\n⚠ {rel} will likely fail when it runs: {shown}. Fix these before going on."
    return ""


# Errors that crash a program when it runs (E4: most brick-breaker crashes were these); unused imports etc. are noise.
_RUNTIME_ERRORS = ("UndefinedName", "UndefinedLocal", "UndefinedExport", "ReturnOutsideFunction",
                   "YieldOutsideFunction", "ContinueOutsideLoop", "BreakOutsideLoop", "DuplicateArgument")


def flake(text: str, rel: str) -> list[str]:
    """`line N: message` for errors pyflakes finds that would crash at run time; [] if clean or pyflakes is missing."""
    try:
        import ast

        from pyflakes import checker
    except ImportError:
        return []
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        return [f"line {exc.lineno}: {exc.msg}"]
    w = checker.Checker(tree, filename=rel)
    out = []
    for m in sorted(w.messages, key=lambda m: m.lineno):
        if type(m).__name__ in _RUNTIME_ERRORS:
            out.append(f"line {m.lineno}: {m.message % m.message_args}")
    return out


def check_code(ws: Workspace, path: str = ".") -> str:
    """Quick check of Python files for errors that crash at run time (undefined names, variables used before
    assignment, syntax), before running the program (A2 / E4)."""
    base = ws.path(path)
    files = [base] if base.is_file() else [f for f in walk_files(base) if f.name.endswith(".py")]
    files = sorted(files)[:300]
    found = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        found += [f"{ws.rel(f)}: {p}" for p in flake(text, ws.rel(f))]
    if not files:
        return f"No Python files under '{path}'."
    if not found:
        return f"✓ No run-time errors found in {len(files)} Python file{'s' if len(files) != 1 else ''}."
    more = f"\n… {len(found) - 40} more" if len(found) > 40 else ""
    return f"Found {len(found)} likely run-time error(s):\n" + "\n".join(found[:40]) + more


# Frames outside the project: installed packages, the standard library (Windows: ...\Python312\Lib\json\...,
# uv: ...\cpython-3.12-windows-x86_64-none\Lib\...; POSIX: /usr/lib/python3.12/...), frozen modules (E-059).
_LIBRARY_FRAME = re.compile(r"site-packages|dist-packages|python[^\\/]*[\\/]lib[\\/]|[\\/]lib[\\/]python|<frozen",
                            re.IGNORECASE)


def crash_hint(output: str) -> str:
    """When a program crashed with a traceback: where and why, and what to do next (E4)."""
    if "Traceback (most recent call last)" not in (output or ""):
        return ""
    locs = re.findall(r'File "([^"]+)", line (\d+)', output)
    last = next((ln.strip() for ln in reversed(output.strip().splitlines())
                 if re.match(r"^[A-Za-z_][\w.]*(Error|Exception|Exit|Interrupt)\b", ln.strip())), "")
    where = ""
    for f, n in reversed(locs):  # the deepest frame in the project, not in a library
        if not _LIBRARY_FRAME.search(f):
            where = f"{os.path.basename(f)} line {n}"
            break
    return (f"\n\n⚠ It crashed ({where + ': ' if where else ''}{last or 'see the traceback'}). Fix this before running "
            "it again; check_code or run_tests would have caught it first.")


def append_file(ws: Workspace, path: str, content: str) -> str:
    """Add content to the end of a file written or read this turn: long files in parts (E3, E-044)."""
    full = ws.path(path)
    ws.check_writable(full)
    rel = ws.rel(full)
    if not full.is_file():
        raise ToolError(f"'{rel}' does not exist. Create it with write_file first, then append the rest.")
    if not rel.lower().endswith((".md", ".txt", ".rst")):  # E-338: adding to a document cannot overwrite anything,
        if rel not in ws.seen:                             # and a refusal here made it write 16,000 characters again
            raise ToolError(f"Read '{rel}' (or write it) before appending to it.")
        if full.stat().st_mtime != ws.seen[rel]:
            raise ToolError(f"'{rel}' changed since you read it. Read it again, then append.")
    old = full.read_text(encoding="utf-8")
    sep = "" if (not old or old.endswith("\n")) else "\n"
    text = old + sep + str(content)
    _commit(ws, full, text)
    # the whole file, as write_file does: syntax / run-time errors for .py, the /run check for plans (E-060)
    return (f"Appended {len(str(content).splitlines())} lines to {rel} (now {len(text.splitlines())} lines)."
            + syntax_note(rel, text))


def write_file(ws: Workspace, path: str, content: str) -> str:
    full = ws.path(path)
    ws.check_writable(full)
    rel = ws.rel(full)
    if full.exists() and rel not in ws.seen:
        raise ToolError(f"'{rel}' already exists. Read it first, then use edit_file (or write_file to replace it).")
    if isinstance(content, (dict, list)):
        import json
        content = json.dumps(content, indent=2) + "\n"
    if full.is_file():  # D-078 #4: a small model rewriting a whole file often drops most of it
        old_lines = len(full.read_text(encoding="utf-8", errors="replace").splitlines())
        new_lines = len(str(content).splitlines())
        if old_lines >= SHRINK_MIN_LINES and new_lines < old_lines * SHRINK_RATIO:
            raise ToolError(f"write_file would replace '{rel}' ({old_lines} lines) with {new_lines} lines and drop "
                            f"most of it. Use edit_file to change part of it; write_file replaces the whole file.")
        # D-097: replacing a file that parses with one that does not is refused, as edit_file does (a new file may
        # start as a skeleton, so it is not checked)
        broken = new_syntax_error(rel, full.read_text(encoding="utf-8", errors="replace"), str(content))
        if broken:
            raise ToolError(broken.replace("in `new`", "in the content"))
    _commit(ws, full, str(content))
    return f"Wrote {rel} ({len(str(content).splitlines())} lines)." + syntax_note(rel, str(content))


def _loose(s: str) -> str:
    return "\n".join(line.strip() for line in s.strip().splitlines())


def closest_lines(text: str, old: str, rel: str) -> str:
    """D-095 (nanocoder's edit recovery): when `old` is not in the file, the most similar block of the same length,
    copied from the file with line numbers, so the next try copies real text instead of guessing again. "" when
    nothing is close. Never applied by itself."""
    import difflib
    lines = text.splitlines()
    want = [ln.strip() for ln in old.strip().splitlines()]
    n = len(want)
    if not n or n > 40 or len(lines) < n:
        return ""
    best, at = 0.0, -1
    for i in range(len(lines) - n + 1):
        score = difflib.SequenceMatcher(None, "\n".join(want),
                                        "\n".join(ln.strip() for ln in lines[i:i + n])).ratio()
        if score > best:
            best, at = score, i
    if best < 0.6:
        return ""
    block = "\n".join(f"{at + k + 1:>4}| {lines[at + k]}" for k in range(n))
    return (f" The closest lines in '{rel}' are {at + 1}-{at + n} (not changed):\n{block}\n"
            "Copy the exact text from there into `old` (without the line numbers).")


def spaces_only(text: str, old: str, rel: str) -> str:
    """D-102 P12 (Qwen Code's edit-miss messages say what went wrong): `old` matches lines of the file once all
    spaces are ignored, so the difference is spaces inside the lines (`a=b` vs `a = b`), not the code. Says so and
    shows the real lines; "" otherwise. Never applied by itself."""
    lines = text.splitlines()
    want = ["".join(ln.split()) for ln in old.strip().splitlines()]
    n = len(want)
    if not n or n > 40 or len(lines) < n:
        return ""
    hits = [i for i in range(len(lines) - n + 1) if ["".join(ln.split()) for ln in lines[i:i + n]] == want]
    if len(hits) != 1:
        return ""
    at = hits[0]
    block = "\n".join(f"{at + k + 1:>4}| {lines[at + k]}" for k in range(n))
    return (f" The text is in '{rel}' lines {at + 1}-{at + n}, but its spaces inside the lines differ from yours "
            f"(the code is the same):\n{block}\nCopy these lines exactly into `old` (without the line numbers).")


def edit_file(ws: Workspace, path: str, old: str, new: str) -> str:
    full = ws.path(path)
    ws.check_writable(full)
    rel = ws.rel(full)
    if not full.is_file():
        raise ToolError(f"'{rel}' does not exist. Use write_file to create it.")
    if rel not in ws.seen:
        raise ToolError(f"Read '{rel}' with read_file before editing it.")
    if full.stat().st_mtime != ws.seen[rel]:
        raise ToolError(f"'{rel}' changed since you read it. Read it again, then edit.")
    if old == new:  # D-095 (Qwen Code): a no-op must not read as a change made
        raise ToolError(f"No change: `old` and `new` are the same, so '{rel}' was not changed. Put the fixed code "
                        "in `new`.")
    before = full.read_text(encoding="utf-8")
    text = before
    if old and text.count(old) == 1:
        pos = text.index(old)
        start = text.rfind("\n", 0, pos) + 1
        indent = text[start:pos]
        if indent and not indent.strip() and new[:1] in (" ", "\t"):
            # E-203: `old` without its indentation, `new` with it: replace from the line start, or the line gets the
            # file's indentation plus new's (double)
            text = text[:start] + new + text[pos + len(old):]
        else:
            text = text.replace(old, new, 1)
    elif old and text.count(old) > 1:
        raise ToolError(f"The old text appears {text.count(old)} times in '{rel}'. Include more lines to make it unique.")
    else:
        # forgiving match: compare lines ignoring indentation and trailing spaces
        lines = text.splitlines()
        want = _loose(old).splitlines()
        if not want:
            raise ToolError("old is empty. Give the exact lines to replace.")
        starts = [i for i in range(len(lines) - len(want) + 1)
                  if [line.strip() for line in lines[i:i + len(want)]] == want]
        if len(starts) != 1:
            raise ToolError(f"Could not find the old text in '{rel}'"
                            + (" exactly once" if starts else "") + ". Check spaces and indentation; do not escape "
                            "characters." + ((spaces_only(before, old, rel) or closest_lines(before, old, rel))
                                             if not starts else
                                            " Include more lines to make it unique."))
        i = starts[0]
        indent = re.match(r"\s*", lines[i]).group(0)
        first_new_indent = re.match(r"\s*", new.splitlines()[0]).group(0) if new.strip() else ""
        new_lines = [indent + line[len(first_new_indent):] if line.startswith(first_new_indent) else line
                     for line in new.splitlines()]
        lines[i:i + len(want)] = new_lines
        text = "\n".join(lines) + "\n"
    if text == before:
        raise ToolError(f"No change: the edit leaves '{rel}' exactly as it was. Put the fixed code in `new`.")
    broken = new_syntax_error(rel, before, text)
    if broken:  # D-095 (SWE-agent: lint-and-revert, +3.0 points): never leave a file that no longer parses
        raise ToolError(broken)
    _commit(ws, full, text)
    return f"Edited {rel}." + syntax_note(rel, text)


def _strip_json_comments(text: str) -> str:
    """JSON with // and /* */ comments and trailing commas (tsconfig, VS Code settings) as strict JSON; strings are
    left alone (a URL's // is not a comment)."""
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        else:
            out.append(c)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def _is_jsonc_name(rel: str) -> bool:
    """JSON files that tools read as JSONC (comments, trailing commas): tsconfig, jsconfig, VS Code and devcontainer
    settings. Any other .json is strict; a .json the check cannot parse before the edit is not checked at all."""
    p = Path(rel)
    name = p.name.lower()
    return (name.startswith(("tsconfig", "jsconfig")) or name in ("devcontainer.json", ".devcontainer.json")
            or ".vscode" in p.parts or ".devcontainer" in p.parts)


def _json_or_jsonc(text: str) -> None:
    """Raise ValueError when `text` is neither JSON nor JSON with comments (JSONC)."""
    import json
    try:
        json.loads(text)
    except ValueError:
        json.loads(_strip_json_comments(text))


def _parse_error(rel: str, text: str) -> tuple[int, str] | None:
    """(line, message) when `text` does not parse as the file's kind; None when it parses or the kind has no parser
    here. Python (compile), JSON, TOML (stdlib) and YAML (when PyYAML is installed). D-097: SWE-agent lints every
    language it can; these are the ones a Python project edits most."""
    suffix = Path(rel).suffix.lower()
    try:
        if suffix == ".py":
            compile(text, rel, "exec")
        elif suffix == ".jsonc" or (suffix == ".json" and _is_jsonc_name(rel)):
            _json_or_jsonc(text)
        elif suffix == ".json":  # plain JSON stays strict: npm and json.load refuse comments and trailing commas
            import json
            json.loads(text)
        elif suffix == ".toml":
            import tomllib
            tomllib.loads(text)
        elif suffix in (".yml", ".yaml"):
            try:
                import yaml
            except ImportError:
                return None
            list(yaml.compose_all(text, Loader=yaml.SafeLoader))  # syntax only: custom tags (!Ref) are fine
        else:
            return None
    except SyntaxError as exc:
        return getattr(exc, "lineno", None) or 0, str(getattr(exc, "msg", exc))
    except ValueError as exc:  # json.JSONDecodeError and tomllib.TOMLDecodeError are ValueErrors
        line = getattr(exc, "lineno", None) or int((re.search(r"line (\d+)", str(exc)) or [0, 0])[1])
        return line, str(getattr(exc, "msg", exc)).split(" (at line")[0]
    except Exception as exc:  # noqa: BLE001 - yaml.YAMLError and friends
        mark = getattr(exc, "problem_mark", None)
        return (mark.line + 1 if mark is not None else 0), str(getattr(exc, "problem", None) or exc)
    return None


def new_syntax_error(rel: str, before: str, after: str) -> str:
    """D-095/D-097: the refusal text when an edit makes a file that parsed stop parsing (Python, JSON, TOML, YAML);
    "" otherwise (another kind, the file was already broken, or it still parses). The file is not written."""
    if _parse_error(rel, before) is not None or _parse_error(rel, after) is None:
        return ""  # already broken (let the model mend it step by step), still parses, or nothing to check
    line, msg = _parse_error(rel, after)
    lines = after.splitlines()
    lo, hi = max(line - 3, 0), min(line + 2, len(lines))
    shown = "\n".join(f"{k + 1:>4}| {lines[k]}" for k in range(lo, hi))
    fix = "the indentation or brackets" if rel.endswith(".py") else "the brackets, quotes or commas"
    return (f"Not applied: this edit would break '{rel}' (line {line}: {msg}). The file is unchanged. How it would "
            f"have looked:\n{shown}\nFix {fix} in `new` and try again; do not repeat the same edit.")


def short_diff(before: str, after: str, rel: str, limit: int = 12) -> str:
    """The changed lines of a file as - / + rows (no context), at most `limit`; "" when nothing changed."""
    import difflib
    rows = [ln for ln in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
            if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    more = f"\n… {len(rows) - limit} more changed lines" if len(rows) > limit else ""
    return f"{rel}:\n" + "\n".join(rows[:limit]) + more if rows else ""


def rollback(entries: list[dict]) -> int:
    """Undo journal entries (newest first): restore old content, delete files that did not exist. Returns count."""
    from app.core import shell_backup
    n = 0
    for e in reversed(entries):
        p = Path(e["path"])
        try:
            if shell_backup.restore(e):  # D-104 B4: a command's change: the exact old bytes
                pass
            elif e.get("existed"):
                write_exact(p, e.get("before_raw") or e.get("before") or "")
            elif p.exists():
                p.unlink()
            n += 1
        except OSError:
            continue
    return n


_PYTEST_CHECK: dict[str, bool] = {}


SHRINK_MIN_LINES = 20   # D-078 #4: write_file refuses to shrink a file this long ...
SHRINK_RATIO = 0.5      # ... to under half its lines (an accidental whole-file overwrite)
_TEST_SKIP = {".git", ".codemitra", ".mitra", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}


def has_tests(root: Path, max_depth: int = 4) -> bool:
    """D-078 #2: the project has pytest-style tests (test_*.py or *_test.py, at most 4 folders deep)."""
    root = Path(root)
    for d, dirs, names in os.walk(root):
        rel = Path(d).relative_to(root)
        if len(rel.parts) >= max_depth:
            dirs[:] = []
        dirs[:] = [x for x in dirs if x not in _TEST_SKIP and not x.startswith(".")]
        if any(n.endswith(".py") and (n.startswith("test_") or n.endswith("_test.py")) for n in names):
            return True
    return False


def _test_files(root: Path, max_depth: int = 4) -> list[Path]:
    out = []
    for d, dirs, names in os.walk(root):
        rel = Path(d).relative_to(root)
        if len(rel.parts) >= max_depth:
            dirs[:] = []
        dirs[:] = [x for x in dirs if x not in _TEST_SKIP and not x.startswith(".")]
        out += [Path(d) / n for n in names if n.endswith(".py") and (n.startswith("test_") or n.endswith("_test.py"))]
    return out


_NOT_COVERABLE = {"__init__.py", "conftest.py", "setup.py", "__main__.py"}


def uncovered(root: Path, changed: list[str], max_depth: int = 4) -> list[str]:
    """E-186: the changed Python files (not tests) that no test file names, as import or word. A passing run says
    nothing about them: in a live chat, problems 2-5 were "passed" by problem 1's test. `changed`: paths relative to
    `root`; returns those uncovered, in order."""
    root = Path(root)
    code = [c for c in dict.fromkeys(changed) if c.lower().endswith(".py")
            and Path(c).name not in _NOT_COVERABLE and not Path(c).name.startswith("test_")
            and not c.lower().endswith("_test.py")]
    if not code:
        return []
    texts = []
    for f in _test_files(root, max_depth):
        try:
            texts.append(f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    blob = "\n".join(texts)
    return [c for c in code if not re.search(rf"\b{re.escape(Path(c).stem)}\b", blob)]


_PROJECT_MARKS = ("pyproject.toml", "setup.py", "setup.cfg", "pytest.ini", "tox.ini", "conftest.py", "tests", "test")
_CONFIG_MARKS = ("pyproject.toml", "setup.py", "setup.cfg", "pytest.ini", "tox.ini")  # a project's own settings
SHARED_DIRS = frozenset({"tests", "test", "specs"})  # folders at a folder of projects' top that are never a project


def _sub_projects(root: Path) -> list[str]:
    try:
        return sorted(d.name for d in Path(root).iterdir() if d.is_dir() and not d.name.startswith((".", "_"))
                      and d.name not in _TEST_SKIP and d.name not in SHARED_DIRS
                      and any((d / m).exists() for m in _PROJECT_MARKS))
    except OSError:
        return []


def is_multi_project(root: Path) -> bool:
    """A folder of projects: at least one top-level folder is a project (mitra-try: brick-breaker/tests) and the
    root is not one itself. The snake game's snake/ and web/ are parts of one project, not projects.
    E-208 (live 2026-12-04): a spec wrote `tests/test_ac1_readme.py` and `tests/conftest.py` at mitra-try's root;
    that alone made the root "one project", the focus never switched on, and every test run collected brick-breaker
    and neon_chomp together (their two `tests/test_game.py` clash), so 9 runs failed on another project. Only a
    project's own settings file (pyproject.toml, pytest.ini, ...) makes the root one project now; loose tests at the
    root do when at most one folder below is a project (a package with its own tests inside one project)."""
    root = Path(root)
    if any((root / m).exists() for m in _CONFIG_MARKS):
        return False
    subs = _sub_projects(root)
    loose = any((root / m).exists() for m in ("conftest.py", "tests", "test"))
    return len(subs) >= (2 if loose else 1)


def project_dir(root: Path, path: str) -> str:
    """E-126 (live 2026-11-13): mitra-try holds two projects, brick-breaker/ and neon_chomp/. After CodeMitra wrote
    neon_chomp files, the tests that ran were brick-breaker's ("37 passed"), so broken code looked green. The project
    a file belongs to: its top-level folder when the workspace is a folder of projects; '' when the root is the
    project, or the file is in a shared folder at the top (tests/, specs/) or at the top itself."""
    root = Path(root).resolve()
    if not is_multi_project(root):
        return ""
    try:
        p = (root / path).resolve()
        rel = (p if p.is_dir() else p.parent).relative_to(root)
    except (ValueError, OSError):
        return ""
    top = rel.parts[0] if rel.parts else ""
    return top if top and top not in SHARED_DIRS and (root / top).is_dir() else ""


def _has_pytest(python: str) -> bool:
    if python not in _PYTEST_CHECK:
        try:
            p = subprocess.run([python, "-c", "import pytest"], capture_output=True, timeout=30)
            _PYTEST_CHECK[python] = p.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _PYTEST_CHECK[python] = False
    return _PYTEST_CHECK[python]


def project_python(root: Path) -> str:
    """The Python a test command's `python` should mean (E-028).

    Installed as a command, CodeMitra runs in its own private Python without the project's packages, so tests failed
    with "No module named pytest". Use, in order: the project's .venv / venv, then `python` on PATH if it has
    pytest, then CodeMitra's own Python (which ships pytest for small projects without a venv).
    """
    import shutil

    for venv in (".venv", "venv", "env"):
        for exe in ("Scripts/python.exe", "bin/python"):
            cand = Path(root) / venv / exe
            if cand.is_file():
                return str(cand)
    on_path = shutil.which("python") or shutil.which("python3")
    if on_path and "WindowsApps" not in on_path and _has_pytest(on_path):
        return on_path
    return sys.executable


_PYTEST_SUMMARY = re.compile(r"\b\d+ (passed|failed|errors?|skipped|xfailed|xpassed|deselected)\b|no tests ran")


def test_summary(out: str) -> str:
    """pytest's result line ("2 failed, 30 passed in 1.2s"), not the last line (often a warning, E-047)."""
    if (hung := re.search(r"Tests timed out after \d+s[^\n]*", (out or "")[:300])):  # E-323: that is the result
        return hung.group(0)
    for line in reversed((out or "").splitlines()):
        if _PYTEST_SUMMARY.search(line):
            return line.strip().strip("=").strip()
    lines = [ln for ln in (out or "").splitlines() if ln.strip()]
    return lines[-1].strip() if lines else ""


FAIL_TAIL_LINES = 30   # quick win 4: of a long failing run the model sees the first failure's last lines
SHORT_OUTPUT_LINES = 40  # shorter output is shown as it is
_SECTION = re.compile(r"^_{3,} .+ _{3,}$")


def failing_part(out: str, ok: bool) -> str:
    """What the model needs from a long test run (the 'context rot' finding: long, similar-looking output hurts small
    models): a pass is its result line; a pytest failure is the first failure's last FAIL_TAIL_LINES lines (the
    assertion and where it failed), the FAILED lines and the result line; other output its last lines. Short output
    is unchanged; the full output is kept in the spill file."""
    lines = (out or "").splitlines()
    if len(lines) <= SHORT_OUTPUT_LINES:
        return out
    summary = test_summary(out)
    if ok:
        return summary or lines[-1]
    starts = [i for i, ln in enumerate(lines) if _SECTION.match(ln)]
    if starts:
        first = starts[0]
        end = next((i for i in range(first + 1, len(lines)) if _SECTION.match(lines[i]) or lines[i].startswith("==")),
                   len(lines))
        block = lines[first:end]
        if len(block) > FAIL_TAIL_LINES + 1:
            block = [block[0], f"… {len(block) - 1 - FAIL_TAIL_LINES} lines cut …"] + block[-FAIL_TAIL_LINES:]
        failed = [ln for ln in lines if ln.startswith(("FAILED ", "ERROR "))]
        more = f"({len(starts) - 1} more failure(s) not shown)" if len(starts) > 1 else ""
        return "\n".join(block + [""] + failed[:20] + [x for x in (more, summary) if x])
    cut = len(lines) - FAIL_TAIL_LINES
    return f"… {cut} lines cut …\n" + "\n".join(lines[-FAIL_TAIL_LINES:])


@dataclass
class TestRun:
    passed: bool
    summary: str       # last line, e.g. "3 failed, 9 passed in 0.4s"
    output: str        # what the model sees (head + tail)
    full_path: str = ""
    seconds: float = 0.0
    raw: str = ""      # the whole output (D-096: the fix flow reads the traceback from it)


# ── D-096: a failing pytest run as a few lines (nanocoder's failure capsule) ──────────────────────────────────

_FRAME = re.compile(r"^(\S+?\.py):(\d+):(?: (.*))?$")
_FAILED_ID = re.compile(r"^(?:FAILED|ERROR) (\S+?(?:\[[^\]]*\])?)(?: - .*)?$")


@dataclass
class Failure:
    name: str                                    # the section title: test_x, TestA.test_b, ERROR collecting ...
    test_id: str = ""                            # tests/test_a.py::test_x when pytest printed it
    frames: list = field(default_factory=list)   # (file as printed, line, text) in traceback order
    errors: list = field(default_factory=list)   # the E lines
    code: str = ""                               # the last ">" line: where it failed


def failures(raw: str) -> list[Failure]:
    """Each failing test of a pytest run (default traceback style): its id, the frames, the E lines, the line it
    failed on. Empty when the output has no failure sections (a pass, or not pytest)."""
    lines = (raw or "").splitlines()
    ids = [m.group(1) for ln in lines if (m := _FAILED_ID.match(ln.strip()))]
    out: list[Failure] = []
    cur: Failure | None = None
    for ln in lines:
        if _SECTION.match(ln):
            cur = Failure(ln.strip("_ ").strip())
            out.append(cur)
            continue
        if cur is None:
            continue
        if ln.startswith("=="):
            cur = None
            continue
        if ln.startswith("--") and "Captured" in ln:  # printed output, not the traceback
            cur = None
            continue
        if (m := _FRAME.match(ln.strip())):
            cur.frames.append((m.group(1), int(m.group(2)), (m.group(3) or "").strip()))
        elif ln.startswith("E ") and len(cur.errors) < 12:
            cur.errors.append(ln[1:].strip())
        elif ln.startswith(">"):
            cur.code = ln[1:].strip()
    for f in out:
        head, bracket, rest = f.name.partition("[")  # a dot inside test_split[1.5] is not a class separator
        tail = "::" + head.replace(".", "::") + bracket + rest
        f.test_id = next((i for i in ids if i.endswith(tail)), "")
    return out


def capsule(raw: str, max_tests: int = 2) -> str:
    """What the model needs from a failing run: per failing test (at most `max_tests`) where it failed, the E lines
    and the frames it went through; then the result line. "" when nothing can be read."""
    fs = failures(raw)
    if not fs:
        return ""
    parts = []
    for f in fs[:max_tests]:
        where = f"{f.frames[-1][0]}:{f.frames[-1][1]}" if f.frames else ""
        rows = [f"FAILED {f.test_id or f.name}" + (f" at {where}" if where else "")]
        if f.code:
            rows.append(f"  > {f.code}")
        rows += [f"  E {e}" for e in f.errors[:8]]
        if len(f.frames) > 1:
            rows.append("  through: " + " -> ".join(f"{p}:{n}" for p, n, _ in f.frames[-4:]))
        parts.append("\n".join(rows))
    if len(fs) > max_tests:
        parts.append(f"(+{len(fs) - max_tests} more failing: "
                     + ", ".join(f.test_id or f.name for f in fs[max_tests:max_tests + 5]) + ")")
    summary = test_summary(raw)
    return "\n\n".join(parts) + (f"\n\n{summary}" if summary else "")


def test_args(ws: Workspace, path: str = "", keyword: str = "", first_failure: bool = False) -> list[str]:
    """Extra pytest arguments for one file / a selection (A3); paths must stay inside the workspace."""
    extra = []
    if re.search(r"\b(pip|install|uv|conda)\b", str(keyword or "")):
        # E-159 (live): `run_tests -k "pip install fpdf2"`: run_tests runs tests, it installs nothing
        raise ToolError("run_tests runs the tests; it cannot install anything. A missing library has to be installed "
                        "by the user: say which one.")
    if path:
        extra.append(ws.rel(ws.path(path)))
    if keyword:
        extra += ["-k", str(keyword)]
    if first_failure:
        extra += ["-x", "--tb=long"]
    return extra


def split_command(cmd: str) -> list[str]:
    """Stage 2.3: a check is any command. Quoted arguments stay whole (`python -c "assert 'x' in open('R.md').read()"`),
    and a program found on PATH under another name (Windows: npm.cmd, make.exe) is called by its full path."""
    import shlex
    import shutil
    try:
        args = shlex.split(cmd) if ('"' in cmd or "'" in cmd) else cmd.split()
    except ValueError:  # an unbalanced quote: as written
        args = cmd.split()
    if args and args[0] not in ("python", "python3", "py"):
        found = shutil.which(args[0])
        if found:
            args[0] = found
    return args


def own_package_hint(root: Path, out: str) -> str:
    """E-163 (live 2026-11-21): "No module named 'trip_splitter'" for the project's own src/ package, which is not
    installed. The 9B imported it as `src.trip_splitter` (works until the package imports itself by name) and looped
    3 rounds. Say whose package it is and how the project's tests already import it. Never suggests installing."""
    m = re.search(r"No module named '([\w.]+)'", out or "")
    if not m:
        return ""
    top = m.group(1).split(".")[0]
    root = Path(root)
    pkg = next((p for p in (root / "src" / top, root / top) if (p / "__init__.py").is_file()), None)
    if pkg is None:
        return ""
    rel = pkg.relative_to(root).as_posix()
    example = ""
    for f in sorted((root / "tests").rglob("*.py")) if (root / "tests").is_dir() else []:
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for n, line in enumerate(lines, 1):
            if "sys.path" in line and ("src" in line or "parent" in line):
                example = f"{f.relative_to(root).as_posix()}:{n} `{line.strip()[:120]}`"
                break
        if example:
            break
    how = (f"The project's tests already do it: {example}. Put the same line (with `import sys` and "
           "`from pathlib import Path`) at the top of your test, before the imports" if example else
           "Add `sys.path.insert(0, str(Path(__file__).resolve().parents[1] / \"src\"))` at the top of the test, "
           "before the imports (or the same in tests/conftest.py)") if rel.startswith("src/") else ""
    return (f"\n\n`{top}` is this project's own package ({rel}/), not an installed library. "
            + (f"It is not installed, so `import {top}` works only with src/ on sys.path. {how}; import it as "
               f"`{top}.…`, never `src.{top}.…` (its own modules import `{top}` by name)." if how else
               f"Run the tests from the project folder and import it as `{top}.…`."))


_BARE_EXIT = re.compile(r"^>?\s*assert\s+([\w.]+)\.(exit_code|returncode)\s*==\s*0\s*$", re.M)


def exit_code_hint(out: str) -> str:
    """E-165 (live 2026-11-21): `assert result.exit_code == 0` failed 9 times with "assert 2 == 0" and nothing else;
    typer's usage error (`out` was positional, the test passed `--out`) was in result.output, which the assert does
    not show, and the step runner has no command to run the CLI by hand. Say how to see it."""
    m = _BARE_EXIT.search(out or "")
    if not m:
        return ""
    obj = m.group(1)
    fix = (f"\n\nThis assert hides why the command failed: write it as `assert {obj}.{m.group(2)} == 0, "
           f"{obj}.{'output' if m.group(2) == 'exit_code' else 'stderr'}` and run the test again to see the message.")
    if m.group(2) == "exit_code" and re.search(r"assert 2 == 0", out) and re.search(r"CliRunner|typer|click", out):
        fix += (" Exit code 2 from a Click/Typer CliRunner is a usage error: the arguments or options the test "
                "passes do not match the command's parameters (in Typer, an option like `--out` needs "
                "`out: str = typer.Option(..., \"--out\")`; a plain `out: str` is a positional argument).")
    return fix


FIRST_FAILURE_S = 30  # E-323: after a hang, a second run up to the first failing test
_STACK_LINE = re.compile(r'^(Timeout \(\d|Thread 0x|Current thread 0x|Extension modules:|  File ".*", line \d+ in |'
                         r"\+{5,}|~{5,}|  <no Python frame>)")
_STACK_FRAME = re.compile(r'^  File "(.+)", line (\d+) in (\S+)')


def _text(value) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else (value or "")


def _without_stacks(err: str) -> str:
    """The error output without the stacks of tests that were slow but did finish (we asked pytest for them)."""
    if "Timeout (" not in (err or ""):
        return err or ""
    return "\n".join(ln for ln in err.splitlines() if not _STACK_LINE.match(ln))


def hang_place(root: Path, printed: str) -> tuple[str, list[tuple[str, int, str]]]:
    """E-323: where a hanging run was, from the last stack pytest printed: (the test function, the project's own
    frames, innermost first). ("", []) when there is none."""
    at = printed.rfind("Timeout (")
    if at < 0:
        return "", []
    best: list[tuple[str, int, str]] = []
    here: list[tuple[str, int, str]] = []
    for ln in [*printed[at:].splitlines(), "Thread 0x"]:
        if ln.startswith(("Thread 0x", "Current thread 0x")):
            best, here = max(best, here, key=len), []
        elif (m := _STACK_FRAME.match(ln)):
            try:
                rel = Path(m.group(1)).resolve().relative_to(Path(root).resolve())
            except (ValueError, OSError):
                continue
            if not {"site-packages", ".venv", "venv", "env"} & set(rel.parts):
                here.append((rel.as_posix(), int(m.group(2)), m.group(3)))
    test = next((f for p, _, f in reversed(best) if p.rsplit("/", 1)[-1].startswith("test_") or p.endswith("_test.py")), "")
    return test, best


def hang_report(root: Path, limit: float, out: str, err: str, first_failure) -> str:
    """E-323 (live 2026-12-23: "Tests timed out after 120s." eight times, 16 minutes, and the model guessed at the
    cause each time): which test never ended, the line it was on, how the tests before it went, and the first of
    their failures. `first_failure()` runs the tests up to the first failing one."""
    printed = f"{out}\n{err}"
    test, frames = hang_place(root, printed)
    head = f"Tests timed out after {limit:.0f}s"
    if frames:
        rel, line, func = frames[0]
        head += f": {test or 'a test'} never ended, it was at {rel}:{line} in {func}"
    rows = [head]
    if frames:
        try:
            code = (Path(root) / rel).read_text(encoding="utf-8", errors="replace").splitlines()[line - 1].strip()
            rows.append(f"  > {code[:160]}")
        except (OSError, IndexError):
            pass
        if len(frames) > 1:
            rows.append("  called from: " + " <- ".join(f"{p}:{n} in {f}" for p, n, f in frames[1:5]))
        rows.append("Most likely a loop there that never ends (a case in which nothing moves forward), or it waits for "
                    "something.")
    marks = "".join(re.findall(r"^(?:\S+\.py )?([.FEsxX]+)(?=\s|\[|$|Timeout)", out, re.M))
    failed = marks.count("F") + marks.count("E") + len(re.findall(r" (?:FAILED|ERROR)\b", out))
    passed = marks.count(".") + len(re.findall(r" PASSED\b", out))
    if failed or passed:
        rows.append(f"Before it: {passed} passed, {failed} failed (so the imports and the test setup work).")
    if failed:
        try:
            shown = capsule(first_failure() or "", max_tests=1)
        except (subprocess.TimeoutExpired, OSError):
            shown = ""
        if shown:
            rows.append("The first failing test:\n" + shown.rsplit("\n\n", 1)[0])
    if not frames and (tail := [ln for ln in printed.splitlines() if ln.strip()][-10:]):
        rows.append("The last lines it printed:\n" + "\n".join(tail))
    return "\n".join(rows)


def fail_count(out: str) -> int:
    """How many tests failed, to compare two runs. A run that never ended is worse than any that did."""
    summary = test_summary(out)
    if "Tests timed out" in summary:
        return 10**6
    found = [int(n) for n in re.findall(r"(\d+) (?:failed|errors?)\b", summary)]
    return sum(found) if found else 10**5  # it did not even start


def run_tests(ws: Workspace, command: str | None = None, extra: list[str] | None = None,
              folder: str = "") -> TestRun:
    """`folder`: run inside one project folder of the workspace (E-126), as you would run that project's tests."""
    cmd = command or ws.test_command
    cwd = ws.path(folder) if folder else ws.root
    args = split_command(cmd)
    if extra:
        if "pytest" not in cmd:
            raise ToolError(f"The test command '{cmd}' is not pytest: run_tests cannot select a file or keyword.")
        args += extra
    if args and args[0] in ("python", "python3", "py"):
        args[0] = ws.python or project_python(cwd if any((cwd / v).is_dir() for v in (".venv", "venv", "env")) else ws.root)
    t0 = time.monotonic()
    # E-191: no tokens in the tests' environment; E-192: a timeout ends the tests' whole process tree
    from app.core import proc as P
    from app.core.scrub import child_env
    env = child_env(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    limit = ws.test_timeout_s or TEST_TIMEOUT_S
    if "pytest" in cmd:  # E-323: a test that hangs prints where it is; without this a timeout said nothing
        env["PYTEST_ADDOPTS"] = f"{env.get('PYTEST_ADDOPTS', '')} -o faulthandler_timeout={max(1, limit // 4)}".strip()
    if folder or ws.pythonpath:  # E-208: a project's tests may import it from the workspace root (`from calculator_app.engine ...`)
        env["PYTHONPATH"] = os.pathsep.join(x for x in (env.get("PYTHONPATH", ""), str(ws.root) if folder else "",
                                                        ws.pythonpath) if x)
    def _go(argv: list[str], seconds: float):
        return P.run(argv, cwd=cwd, capture_output=True, text=True, timeout=seconds, encoding="utf-8",
                     errors="replace", env=env)

    try:
        proc = _go(args, limit)
        out, ok = (proc.stdout + _without_stacks(proc.stderr)).strip(), proc.returncode == 0
    except subprocess.TimeoutExpired as exc:
        out, ok = hang_report(ws.root, limit, _text(exc.output), _text(exc.stderr),
                              lambda: _go([*args, "-x"], FIRST_FAILURE_S).stdout if "pytest" in cmd else ""), False
    except OSError as exc:
        out, ok = f"Could not run '{cmd}': {exc}", False
    secs = time.monotonic() - t0
    last = test_summary(out) or ("passed" if ok else "failed")
    full_path = ""
    if ws.spill_dir is not None:
        ws.spill_dir.mkdir(parents=True, exist_ok=True)
        f = ws.spill_dir / f"tests-{int(time.time() * 1000)}.txt"
        f.write_text(out, encoding="utf-8")
        full_path = str(f)
    shown = failing_part(out, ok)
    gone = re.search(r"(?:file or directory not found|no such file or directory):\s*(\S+)", out, re.I) if not ok else None
    if gone:  # E-159 (live 2026-11-20): 3 runs of a test-first task's check before its test was written
        shown += (f"\n\nThe test file `{gone.group(1)}` does not exist yet. If your task is to write it (test first), "
                  "write it now with write_file, then run it.")
    if not ok:
        shown += own_package_hint(ws.root, out) + exit_code_hint(out)
    if len(shown) > MAX_OUTPUT_CHARS:
        head, tail = shown[: MAX_OUTPUT_CHARS // 5], shown[-(MAX_OUTPUT_CHARS * 4 // 5):]  # D-102 P13 (Qwen Code)
        shown = f"{head}\n… {len(shown) - len(head) - len(tail)} characters cut …\n{tail}"
    return TestRun(ok, last, shown, full_path, secs, raw=out)


SCRIPT_TIMEOUT_S = 120


def run_script(ws: Workspace, path: str, args: str = "") -> str:
    """D-111 W4 / E-284: run a project .py file with the project's Python, in the project folder, with a time limit.
    Files it changes are backed up into the journal (so a failed task is undone, as with any edit)."""
    full = ws.path(path)
    if full.suffix != ".py" or not full.is_file():
        raise ToolError(f"{path} is not a Python file of the project. Write the script first, then run it.")
    from app.core import deletes
    if deletes.is_delete_command(args or ""):
        raise ToolError(f"Nothing ran: `{args}` is not an argument of {path}. " + deletes.USE_TOOL.split(": ", 1)[1])
    deletes.check_script(ws, full)  # E-349: a script that deletes files never runs unasked
    from app.core import proc as P
    from app.core import shell_backup
    from app.core.scrub import child_env
    py = ws.python or project_python(ws.root)
    argv = [py, str(full), *split_command(args or "")]

    def _run(_command: str) -> tuple[str, bool]:
        try:
            r = P.run(argv, cwd=str(ws.root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                      timeout=SCRIPT_TIMEOUT_S, env=child_env(PYTHONIOENCODING="utf-8"))
        except subprocess.TimeoutExpired:
            return f"✗ {path} ran longer than {SCRIPT_TIMEOUT_S}s and was stopped.", False
        out = (r.stdout + r.stderr).strip()
        tail = "\n".join(out.splitlines()[-60:])
        return (f"{'✓' if r.returncode == 0 else '✗'} {path} exit {r.returncode}\n{tail}").strip(), r.returncode == 0

    out, _ok = shell_backup.run_with_backup(ws, f"python {path} {args}".strip(), _run)
    return out


# ── tool specs for the model (kept short: the whole prompt stays under ~3K tokens) ──────────────────────────

TOOL_SPECS = [
    {"name": "list_files", "description": "List files in the workspace (or a folder).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}},
    {"name": "read_file", "description": "Read a text file with line numbers (big files: an outline, then a part "
                                        "with start/end). Read before editing. Outside the project: its full path "
                                        "(asks the user).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start": {"type": "integer"},
                                                     "end": {"type": "integer"}}, "required": ["path"]}},
    {"name": "search", "description": "Find a regex in files; returns file:line: text.",
     "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}},
                    "required": ["pattern"]}},
    {"name": "package_info", "description": "An installed library's version and names; check before using its API.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "make_dir", "description": "Create a folder (and parent folders) in the project.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "delete_file", "description": "Delete a file or a whole folder (asks the user; /undo brings it back). "
     "Never delete with a script or a command.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "write_file", "description": "Create a file, or replace a file you have read, with the full content.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                    "required": ["path", "content"]}},
    {"name": "edit_file", "description": "Replace one exact block of lines `old` with `new` in a file you have read.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old": {"type": "string"},
                                                     "new": {"type": "string"}}, "required": ["path", "old", "new"]}},
    {"name": "append_file", "description": "Add content to the end of a file you wrote or read. Long files: "
     "write_file the first ~60 lines, then append_file the rest.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                    "required": ["path", "content"]}},
    {"name": "check_code", "description": "Find Python errors that crash at run time (undefined names, unbound "
     "variables). Use before running a program.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}},
    {"name": "run_tests", "description": "Run the tests (all, one file or a keyword; first_failure stops at the "
     "first failure, with its traceback). Returns pass/fail and output.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "keyword": {"type": "string"},
                                                     "first_failure": {"type": "boolean"}}}},
    {"name": "run_script", "description": "Run a Python file of the project (e.g. a script that changes a workbook); "
     "its changes are backed up. Returns its output.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "args": {"type": "string"}},
                    "required": ["path"]}},
    {"name": "finish", "description": "Call when the tests pass, with a one-line summary of what you did.",
     "parameters": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}},
]
