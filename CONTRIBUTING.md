# Contributing

Thank you for helping. This is a small project with one maintainer, so please keep changes small.

**Please open an issue before a pull request.** Say what you want to change and why. This saves you work if the
change does not fit the plan ([ROADMAP](docs/ROADMAP.md)).

## Report a bug or give feedback

Use the issue forms: a [bug report](https://github.com/prashanth-ds-ml/codemitra/issues/new?template=bug.yml) or
[feedback](https://github.com/prashanth-ds-ml/codemitra/issues/new?template=feedback.yml). Say what you typed, what
you expected, and what happened. Paste the error if there is one. Security problems go through private reporting,
not issues: see [SECURITY.md](SECURITY.md).

## Set up for development

You need git, Python 3.12 and [uv](https://docs.astral.sh/uv/).

```
git clone https://github.com/prashanth-ds-ml/codemitra.git
cd codemitra
uv venv --python 3.12
uv pip install -e ".[dev]"
```

Activate the venv (`.venv\Scripts\activate` on Windows, `source .venv/bin/activate` elsewhere). You do not need
Ollama or a GPU to run the tests: they use fake models.

## Run the tests and the lint

```
python -m pytest -q
ruff check .
```

The full suite has about 2,000 tests and takes about 18 minutes. On a machine with little free memory, run it in
batches, for example `python -m pytest -q tests/test_config.py`. CI runs both on Linux and Windows for every push.

## Rules for a change

- Every bug fix comes with a test that fails without the fix.
- Keep the fixed prompt and tool descriptions small (CI checks the budget).
- Every model call and every subprocess has a timeout.
- Write docs in plain, simple English.
