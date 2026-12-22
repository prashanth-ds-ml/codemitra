"""W6 / W7 (D-111): a project's own .venv and its libraries, done by code with uv.

Used by `/add <library>` (W7), by `/try` when the app crashes on a library its .venv lacks (W6), and by `/new` (W7).
Every subprocess has a timeout; nothing here asks: the callers ask y/n first (default no).
"""
from __future__ import annotations

import codecs
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

VENV_TIMEOUT_S = 120
INSTALL_TIMEOUT_S = 600

# The import name is not always the name to install
PIP_NAMES = {"cv2": "opencv-python", "PIL": "pillow", "sklearn": "scikit-learn", "yaml": "pyyaml",
             "bs4": "beautifulsoup4", "dotenv": "python-dotenv", "dateutil": "python-dateutil", "fitz": "pymupdf",
             "docx": "python-docx", "pptx": "python-pptx", "serial": "pyserial", "skimage": "scikit-image",
             "Crypto": "pycryptodome", "attr": "attrs", "jwt": "pyjwt", "magic": "python-magic"}
_LIMIT = r"[<>=!~]=?[A-Za-z0-9_.*+\-]+"
_NAME = re.compile(rf"^[A-Za-z0-9][A-Za-z0-9_.\-]*(\[[A-Za-z0-9_,\-]+\])?({_LIMIT}(,{_LIMIT})*)?$")


def pip_name(module: str) -> str:
    return PIP_NAMES.get(module, module.replace("_", "-"))


def valid_name(name: str) -> bool:
    return bool(_NAME.match(name or ""))


def clean_name(typed: str) -> str:
    """What you typed after /add: `"pandas >= 2"` -> `pandas>=2` (the quotes and the spaces around a limit)."""
    name = (typed or "").strip()
    if len(name) >= 2 and name[0] == name[-1] and name[0] in "\"'":
        name = name[1:-1].strip()
    return re.sub(r"\s*([<>=!~,]+)\s*", r"\1", name)


def bare(name: str) -> str:
    """The library a requirement names, as pip compares it: `Pandas >= 2` -> `pandas`, `a_b[c]` -> `a-b`."""
    return re.sub(r"[-_.]+", "-", re.split(r"[\[<>=!~;@(\s]", name.strip(), maxsplit=1)[0]).lower()


def venv_python(root: Path) -> str:
    """The project's own .venv Python, or '' when it has none."""
    for venv in (".venv", "venv"):
        for exe in ("Scripts/python.exe", "bin/python"):
            cand = Path(root) / venv / exe
            if cand.is_file():
                return str(cand)
    return ""


