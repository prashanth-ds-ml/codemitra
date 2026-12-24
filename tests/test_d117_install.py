"""D-117: a new CodeMitra brings its packages by itself (E-345); the Kaggle package loads without a word (E-347)."""
import subprocess
import sys
from types import SimpleNamespace

import pytest

from app import install


def _src(tmp_path, *deps):
    (tmp_path / "pyproject.toml").write_text(f"[project]\nname = 'x'\ndependencies = {list(deps)!r}\n", encoding="utf-8")
    return tmp_path


def test_missing_names_what_is_absent_or_the_wrong_version(tmp_path):
    src = _src(tmp_path, "typer", "rich>=999", "not-there-yet", "nope; python_version < '3'")
    assert install.missing(src) == ["rich", "not-there-yet"]
    assert install.missing(tmp_path / "nowhere") == []


def test_packages_go_into_this_install_without_replacing_it(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(install, "_uv", lambda: "uv")
    monkeypatch.setattr(subprocess, "run", lambda args, **k: ran.append((args, k)) or SimpleNamespace(returncode=0, stderr=""))
    assert install.packages(tmp_path) == (True, "")
    args, k = ran[0]
    assert args[:5] == ["uv", "pip", "install", "--python", sys.executable] and k["timeout"]


def test_the_start_installs_only_when_something_is_missing(monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(install, "packages", lambda: ran.append(1) or (True, ""))
    monkeypatch.setattr(install, "missing", lambda: ["langgraph"])
    monkeypatch.setattr(sys, "argv", ["pytest"])
    install.ensure()
    assert ran == []
    monkeypatch.setattr(sys, "argv", ["C:/x/codemitra.exe"])
    install.ensure()
    assert ran == [1] and "langgraph" in capsys.readouterr().err
    monkeypatch.setattr(install, "packages", lambda: (False, "no network. Close every CodeMitra window"))
    with pytest.raises(SystemExit, match="no network"):
        install.ensure()


def test_the_kaggle_package_is_loaded_without_its_own_sign_in():
    code = ("import sys\nfrom app import kaggle\nkaggle._load_quietly()\n"
            "from kaggle.api.kaggle_api_extended import KaggleApi\nimport kaggle as k\n"
            "assert k.__version__ and not isinstance(getattr(k, 'api', None), KaggleApi)\n")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                       cwd=install.SOURCE)
    assert (p.returncode, p.stdout) == (0, ""), p.stderr


def test_the_version_is_the_code_s_not_the_installed_metadata_s(monkeypatch):
    from app import main, update
    monkeypatch.setattr(update, "current", lambda: "9.9.9")
    assert main._version() == "9.9.9"
