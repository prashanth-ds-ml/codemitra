"""E-228: while a Kaggle remote is active, `ollama_local_base_url` is the tunnel URL with the secret token as its path.
`/doctor`, `codemitra config` and `codemitra status` printed it in full."""
from app import doctor

URL = "https://abc.trycloudflare.com/s3cr3t-token"


def test_doctor_never_prints_the_token_when_reachable():
    out = doctor.ollama_report("m", 262144, base_url=URL, get=lambda url: {"models": []})
    assert "s3cr3t" not in out and "abc.trycloudflare.com" in out


def test_doctor_never_prints_the_token_when_unreachable():
    def get(url):
        raise OSError(f"cannot reach {url}")
    out = doctor.ollama_report("m", 262144, base_url=URL, get=get)
    assert "s3cr3t" not in out and "not reachable" in out


def test_config_command_hides_the_token(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from app import config, main
    real = config.load

    def load(*a, **kw):
        cfg = real(*a, **kw)
        cfg["ollama_local_base_url"] = URL
        return cfg
    monkeypatch.setattr(config, "load", load)
    monkeypatch.chdir(tmp_path)
    res = CliRunner().invoke(main.cli, ["config"])
    assert "s3cr3t" not in res.output
