"""E-220: a page check for web apps started by `/try` (gap 5 in FLOWS_AND_TOOLS). A headless browser loads the page
and reports what a person would see go wrong without a traceback in the server log: errors in the page's own
JavaScript, requests that failed (4xx / 5xx), a blank page. Code only, no model; a screenshot is kept.

Runs in its own process (Playwright's sync API cannot run inside an asyncio loop, and a browser crash must not take
the chat down), with a timeout. Without Playwright the check is skipped and says how to add it.

  python -m app.core.page_check URL SCREENSHOT.png     -> one JSON line
"""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from app.plural import counted

TIMEOUT_S = 60          # the whole check, browser start included
LOAD_TIMEOUT_MS = 20_000
SETTLE_MS = 2_500       # Streamlit and other script-built pages draw after "load"
MAX_ITEMS = 5
INSTALL_HINT = "uv tool install --force --editable <codemitra folder> --with playwright, then: playwright install chromium"


@dataclass
class PageCheck:
    ok: bool                      # loaded, no page errors, no failed requests, not blank
    title: str = ""
    text_chars: int = 0
    blank: bool = False           # no text and the screenshot is one colour (a canvas game has no text)
    errors: list[str] = field(default_factory=list)    # uncaught errors and console.error lines
    failed: list[str] = field(default_factory=list)    # "GET /api/x 500"
    shot: str = ""
    skipped: str = ""             # why there was no check (Playwright missing, timeout)

    def text(self) -> str:
        if self.skipped:
            return f"Page check skipped: {self.skipped}."
        head = (f"Page check (headless browser): \"{self.title or 'no title'}\", {self.text_chars} characters of "
                f"text" + (": **the page looks blank**" if self.blank else ""))
        lines = [head]
        if self.errors:
            lines.append(f"**{counted(len(self.errors), 'error')} in the page:** " + " · ".join(self.errors[:MAX_ITEMS]))
        if self.failed:
            lines.append(f"**{counted(len(self.failed), 'failed request')}:** " + " · ".join(self.failed[:MAX_ITEMS]))
        if self.ok:
            lines.append("No errors in the page.")
        if self.shot:
            lines.append(f"Screenshot: `{self.shot}`")
        return "\n".join(lines)


def run(url: str, shot: Path, *, timeout_s: float = TIMEOUT_S, python: str | None = None) -> PageCheck:
    shot.parent.mkdir(parents=True, exist_ok=True)
    try:
        p = subprocess.run([python or sys.executable, "-m", "app.core.page_check", url, str(shot)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return PageCheck(False, skipped=f"the page did not finish loading in {timeout_s:.0f} s")
    except OSError as exc:
        return PageCheck(False, skipped=f"could not start the check ({exc})")
    line = next((x for x in reversed(p.stdout.splitlines()) if x.startswith("{")), "")
    try:
        d = json.loads(line)
    except ValueError:
        return PageCheck(False, skipped=f"the check failed ({(p.stderr or p.stdout).strip()[-200:] or 'no output'})")
    return PageCheck(**d)


def _check(url: str, shot: str) -> dict:
    try:
        from playwright.sync_api import Error as PwError
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "skipped": f"Playwright is not installed for CodeMitra ({INSTALL_HINT})"}
    errors: list[str] = []
    failed: list[str] = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.on("pageerror", lambda e: errors.append(str(e).splitlines()[0][:200]))
                page.on("console", lambda m: m.type == "error" and errors.append(m.text.splitlines()[0][:200]))
                page.on("response", lambda r: r.status >= 400 and failed.append(
                    f"{r.request.method} {r.url[:120]} {r.status}"))
                page.on("requestfailed", lambda r: failed.append(
                    f"{r.method} {r.url[:120]} ({(r.failure or 'failed')[:60]})"))
                page.goto(url, wait_until="load", timeout=LOAD_TIMEOUT_MS)
                page.wait_for_timeout(SETTLE_MS)
                title = page.title()
                text = page.inner_text("body") if page.query_selector("body") else ""
                page.screenshot(path=shot, full_page=True)
            finally:
                browser.close()
    except PwError as exc:
        msg = str(exc).splitlines()[0][:200]
        if "Executable doesn't exist" in str(exc):
            return {"ok": False, "skipped": "Playwright has no browser yet (run: playwright install chromium)"}
        return {"ok": False, "errors": [f"the page did not load: {msg}"]}
    # a page's own console.error for a failed request repeats it: keep each line once
    errors = list(dict.fromkeys(errors))
    failed = list(dict.fromkeys(failed))
    n = len(text.strip())
    blank = n == 0 and _one_colour(shot)
    return {"ok": not errors and not failed and not blank, "title": title[:120], "text_chars": n, "blank": blank,
            "errors": errors, "failed": failed, "shot": shot}


def _one_colour(shot: str) -> bool:
    try:
        from PIL import Image
        with Image.open(shot) as im:
            return all(lo == hi for lo, hi in im.convert("RGB").getextrema())
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    print(json.dumps(_check(sys.argv[1], sys.argv[2])))
