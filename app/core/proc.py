"""Child processes that die with their children (E-192).

`proc.kill()` and `subprocess.run(timeout=...)` end only the process CodeMitra started; `npm.cmd` -> node, a uvicorn
reloader or a test that started a server kept running after a timeout and held RAM and ports. Everything CodeMitra
starts for the model goes through `popen_kw()` and is ended with `kill_tree()`.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys

WINDOWS = sys.platform == "win32"


def popen_kw() -> dict:
    """Extra Popen arguments so the whole tree can be ended later (a new session on POSIX; Windows uses taskkill /T)."""
    return {} if WINDOWS else {"start_new_session": True}


def kill_tree(proc: subprocess.Popen) -> None:
    """End `proc` and every process it started. Never raises."""
    if proc.poll() is not None and WINDOWS:
        return
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired, ProcessLookupError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def run(args, *, timeout: float, input: str | None = None, **kw) -> subprocess.CompletedProcess:
    """`subprocess.run` with output captured, that ends the whole tree on timeout (raises TimeoutExpired, like run)."""
    kw.pop("capture_output", None)
    kw.setdefault("stdout", subprocess.PIPE)
    kw.setdefault("stderr", subprocess.PIPE)
    stdin = subprocess.PIPE if input is not None else kw.pop("stdin", None)
    with subprocess.Popen(args, stdin=stdin, **popen_kw(), **kw) as p:
        try:
            out, err = p.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(p)
            try:  # E-323: what it printed before it hung says where it hung
                out, err = p.communicate(timeout=10)
            except subprocess.TimeoutExpired as late:
                out, err = late.output, late.stderr
            raise subprocess.TimeoutExpired(args, timeout, output=out, stderr=err) from None
        except BaseException:
            kill_tree(p)
            raise
    return subprocess.CompletedProcess(args, p.returncode, out, err)
