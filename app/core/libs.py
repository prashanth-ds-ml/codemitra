"""W6 / W7 (D-111): a project's own .venv and its libraries, done by code with uv.

Used by `/add <library>` (W7), by `/try` when the app crashes on a library its .venv lacks (W6), and by `/new` (W7).
Every subprocess has a timeout; nothing here asks: the callers ask y/n first (default no).
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

VENV_TIMEOUT_S = 120
INSTALL_TIMEOUT_S = 600

# The import name is not always the name to install
PIP_NAMES = {"cv2": "opencv-python", "PIL": "pillow", "sklearn": "scikit-learn", "yaml": "pyyaml",
             "bs4": "beautifulsoup4", "dotenv": "python-dotenv", "dateutil": "python-dateutil", "fitz": "pymupdf",
             "docx": "python-docx", "pptx": "python-pptx", "serial": "pyserial", "skimage": "scikit-image",
             "Crypto": "pycryptodome", "attr": "attrs", "jwt": "pyjwt", "magic": "python-magic"}
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*(\[[A-Za-z0-9_,\-]+\])?([<>=!~]=?[A-Za-z0-9_.*+\-]+)?$")


def pip_name(module: str) -> str:
    return PIP_NAMES.get(module, module.replace("_", "-"))


def valid_name(name: str) -> bool:
    return bool(_NAME.match(name or ""))


def bare(name: str) -> str:
    """`pandas>=2` -> `pandas`, `uvicorn[standard]` -> `uvicorn`."""
    return re.split(r"[\[<>=!~]", name, maxsplit=1)[0]


def venv_python(root: Path) -> str:
    """The project's own .venv Python, or '' when it has none."""
    for venv in (".venv", "venv"):
        for exe in ("Scripts/python.exe", "bin/python"):
            cand = Path(root) / venv / exe
            if cand.is_file():
                return str(cand)
    return ""


def _run(args: list[str], cwd: Path, timeout: float) -> tuple[bool, str]:
    """One command; (ok, output). Tests replace this to keep uv and the network out."""
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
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


def dependency_file(root: Path) -> Path:
    """Where the project lists its libraries: pyproject.toml if it has one, else requirements.txt (made if missing)."""
    py = Path(root) / "pyproject.toml"
    return py if py.is_file() else Path(root) / "requirements.txt"


def listed(text: str, name: str) -> bool:
    want = bare(name).lower().replace("_", "-")
    return any(bare(x.strip()).lower().replace("_", "-") == want
               for x in re.findall(r"^\s*([A-Za-z0-9][^\s#;\"']*)", text, re.M) + re.findall(r"[\"']([^\"']+)[\"']", text))


def record_dependency(root: Path, name: str) -> tuple[Path, bool]:
    """Add `name` to pyproject.toml's [project] dependencies or to requirements.txt. (file, changed)."""
    path = dependency_file(root)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if path.name == "requirements.txt":
        if listed(text, name):
            return path, False
        path.write_text(text + ("" if not text or text.endswith("\n") else "\n") + name + "\n", encoding="utf-8")
        return path, True
    m = re.search(r"(?ms)^\[project\]\s*$(.*?)(?=^\[|\Z)", text)
    if m is None:
        path.write_text(text.rstrip("\n") + f"\n\n[project]\ndependencies = [\"{name}\"]\n", encoding="utf-8")
        return path, True
    section = m.group(1)
    deps = re.search(r"(?ms)^dependencies\s*=\s*\[(.*?)\]", section)
    if deps and listed(deps.group(1), name):
        return path, False
    if deps:
        inner = deps.group(1)
        body = inner.rstrip()
        if "\n" in inner:  # one per line
            new_inner = body + ("," if body.strip() and not body.endswith(",") else "") + f"\n    \"{name}\",\n"
        else:
            new_inner = (body + ", " if body.strip() else "") + f"\"{name}\""
        start = m.start(1) + deps.start(1)
        end = m.start(1) + deps.end(1)
        text = text[:start] + new_inner + text[end:]
    else:
        at = m.end(1)
        text = text[:at].rstrip("\n") + f"\ndependencies = [\"{name}\"]\n" + ("\n" if text[at:] else "") + text[at:]
    path.write_text(text, encoding="utf-8")
    return path, True
