"""CodeMitra's colour schemes. Phosphor (D-031) is the default: green on black, like an old CRT terminal; `/theme` picks
another one (D-113).

The terminal's own background stays whatever the user's terminal uses; these are the text colours.
"""
from __future__ import annotations

from prompt_toolkit.styles import Style
from pygments.style import Style as PygmentsStyle
from pygments.token import Comment, Error, Generic, Keyword, Name, Number, Operator, Punctuation, String, Token
from rich.console import Console
from rich.markdown import Heading, Markdown
from rich.rule import Rule
from rich.syntax import PygmentsSyntaxTheme
from rich.theme import Theme

PHOSPHOR = {
    "bg": "#050a06",
    "panel": "#08110a",
    "edge": "#1a3320",
    "text": "#b8f0c0",
    "dim": "#5f9a68",
    "faint": "#356040",
    "accent": "#5cff7a",
    "ok": "#5cff7a",
    "err": "#ff6b5c",
    "info": "#9ef0d0",
    "add_bg": "#0f3318",
    "del_bg": "#33140f",
    "you": "#ffb84d",   # D-076: your messages in amber, the other classic phosphor colour
}

LIGHT = {   # for a light terminal: dark text, every colour at least 4.5:1 on white
    "bg": "#ffffff", "panel": "#eef5ef", "edge": "#b9d1bd", "text": "#16301c", "dim": "#4a6b52", "faint": "#5f7566",
    "accent": "#0f6b26", "ok": "#0f6b26", "err": "#b3261e", "info": "#0b5f6b", "add_bg": "#d7f2dc",
    "del_bg": "#fbdeda", "you": "#8a4b00",
}
CONTRAST = {   # blue and orange instead of green and red, for colour-blind eyes; brighter on black
    "bg": "#000000", "panel": "#101418", "edge": "#5a6b7a", "text": "#f2f5f7", "dim": "#b4c0ca", "faint": "#8c9aa6",
    "accent": "#6cc3ff", "ok": "#6cc3ff", "err": "#ffa24d", "info": "#d3e9ff", "add_bg": "#0c2f4a",
    "del_bg": "#4a2a08", "you": "#ffe27a",
}
SCHEMES = {"phosphor": PHOSPHOR, "light": LIGHT, "contrast": CONTRAST}
ABOUT = {"phosphor": "Phosphor: green on black (the default)", "light": "Light: for a white or light terminal",
         "contrast": "Contrast: blue and orange, easier with colour-blind eyes"}

P = dict(PHOSPHOR)   # the colours in use; `use` changes them in place
_name = "phosphor"


def _rich_theme() -> Theme:
    return Theme({
        "m.text": P["text"],
        "m.dim": P["dim"],
        "m.faint": P["faint"],
        "m.accent": P["accent"],
        "m.accent.b": f"bold {P['accent']}",
        "m.ok": P["ok"],
        "m.err": P["err"],
        "m.info": P["info"],
        "m.tool": f"bold {P['text']}",
        "m.add": f"{P['ok']} on {P['add_bg']}",
        "m.del": f"{P['err']} on {P['del_bg']}",
        # rich Markdown elements, so replies follow the scheme
        "markdown.h1": f"bold {P['accent']}",
        "markdown.h2": f"bold {P['accent']}",
        "markdown.h3": f"bold {P['text']}",
        "markdown.code": P["info"],
        "markdown.link": P["info"],
        "markdown.link_url": P["dim"],
        "markdown.item.bullet": P["accent"],
        "markdown.item.number": P["accent"],
        "markdown.block_quote": P["dim"],
        "markdown.hr": P["faint"],
        "markdown.strong": f"bold {P['accent']}",
        "markdown.em": f"italic {P['text']}",
        "markdown.table.header": f"bold {P['accent']}",
        "markdown.table.border": P["edge"],
        "m.you": P["you"],
        "status.spinner": P["accent"],
    })


THEME = _rich_theme()


def _code_theme() -> PygmentsSyntaxTheme:
    """Code blocks in CodeMitra's colours (D-076): Rich's default (monokai) is pink and yellow on grey."""
    class _Code(PygmentsStyle):
        background_color = P["panel"]
        styles = {
            Token: P["text"],
            Comment: f"italic {P['dim']}",
            Keyword: f"bold {P['accent']}",
            Name.Function: P["info"],
            Name.Class: f"bold {P['info']}",
            Name.Builtin: P["info"],
            Name.Decorator: P["you"],
            String: P["you"],
            Number: P["you"],
            Operator: P["dim"],
            Punctuation: P["dim"],
            Generic.Deleted: P["err"],
            Generic.Inserted: P["ok"],
            Error: P["err"],
        }
    return PygmentsSyntaxTheme(_Code)


CODE_THEME = _code_theme()


def name() -> str:
    return _name


def use(scheme: str, console: Console | None = None) -> bool:
    """Switch the colours, on `console` too when given. False for an unknown name."""
    global THEME, CODE_THEME, _name
    if scheme not in SCHEMES:
        return False
    P.clear()
    P.update(SCHEMES[scheme])
    _name, THEME, CODE_THEME = scheme, _rich_theme(), _code_theme()
    if console is not None:
        console.push_theme(THEME)
    return True


def load_saved() -> None:
    """The scheme picked with /theme."""
    from app.ui import prefs
    use(str(prefs.load().get("theme") or "phosphor"))


class _LeftHeading(Heading):
    """Headings on the left like everything else (D-056 A10): rich centres them, far right in a wide window."""

    def __rich_console__(self, console, options):
        text = self.text.copy()
        text.justify = "left"
        yield text
        if self.tag == "h1":
            yield Rule(style="m.faint", characters="─")


class _Markdown(Markdown):
    elements = {**Markdown.elements, "heading_open": _LeftHeading}


def md(text: str) -> Markdown:
    """Markdown as CodeMitra shows it: the theme's styles and Phosphor code blocks. Use this, not Markdown()."""
    return _Markdown(text or "", code_theme=CODE_THEME)


def apply(console: Console) -> Console:
    """Push the CodeMitra theme onto an existing console (keeps every caller's Console object)."""
    load_saved()
    console.push_theme(THEME)
    from app.ui.bottom import one_at_a_time
    from app.ui.wrap import Wrapping
    one_at_a_time(console)
    if not any(isinstance(h, Wrapping) for h in console._render_hooks):
        console.push_render_hook(Wrapping(console))  # D-115: long lines wrap under their own text
    return console


def prompt_style() -> Style:
    """prompt_toolkit style for the input line and the status line under it."""
    return Style.from_dict({
        "": P["you"],  # D-076: what you type (and what stays on screen after enter) is amber
        "prompt": f"bold {P['accent']}",
        "bottom-toolbar": f"noreverse {P['dim']}",
        "bottom-toolbar.text": f"noreverse {P['dim']}",
        "status": f"noreverse {P['dim']}",
        "status.accent": f"noreverse {P['accent']}",
        "status.warn": f"noreverse {P['err']}",
        "status.rule": f"noreverse {P['faint']}",
        "menu": "bg:default",  # E-348: the library gives every "menu" a grey block
        "completion-menu": f"bg:{P['panel']} {P['text']}",
        "completion-menu.completion.current": f"bg:{P['add_bg']} {P['accent']}",
        "completion-menu.meta.completion": f"bg:{P['panel']} {P['dim']}",
        "completion-menu.meta.completion.current": f"bg:{P['add_bg']} {P['text']}",
        "placeholder": f"noreverse {P['faint']}",
        "placeholder.key": f"noreverse {P['dim']}",
    })
