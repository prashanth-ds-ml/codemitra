"""D-109 C4 (Qwen Code Q10): a test written in the same turn as a source change must fail on the code before the
change; one that passes there is named to the model (E-201: the model's own tests did not test the change)."""
from app.core import chat as C
from app.core import fail_first as FF
from app.core import loop as L
from app.core import tools as T
from tests.test_chat_core import fake_hooks

PAY = "def pay(amount, rate):\n    return amount + rate\n\n\ndef fee():\n    return 1\n"
OLD_TEST = "from pay import fee\n\n\ndef test_fee():\n    assert fee() == 1\n"


def _ws(tmp_path):
    (tmp_path / "pay.py").write_text(PAY, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "conftest.py").write_text(
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent.parent))\n", encoding="utf-8")
    (tmp_path / "tests" / "test_fee.py").write_text(OLD_TEST, encoding="utf-8")
    return T.Workspace(tmp_path, read_only=(), journal=[])


def _edit(ws):
    L.run_tool(ws, "read_file", {"path": "pay.py"})  # edit_file needs the file read first
    assert L.run_tool(ws, "edit_file", {"path": "pay.py", "old": "amount + rate", "new": "amount * rate"})[0][0] != "✗"


def _turn(ws, test_body):
    _edit(ws)
    L.run_tool(ws, "write_file", {"path": "tests/test_pay.py", "content": test_body})


WEAK = "from pay import fee\n\n\ndef test_fee_again():\n    assert fee() == 1\n"           # passes on old code too
STRONG = "from pay import pay\n\n\ndef test_pay_multiplies():\n    assert pay(3, 2) == 6\n"  # 3 + 2 = 5 on old code


def test_a_new_test_that_passes_on_the_old_code_is_named(tmp_path):
    ws = _ws(tmp_path)
    _turn(ws, WEAK)
    assert FF.passing_on_original(ws, ws.journal) == ["tests/test_pay.py"]
    assert (tmp_path / "pay.py").read_text(encoding="utf-8").count("amount * rate") == 1   # the project is untouched


def test_a_test_that_fails_on_the_old_code_tests_the_change(tmp_path):
    ws = _ws(tmp_path)
    _turn(ws, STRONG)
    assert FF.passing_on_original(ws, ws.journal) == []


def test_no_source_change_or_no_new_test_is_not_checked(tmp_path):
    ws = _ws(tmp_path)
    L.run_tool(ws, "write_file", {"path": "tests/test_more.py", "content": WEAK})   # tests for existing code: fine
    assert FF.passing_on_original(ws, ws.journal) == []
    (tmp_path / "b").mkdir()
    ws2 = _ws(tmp_path / "b")
    _edit(ws2)
    assert FF.passing_on_original(ws2, ws2.journal) == []


def test_a_new_source_file_is_removed_in_the_copy(tmp_path):
    ws = _ws(tmp_path)
    L.run_tool(ws, "write_file", {"path": "tax.py", "content": "def tax():\n    return 2\n"})
    L.run_tool(ws, "write_file", {"path": "tests/test_tax.py",
                                  "content": "from tax import tax\n\n\ndef test_tax():\n    assert tax() == 2\n"})
    assert FF.passing_on_original(ws, ws.journal) == []          # ImportError on the old code: it tests the change


def test_the_chat_tells_the_model_once_per_turn(tmp_path):
    ws = _ws(tmp_path)
    hooks, _ = fake_hooks()
    s = C.ChatSession(workspace=tmp_path, llm=None, hooks=hooks)
    s.ws.journal = []
    _turn(s.ws, WEAK)
    res = C.TurnResult(journal=s.ws.journal)
    note = s._test_after_change(res, 1)
    assert "`tests/test_pay.py` also pass on the code as it was before your change" in note
    assert "Never call it tested" in note
    again = s._test_after_change(res, 2)
    assert "before your change" not in again                       # once per turn


def test_only_the_focused_project_is_copied(tmp_path):
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "big.txt").write_text("x", encoding="utf-8")
    proj = tmp_path / "shop"
    proj.mkdir()
    _ws(proj)
    ws = T.Workspace(tmp_path, read_only=(), journal=[])
    L.run_tool(ws, "read_file", {"path": "shop/pay.py"})
    L.run_tool(ws, "edit_file", {"path": "shop/pay.py", "old": "amount + rate", "new": "amount * rate"})
    L.run_tool(ws, "write_file", {"path": "shop/tests/test_pay.py", "content": WEAK})
    seen = []
    real = FF._copy
    FF._copy = lambda src, dest: (seen.append(src.name), real(src, dest))
    try:
        assert FF.passing_on_original(ws, ws.journal, "shop") == ["shop/tests/test_pay.py"]
    finally:
        FF._copy = real
    assert seen == ["shop"]
