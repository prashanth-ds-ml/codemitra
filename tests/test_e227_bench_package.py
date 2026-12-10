"""E-227: CI red on main from 2026-12-08: `from bench import specbench` failed whenever another test had put bench/ on
sys.path and imported bench/bench.py as the module `bench` (bench/run.py, app/core/score.py `_bench()`), shadowing the
bench/ folder. E-197 worked around it in one test; the file is now bench/benchlib.py, so no module is called `bench`."""
import importlib
import sys
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1] / "bench"


def test_no_module_in_bench_is_named_like_its_folder():
    assert not (BENCH_DIR / "bench.py").exists()


def test_the_bench_package_imports_after_score_loaded_the_task_library():
    from app.core import score
    score._bench()  # puts bench/ on sys.path and imports the task library, as `codemitra score` does
    assert str(BENCH_DIR) in sys.path
    sys.modules.pop("bench", None)
    mod = importlib.import_module("bench.specbench")
    assert hasattr(mod, "SPECS")