def _run(args: list[str], cwd: Path, timeout: float) -> tuple[bool, str]:
    """One command; (ok, output); a timeout ends it with everything it started (E-303). Tests replace this to keep
    uv and the network out."""
    from app.core import proc as P
    try:
        p = P.run(args, cwd=cwd, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"`{' '.join(args[:4])}` took longer than {timeout:.0f} s and was stopped"
    except OSError as exc:
        return False, f"could not run `{args[0]}`: {exc}"
    return p.returncode == 0, ((p.stdout or "") + (p.stderr or "")).strip()


def uv() -> str:
    return shutil.which("uv") or ""


def create_venv(root: Path) -> tuple[bool, str]:
    """`uv venv .venv` in the project."""
    exe = uv()
    if not exe:
        return False, "uv is not installed (https://docs.astral.sh/uv/), so no .venv was made"
    return _run([exe, "venv", ".venv"], Path(root), VENV_TIMEOUT_S)


def install(root: Path, names: list[str]) -> tuple[bool, str]:
    """Install into the project's .venv with uv (pip in that Python when uv is missing)."""
    py = venv_python(root)
    if not py:
        return False, "the project has no .venv"
    exe = uv()
    args = [exe, "pip", "install", "--python", py, *names] if exe else [py, "-m", "pip", "install", *names]
    return _run(args, Path(root), INSTALL_TIMEOUT_S)


def _toml(text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return {}


def dependency_file(root: Path) -> Path:
    """Where the project lists its libraries: pyproject.toml, unless it only holds tool settings (ruff, pytest); then
    requirements.txt (made if missing)."""
    py = Path(root) / "pyproject.toml"
    if py.is_file():
        data = _toml(py.read_text(encoding="utf-8", errors="replace"))
        only_tools = set(data) and set(data) <= {"tool", "build-system"} and "poetry" not in data.get("tool", {})
        if not only_tools:
            return py
    return Path(root) / "requirements.txt"


def _read(path: Path) -> tuple[str, bytes, str]:
    """(text, byte-order mark, encoding), line endings as they are. Windows PowerShell's `>` writes UTF-16."""
    raw = path.read_bytes() if path.is_file() else b""
    for bom, enc in ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be")):
        if raw.startswith(bom):
            return raw[len(bom):].decode(enc), bom, enc
    return raw.decode("utf-8"), b"", "utf-8"


def _array_end(text: str, start: int) -> tuple[int, int]:
    """For a TOML array whose `[` is just before `start`: (just after its last value or comma, its closing `]`);
    strings and comments are skipped (`"uvicorn[standard]"  # [x]`)."""
    i, last = start, start
    while i < len(text) and text[i] != "]":
        c = text[i]
        if c in "\"'":
            i += 1
            while i < len(text) and text[i] != c:
                i += 2 if text[i] == "\\" and c == '"' else 1
        elif c == "#":
            while i + 1 < len(text) and text[i + 1] != "\n":
                i += 1
            i += 1
            continue
        if not c.isspace():
            last = i + 1
        i += 1
    return last, i


def _add_to_pyproject(text: str, name: str) -> str:
    """The new text with `name` in [project] dependencies, or "" when it cannot be edited safely: the result is read
    back, and must be the old file plus this one entry."""
    before = _toml(text)
    eol = "\r\n" if "\r\n" in text else "\n"
    head = re.search(r"^[ \t]*\[[ \t]*project[ \t]*\][ \t]*(?:#[^\n]*)?\r?$", text, re.M)
    if head is None:
        return ""
    after = re.search(r"^[ \t]*\[", text[head.end():], re.M)
    end = head.end() + after.start() if after else len(text)
    deps = re.search(r"^[ \t]*dependencies[ \t]*=[ \t]*\[", text[head.end():end], re.M)
    if deps:
        start = head.end() + deps.end()
        last, close = _array_end(text, start)
        inner = text[start:close]
        comma = "," if last > start and text[last - 1] != "," else ""
        if "\n" in inner:  # one per line
            new = text[:last] + comma + text[last:close].rstrip() + f'{eol}    "{name}",{eol}' + text[close:]
        else:
            space = " " if last > start else ""
            new = text[:last] + comma + space + f'"{name}"' + text[close:]
    else:
        new = text[:end].rstrip("\r\n") + f'{eol}dependencies = ["{name}"]{eol}' + (eol if text[end:] else "") + text[end:]
    got = _toml(new)
    want = {**before, "project": {**(before.get("project") or {}), "dependencies":
                                  [*((before.get("project") or {}).get("dependencies") or []), name]}}
    dynamic = (before.get("project") or {}).get("dynamic") or []
    return new if before and got == want and "dependencies" not in dynamic else ""


def record_dependency(root: Path, name: str) -> tuple[Path, str]:
    """List `name` in pyproject.toml's [project] dependencies or in requirements.txt: (file, "listed" / "already" /
    "not_listed"). "not_listed": the file could not be changed safely and is left exactly as it was (E-300, E-301)."""
    path = dependency_file(root)
    try:
        text, bom, enc = _read(path)
        if path.name == "requirements.txt":
            if bare(name) in {bare(x) for x in re.findall(r"^\s*([A-Za-z0-9][^\r\n#]*)", text, re.M)}:
                return path, "already"
            eol = "\r\n" if "\r\n" in text else "\n"
            new = text + (eol if text and not text.endswith("\n") else "") + name + eol
        else:
            listed = (_toml(text).get("project") or {}).get("dependencies") or []
            if bare(name) in {bare(x) for x in listed if isinstance(x, str)}:
                return path, "already"
            new = _add_to_pyproject(text, name)
            if not new:
                return path, "not_listed"
        path.write_bytes(bom + new.encode(enc))
    except (OSError, UnicodeError, AttributeError, TypeError):
        return path, "not_listed"
    return path, "listed"
