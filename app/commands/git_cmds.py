"""The git commands of the chat: status summary, commit, GitHub, diff and review.

D-104 D2: moved from app/main.py without change. A name main still owns is used as `M.name`, so a patch
on `app.main` still reaches it."""
import difflib
import pathlib
import re
import subprocess
from app import memory
from app import ui
from app import workflows
from app.agents import filesystem
from app.agents import reviewer as reviewer_agent

from app import main as M


def _is_git_repo(workspace: str) -> bool:
    try:
        result = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=workspace, capture_output=True,
                                text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):  # no git, or git hung: treat as not a repo
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def _git_output(workspace: str, args: list[str]) -> str:
    try:
        result = subprocess.run(["git", *args], cwd=workspace, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def _parse_git_status_counts(status_text: str) -> dict[str, int]:
    """Count staged, unstaged, and untracked entries from git status --short."""
    lines = [line for line in status_text.splitlines() if line.strip()]
    return {
        "staged": sum(1 for line in lines if not line.startswith("??") and line[0] != " "),
        "unstaged": sum(1 for line in lines if not line.startswith("??") and len(line) > 1 and line[1] != " "),
        "untracked": sum(1 for line in lines if line.startswith("??")),
        "total": len(lines),
    }


def _build_git_summary(workspace: str) -> str:
    """Return a compact branch-aware git summary for operator status surfaces."""
    if not _is_git_repo(workspace):
        return "Not a git repository"

    branch = _git_output(workspace, ["rev-parse", "--abbrev-ref", "HEAD"]) or "unknown"
    if branch == "HEAD":
        commit = _git_output(workspace, ["rev-parse", "--short", "HEAD"])
        branch = f"detached at {commit}" if commit else "detached HEAD"

    upstream = _git_output(workspace, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    counts = _parse_git_status_counts(_git_output(workspace, ["status", "--short"]))
    if counts["total"] == 0:
        state = "clean"
    else:
        parts = []
        if counts["staged"]:
            parts.append(f"{counts['staged']} staged")
        if counts["unstaged"]:
            parts.append(f"{counts['unstaged']} unstaged")
        if counts["untracked"]:
            parts.append(f"{counts['untracked']} untracked")
        state = ", ".join(parts) if parts else f"{counts['total']} changed"

    upstream_text = f" · upstream `{upstream}`" if upstream else ""
    return f"`{branch}`{upstream_text} · {state}"


def _build_commit_readiness(workspace: str) -> str:
    """Return a deterministic commit-readiness summary from git status."""
    if not _is_git_repo(workspace):
        return "Not a git repository"

    counts = _parse_git_status_counts(_git_output(workspace, ["status", "--short"]))
    if counts["total"] == 0:
        return "Clean working tree; nothing to commit"
    if counts["staged"] == 0:
        pending = counts["unstaged"] + counts["untracked"]
        return f"Not ready: no staged changes ({pending} unstaged/untracked)"
    if counts["unstaged"] == 0 and counts["untracked"] == 0:
        return f"Ready: {counts['staged']} staged change{'s' if counts['staged'] != 1 else ''}"

    leftovers = []
    if counts["unstaged"]:
        leftovers.append(f"{counts['unstaged']} unstaged")
    if counts["untracked"]:
        leftovers.append(f"{counts['untracked']} untracked")
    return (
        f"Partially ready: {counts['staged']} staged, "
        f"{' and '.join(leftovers)} outside the commit"
    )


COMMIT_DIFF_MAX_CHARS = 24_000  # about 6K tokens: room for the prompt and the reply


def _generate_commit_message(workspace: str, llm, *, staged: bool = True) -> str | None:
    """Generate a suggested commit message from the diff using the LLM."""
    if not _is_git_repo(workspace):
        return None
    # Plain git with a timeout (E-027): the git_diff tool's reply is "✓ git diff\n(no diff)"
    # when nothing changed, which the old check missed, so the model drafted from nothing.
    args = ["git", "diff", "--cached"] if staged else ["git", "diff"]
    try:
        result = subprocess.run(args, cwd=workspace, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired:
        return None
    diff_output = (result.stdout or "").strip() if result.returncode == 0 else ""
    if not diff_output:
        return None
    if len(diff_output) > COMMIT_DIFF_MAX_CHARS:  # audit: a big diff was cut silently by the model's context
        try:
            stat = subprocess.run([*args, "--stat"], cwd=workspace, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=30).stdout.strip()
        except subprocess.TimeoutExpired:
            stat = ""
        diff_output = (f"{stat}\n\n(The diff is {len(diff_output):,} characters; only the first "
                       f"{COMMIT_DIFF_MAX_CHARS:,} follow. The summary above lists every file.)\n\n"
                       + diff_output[:COMMIT_DIFF_MAX_CHARS])

    prompt = (
        "Generate a concise, conventional commit message for the following diff.\n"
        "Format: <type>(<scope>): <subject>\n\n"
        "Types: feat, fix, refactor, chore, docs, test, perf, build, ci\n"
        "Rules:\n"
        "  - Single line subject (max 72 chars)\n"
        "  - Imperative mood (add, fix, remove, not added, fixed, removed)\n"
        "  - No trailing period\n"
        "  - If multiple logical changes, suggest multiple commits\n"
        "Output ONLY the commit message, nothing else.\n\n"
        f"Diff:\n{diff_output}"
    )

    from langchain_core.messages import HumanMessage
    with M.console.status("[m.dim]Generating commit message...[/m.dim]", spinner_style="m.accent"):
        response = llm.invoke([HumanMessage(content=prompt)])
    msg = (response.content or "").strip()
    return msg if msg else None


def _cmd_github(workspace: str, line: str, ask) -> str:
    """D-099: `/github [use <account>]`, `/push`, `/pull`. Code only, no model call; push asks first."""
    from app.core import github as GH
    parts = line.split()
    head = parts[0].lower()
    if head == "/github":
        if len(parts) >= 3 and parts[1].lower() == "use":
            return GH.use(parts[2])
        name = GH.account()
        login, problem = GH.whoami(workspace)
        lines = [f"**GitHub:** signed in as **{login}** (checked with GitHub's MCP server)" if login else
                 f"**GitHub:** not connected: {problem}",
                 f"Account setting: `{name or 'gh active account'}` · logged in with gh: "
                 f"{', '.join(GH.accounts()) or 'none'}"]
        if login and name and login.lower() != name.lower():
            lines.append(f"⚠  the token signs in as {login}, not {name}")
        st = GH.state(workspace, fetch=False)
        if st.get("repo"):
            lines.append(f"This project: `{st['branch'] or 'detached'}` → {st['url'] or 'no remote'}")
        lines.append("Switch: `/github use <account>` · `/push` · `/pull` (or say \"push it to github\")")
        return "\n\n".join(lines)
    name = GH.account()
    tok = GH.token(name)
    if name and not tok:
        return f"No gh login for `{name}` on this machine: run `gh auth login` in a terminal, or `/github use <account>`."
    st = GH.state(workspace, tok)
    if head == "/pull":
        text, verdict = GH.pull_preview(st, name)
        if verdict != "go":
            return text
        _, out = GH.pull(workspace, st, tok)
        return f"{text}\n\n{out}"
    text, verdict = GH.push_preview(st, name)
    if verdict == "no_remote":
        repo = pathlib.Path(workspace).resolve().name
        if not ask(f"No remote yet. Create a private GitHub repository `{repo}`{GH._who(name)} and push to it?"):
            return "Not pushed. (A remote of your own: `! git remote add origin <url>`, then `/push`.)"
        url, problem = GH.create_repo(workspace, repo, True, approve=lambda *_: True)
        if problem:
            return f"Could not create the repository: {problem}"
        ok, out = GH.git(workspace, ["remote", "add", "origin", url], timeout=30)
        if not ok:
            return f"Created {url}, but adding it as `origin` failed: {out}"
        st = GH.state(workspace, tok)
        text, verdict = GH.push_preview(st, name)
    if verdict != "go":
        return text
    M.console.print(M.Markdown(text))
    if not ask("Push now?"):
        return "Not pushed."
    _, out = GH.push(workspace, st, tok)
    return out


def _cmd_commit(workspace: str, llm, message: str | None = None, *, staged: bool = True, generate: bool = False) -> str:
    """Handle `/commit`: commit the staged changes only, with an optional drafted message.

    Never stages and never pushes. E-027: it used the git_commit tool, which runs
    `git add -A` first, so unstaged and untracked files were committed too.
    """
    if not _is_git_repo(workspace):
        return "Not a git repository."

    # `--quiet` exits 1 when something is staged, 0 when nothing is.
    try:
        staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=workspace,
                                capture_output=True, timeout=30).returncode == 1
    except subprocess.TimeoutExpired:
        return "✗ git diff timed out after 30 s."
    if not staged:
        return ("Nothing is staged. `/commit` commits staged changes only: "
                "stage files with `! git add <files>` first.")

    if generate:
        suggested = _generate_commit_message(workspace, llm, staged=True)
        if not suggested:
            return "Could not draft a message. Use `/commit <message>`."
        M.console.print()
        M.console.print(ui.tool_line("Commit message"))
        M.console.print(ui.detail_block(suggested))
        choice = ui.menu.choose(M.console, "Use this message?",
                                [("yes", "Yes"), ("edit", "No, I'll type my own")], default="yes")
        if choice == "yes":
            message = suggested
        elif choice == "edit":
            message = M.console.input("[m.dim]Enter custom message: [/m.dim]").strip()
            if not message:
                return "Commit cancelled: empty message."
        else:
            return "Commit cancelled."

    if not message:
        return "Usage: `/commit <message>` or `/commit --generate` to auto-suggest."

    try:
        result = subprocess.run(["git", "commit", "-m", message], cwd=workspace, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        return "✗ git commit timed out after 120 s (a commit hook may be stuck)."
    output = (result.stdout or "").strip() or (result.stderr or "").strip()
    return f"✓ Committed: {message}\n{output}" if result.returncode == 0 else f"✗ {output}"


def _truncate_diff(text: str, max_lines: int = 160) -> str:
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    kept = "\n".join(lines[:max_lines])
    return f"{kept}\n... ({len(lines) - max_lines} more lines omitted)"


def _render_change_entry_diff(entry: dict, workspace: str) -> str:
    kind = entry.get("kind")
    if kind == "move_file":
        src = pathlib.Path(entry["src"])
        dest = pathlib.Path(entry["dest"])
        try:
            src_display = M._ps_path(src.relative_to(workspace))
            dest_display = M._ps_path(dest.relative_to(workspace))
        except ValueError:
            src_display = str(src)
            dest_display = str(dest)
        return f"- moved `{src_display}` -> `{dest_display}`"

    path = pathlib.Path(entry["path"])
    try:
        display = M._ps_path(path.relative_to(workspace))
    except ValueError:
        display = str(path)

    before = (entry.get("before") or "").splitlines()
    after = (entry.get("after") or "").splitlines()
    if kind == "delete_file":
        after = []
    diff = "\n".join(
        difflib.unified_diff(
            before,
            after,
            fromfile=f"before\\{path.name}",
            tofile=f"after\\{path.name}",
            lineterm="",
        )
    )
    if not diff:
        return f"- changed `{display}`"
    return f"### `{display}`\n```diff\n{diff}\n```"


def _build_change_set_diff_reply(workspace: str) -> str | None:
    change_set = memory.load_last_change_set(workspace)
    if not change_set:
        return None

    entries = change_set.get("entries") or []
    if not entries:
        return None

    lines = ["## Last CodeMitra change set", ""]
    for entry in entries:
        lines.append(_render_change_entry_diff(entry, workspace))
        lines.append("")
    return "\n".join(lines).strip()


def _build_diff_reply(workspace: str) -> str:
    if _is_git_repo(workspace):
        diff_output = filesystem.git_diff.invoke({"cwd": workspace, "staged": False})
        if isinstance(diff_output, str) and diff_output.startswith("✓ git diff"):
            body = diff_output.split("\n", 1)[1] if "\n" in diff_output else "(no diff)"
            if body.strip() != "(no diff)":
                return f"## Working tree diff\n\n```diff\n{_truncate_diff(body)}\n```"

    change_set_reply = _build_change_set_diff_reply(workspace)
    if change_set_reply:
        return change_set_reply

    return "No diff is available yet."


def _build_change_set_review_input(workspace: str) -> str | None:
    change_set = memory.load_last_change_set(workspace)
    if not change_set:
        return None

    entries = change_set.get("entries") or []
    if not entries:
        return None

    lines = ["Last CodeMitra change set", ""]
    for entry in entries:
        kind = entry.get("kind")
        if kind == "move_file":
            src = pathlib.Path(entry["src"])
            dest = pathlib.Path(entry["dest"])
            try:
                src_display = M._ps_path(src.relative_to(workspace))
                dest_display = M._ps_path(dest.relative_to(workspace))
            except ValueError:
                src_display = str(src)
                dest_display = str(dest)
            lines.append(f"- moved {src_display} -> {dest_display}")
            continue

        path = pathlib.Path(entry["path"])
        try:
            display = M._ps_path(path.relative_to(workspace))
        except ValueError:
            display = str(path)
        lines.append(f"File: {display}")
        lines.append(_render_change_entry_diff(entry, workspace))
        lines.append("")

    return "\n".join(lines).strip()


_REVIEW_INCOMPLETE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bTODO\b", "Added TODO markers that may indicate unfinished work."),
    (r"\bFIXME\b", "Added FIXME markers that may indicate known unresolved issues."),
    (r"\bXXX\b", "Added XXX markers that often signal incomplete code."),
    (r"\bpass\b", "Added `pass` statements that may leave logic unimplemented."),
    (r"NotImplementedError", "Added `NotImplementedError`, which may leave runtime paths incomplete."),
)


_REVIEW_RISK_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bshell\s*=\s*True\b", "Introduced shell=True in subprocess usage, which increases command-injection risk."),
    (r"\beval\s*\(", "Introduced `eval(...)`, which is risky with untrusted input."),
    (r"\bexec\s*\(", "Introduced `exec(...)`, which is risky with untrusted input."),
    (r"\bverify\s*=\s*False\b", "Disabled TLS verification, which weakens transport security."),
    (r"\b(shutil\.rmtree|os\.remove|os\.unlink)\b", "Added destructive file-system operations."),
)


def _collect_review_risk_signals(review_input: str) -> list[str]:
    """Extract deterministic risk/incomplete signals from review material."""
    lines = review_input.splitlines()
    added_lines = [
        line[1:].strip()
        for line in lines
        if line.startswith("+") and not line.startswith("+++")
    ]
    corpus = "\n".join(added_lines if added_lines else lines)
    signals: list[str] = []
    for pattern, message in (*_REVIEW_INCOMPLETE_PATTERNS, *_REVIEW_RISK_PATTERNS):
        if re.search(pattern, corpus, flags=re.IGNORECASE | re.MULTILINE):
            signals.append(message)
    # Preserve insertion order while deduplicating.
    return list(dict.fromkeys(signals))


def _append_review_risk_summary(summary: str, signals: list[str]) -> str:
    if not signals:
        return summary
    section = "### Auto-detected risk signals\n" + "\n".join(f"- {signal}" for signal in signals)
    if "no material issues found" in summary.lower():
        return (
            f"{summary}\n\n{section}\n\n"
            "Please confirm these are intentional; otherwise tighten the patch before merging."
        )
    return f"{summary}\n\n{section}"


def _parse_review_target(raw: str) -> str:
    remainder = raw.strip()[7:].strip().lower()
    if remainder == "staged":
        return "staged"
    return "working"


def _build_git_review_input(workspace: str, *, staged: bool) -> tuple[str, str] | None:
    status_output = filesystem.git_status.invoke({"cwd": workspace})
    diff_output = filesystem.git_diff.invoke({"cwd": workspace, "staged": staged})
    if not (isinstance(diff_output, str) and diff_output.startswith("✓ git diff")):
        return None

    body = diff_output.split("\n", 1)[1] if "\n" in diff_output else ""
    if not body.strip() or body.strip() == "(no diff)":
        return None

    status_body = ""
    if isinstance(status_output, str) and status_output.startswith("✓ git status"):
        status_body = status_output.split("\n", 1)[1] if "\n" in status_output else ""

    label = "staged git diff" if staged else "current git diff"
    review_input = (
        f"Git status:\n{status_body or '(nothing to report)'}\n\n"
        f"Diff:\n{_truncate_diff(body, max_lines=220)}"
    )
    return (label, review_input)


def _get_review_material(workspace: str, target: str = "working") -> tuple[str, str] | None:
    if _is_git_repo(workspace):
        git_material = _build_git_review_input(workspace, staged=(target == "staged"))
        if git_material is not None:
            return git_material

    change_set_input = _build_change_set_review_input(workspace)
    if change_set_input:
        return ("last CodeMitra change set", change_set_input)

    return None


def _cmd_review(workspace: str, llm, target: str = "working") -> str:
    material = _get_review_material(workspace, target=target)
    if material is None:
        return "Nothing to review yet. Make a change first or use `/diff` to inspect the current state."

    source, review_input = material
    workflow = workflows.WorkflowRun(
        workspace,
        "ReviewWorkflow",
        f"Review {source}",
    )
    step_label = f"Review {source}"
    workflow.start_step(step_label)
    risk_signals = _collect_review_risk_signals(review_input)
    review_request = "Review the current changes and surface any material issues."
    if risk_signals:
        review_request = (
            f"{review_request}\n\n"
            "Pay extra attention to these potential risk signals:\n"
            + "\n".join(f"- {signal}" for signal in risk_signals)
        )
    response = reviewer_agent.run(
        llm,
        review_request,
        review_input,
        source=source,
    )
    if not response.ok:  # audit B3 #2: no answer is an error, never a completed review
        workflow.block("empty_review", response.summary[:300])
        M.console.print(reviewer_agent.render(response))
        return response.summary
    response.summary = _append_review_risk_summary(response.summary, risk_signals)
    workflow.finish_step(step_label, detail=response.summary[:300])
    workflow.complete(response.summary[:300])
    M.console.print(reviewer_agent.render(response))
    return response.summary
