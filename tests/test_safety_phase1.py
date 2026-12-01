"""Phase 1 of the 2026-12-01 review: safe to use (E-190..E-194). Each test fails without its fix."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.agents import shell
from app.core import cancel
from app.core import proc as P
from app.core import tools as T
from app.core.scrub import child_env


# ── E-190: auto mode asks before risky commands ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("command", ["git push origin main", "git reset --hard HEAD~3", "git clean -fdx",
                                     "git checkout -- .", "git fetch", "git branch -D old", "npx create-app x"])
def test_auto_mode_asks_before_network_and_history_commands(tmp_path, command):
    assert shell.auto_mode_risk(command, tmp_path, [])


@pytest.mark.parametrize("command", ["git status", "git diff HEAD", "git log --oneline -5", "git add a.py",
                                     "git commit -m 'x'", "pytest -q", "python -m pytest tests -q",
                                     "python old.py", "npm test"])
def test_auto_mode_runs_everyday_commands_unasked(tmp_path, command):
    (tmp_path / "old.py").write_text("print(1)")
    assert shell.auto_mode_risk(command, tmp_path, []) == ""


def test_auto_mode_asks_before_running_a_file_written_this_turn(tmp_path):
    (tmp_path / "fresh.py").write_text("print(1)")
    assert "fresh.py" in shell.auto_mode_risk("python fresh.py", tmp_path, [str(tmp_path / "fresh.py")])
    assert "fresh.py" in shell.auto_mode_risk("python fresh.py", tmp_path, ["fresh.py"])
    assert shell.auto_mode_risk("python other.py", tmp_path, ["fresh.py"]) == ""
    assert shell.auto_mode_risk("pytest -q", tmp_path, ["test_fresh.py"]) == ""  # tests after a change: the loop


def test_auto_mode_asks_before_npm_scripts_from_a_changed_package_json(tmp_path):
    assert "package.json" in shell.auto_mode_risk("npm run build", tmp_path, ["package.json"])
    assert shell.auto_mode_risk("npm run build", tmp_path, ["src/app.js"]) == ""


# ── E-191: code the model wrote never sees your tokens ──────────────────────────────────────────────────────────

def test_child_env_drops_tokens_and_keeps_the_basics():
    env = child_env({"PATH": "p", "SYSTEMROOT": "s", "KAGGLE_KEY": "k", "KAGGLE_USERNAME": "u", "GITHUB_TOKEN": "g",
                     "GH_TOKEN": "g", "OPENAI_API_KEY": "o", "MY_SERVICE_PASSWORD": "x", "LANG": "en"}, EXTRA="1")
    assert env == {"PATH": "p", "SYSTEMROOT": "s", "LANG": "en", "EXTRA": "1"}


def test_tests_run_without_your_tokens(tmp_path, monkeypatch):
    monkeypatch.setenv("KAGGLE_KEY", "kaggle-secret-123")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_" + "a" * 30)
    (tmp_path / "test_env.py").write_text(
        "import os\n\ndef test_no_tokens():\n"
        "    assert 'KAGGLE_KEY' not in os.environ and 'GITHUB_TOKEN' not in os.environ\n", encoding="utf-8")
    ws = T.Workspace(tmp_path, test_command=f'"{sys.executable}" -m pytest -q -p no:cacheprovider')
    run = T.run_tests(ws)
    assert run.passed, run.output


# ── E-192: a timeout ends the whole process tree ────────────────────────────────────────────────────────────────

def test_a_timeout_ends_the_grandchildren_too(tmp_path):
    marker = tmp_path / "grandchild-survived.txt"
    grandchild = f"import time, pathlib; time.sleep(4); pathlib.Path(r'{marker}').write_text('x')"
    parent = (f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {grandchild!r}]); "
              "time.sleep(60)")
    with pytest.raises(Exception) as err:
        P.run([sys.executable, "-c", parent], timeout=1.5, text=True)
    assert "timed out" in str(err.value).lower()
    time.sleep(5)
    assert not marker.exists(), "the grandchild kept running after the timeout"


# ── E-193: a model call that timed out stops instead of running on ──────────────────────────────────────────────

class _SlowStreamer(BaseChatModel):
    """Sends 100 tokens, one every 50 ms, through the same callback ChatOllama uses for every streamed piece."""
    sent: list = []

    @property
    def _llm_type(self) -> str:
        return "slow-streamer"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        for i in range(100):
            time.sleep(0.05)
            self.sent.append(i)
            if run_manager:
                run_manager.on_llm_new_token(str(i))
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="done"))])


def test_a_timed_out_model_call_stops_at_its_next_token():
    model = _SlowStreamer(sent=[])
    with pytest.raises(TimeoutError):
        cancel.call(model.invoke, [HumanMessage(content="hi")], timeout=0.3)
    time.sleep(1.0)
    after = len(model.sent)
    time.sleep(0.5)
    assert len(model.sent) == after and after < 20, f"the call kept generating: {after} tokens"


def test_a_call_that_answers_in_time_is_returned():
    reply = cancel.call(lambda m: AIMessage(content="ok"), [HumanMessage(content="hi")], timeout=5)
    assert reply.content == "ok"


# ── E-194: nothing secret leaves the machine for a remote model ─────────────────────────────────────────────────

def test_a_remote_model_gets_every_message_redacted_local_ones_do_not():
    from app.llm import get_llm
    msgs = [SystemMessage(content="## Remembered\n- KAGGLE_KEY=abcd1234efgh5678"),
            HumanMessage(content="commit this diff: +token ghp_" + "b" * 30)]
    sent = get_llm("m", base_url="https://abc.trycloudflare.com/some-token")._convert_messages_to_ollama_messages(msgs)
    text = " ".join(m["content"] for m in sent)
    assert "abcd1234efgh5678" not in text and "ghp_" not in text and "[REDACTED_SECRET]" in text
    local = get_llm("m")._convert_messages_to_ollama_messages(msgs)
    assert "abcd1234efgh5678" in " ".join(m["content"] for m in local)
