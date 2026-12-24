"""The packages CodeMitra needs, put into the install it runs from (D-117). Only Python's own modules are used here:
this runs when the others may be missing.

`uv tool install --reinstall` deletes the whole install first, which Windows refuses while any CodeMitra is open, and
leaves it half deleted (E-345). `uv pip install` into the same install only adds or changes what is not right yet.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]  # the clone CodeMitra runs from
TIMEOUT_S = 600
SETUP = "powershell -ExecutionPolicy Bypass -File setup.ps1" if os.name == "nt" else "sh setup.sh"


def missing(src: Path = SOURCE) -> list[str]:
    """The packages in pyproject.toml that are not installed, or in a version it does not accept."""
    import tomllib
    from importlib import metadata
    try:
        wanted = tomllib.loads((src / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    except (OSError, KeyError, ValueError):
        return []  # not run from a clone: whoever installed it brought the packages
    try:
        from packaging.requirements import Requirement
    except ImportError:
        return ["packaging"]  # half of the install is gone
    out = []
    for line in wanted:
        req = Requirement(line)
        if req.marker and not req.marker.evaluate():
            continue
        try:
            ok = req.specifier.contains(metadata.version(req.name), prereleases=True)
        except (metadata.PackageNotFoundError, TypeError):
            ok = False
        if not ok:
            out.append(req.name)
    return out


def _uv() -> str | None:
    exe = Path.home() / ".local" / "bin" / ("uv.exe" if os.name == "nt" else "uv")
    return shutil.which("uv") or (str(exe) if exe.is_file() else None)


def by_hand(src: Path = SOURCE) -> str:
    return f"Close every CodeMitra window, then in {src} run `{SETUP}`"


def packages(src: Path = SOURCE) -> tuple[bool, str]:
    """Install what is missing. (ok, what went wrong and what to do)."""
    uv = _uv()
    if uv is None:
        return False, f"uv was not found. {by_hand(src)}"
    try:
        p = subprocess.run([uv, "pip", "install", "--python", sys.executable, "-r", str(src / "pyproject.toml")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{exc}. {by_hand(src)}"
    if p.returncode != 0:
        return False, f"{p.stderr.strip()[-400:]}\n{by_hand(src)}"
    return True, ""


def rebuild() -> None:
    """The install has an older Python: it must be made again, which cannot be done from inside it. The setup script
    does it, in its own window on Windows (it waits for this one to close)."""
    print(f"CodeMitra needs Python 3.12 now; this install has {sys.version.split()[0]}.", file=sys.stderr, flush=True)
    try:
        if os.name == "nt":
            subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                              str(SOURCE / "setup.ps1")], cwd=SOURCE, creationflags=0x00000010)  # its own window
            sys.exit("The setup opened in a new window and does the rest. When it is done, start codemitra again.")
        os.execvp("sh", ["sh", str(SOURCE / "setup.sh")])
    except OSError as exc:
        sys.exit(f"The setup could not be started ({exc}). {by_hand()}")


def ensure() -> None:
    """At the start of the `codemitra` command, before anything else is loaded: after an update by an older CodeMitra
    the new packages are not there yet."""
    if Path(sys.argv[0]).stem.lower() != "codemitra":
        return  # tests, the background work, `python -m ...`
    if sys.version_info < (3, 12):
        rebuild()
    need = missing()
    if not need:
        return
    print(f"CodeMitra has new packages: {', '.join(need)}. Installing them once ...", file=sys.stderr, flush=True)
    ok, why = packages()
    if not ok:
        sys.exit(f"The packages could not be installed: {why}")
    import importlib
    importlib.invalidate_caches()
    print("Done.", file=sys.stderr, flush=True)
