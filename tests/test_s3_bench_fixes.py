"""E-171: the marks check refused a correct SUM/COUNT average. E-172: a resumed spec benchmark failed at setup
(WinError 183) when the stopped run's work folder could not be deleted."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from app.core import skill_tasks as S

# by file path: other tests put bench/ on sys.path, where `bench` was bench/bench.py until E-227
B = sys.modules.get("specbench")
if B is None:
    _spec = importlib.util.spec_from_file_location(
        "specbench", Path(__file__).resolve().parents[1] / "bench" / "specbench.py")
    B = importlib.util.module_from_spec(_spec)
    sys.modules["specbench"] = B
    _spec.loader.exec_module(B)

openpyxl = pytest.importorskip("openpyxl")


def _marks(tmp_path, formulas):
    wb = openpyxl.Workbook()
    st = wb.active
    st.title = "Students"
    for row in (["Name", "Maths", "Science"], ["Asha", 91, 84], ["Ravi", 78, 88], ["Meena", 85, 79]):
        st.append(row)
    sm = wb.create_sheet("Summary")
    for i, f in enumerate(formulas, start=1):
        sm.cell(i, 2, f)
    wb.save(tmp_path / "marks.xlsx")
    task = next(t for t in S.for_skill("xlsx") if t.id.endswith("marks"))
    (tmp_path / "check.py").write_text(task.test, encoding="utf-8")
    return subprocess.run([sys.executable, "check.py"], cwd=tmp_path, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("formulas", [
    ["=AVERAGE(Students!B2:B4)", "=AVERAGE(Students!C2:C4)"],
    ["=SUM(Students!B2:B4)/COUNT(Students!B2:B4)", "=SUM(Students!C2:C4)/COUNT(Students!C2:C4)"],
    ["=AVERAGE(Students!$B$2:$B$4)", "=SUM(Students!C2:C4)/COUNTA(Students!C2:C4)"],
])
def test_any_correct_average_formula_passes_the_marks_check(tmp_path, formulas):
    p = _marks(tmp_path, formulas)
    assert p.returncode == 0, p.stderr[-500:]


def test_a_wrong_formula_still_fails_the_marks_check(tmp_path):
    p = _marks(tmp_path, ["=SUM(Students!B2:B4)", "=MAX(Students!C2:C4)"])
    assert p.returncode != 0


def test_a_work_folder_that_cannot_be_deleted_gets_a_new_name(tmp_path, monkeypatch):
    old = tmp_path / "brick-levels-r1"
    (old / "src").mkdir(parents=True)
    monkeypatch.setattr(B.shutil, "rmtree", lambda *a, **k: None)  # as a locked file on Windows leaves it
    new = B._fresh_dir(old)
    assert new != old and not new.exists() and new.parent == old.parent


def test_a_deletable_work_folder_is_reused(tmp_path):
    old = tmp_path / "x-r1"
    (old / "a").mkdir(parents=True)
    assert B._fresh_dir(old) == old and not old.exists()


def test_the_hidden_checks_are_hashed_after_the_e171_change():
    assert B.hash_problems() == []
