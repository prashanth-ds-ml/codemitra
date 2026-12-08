"""D-104 D2: the CLI commands, by group, split out of app/main.py.

app.main is imported first: a command module uses main's shared names (`cli`, `console`, helpers) as `M.name`,
and main imports every command module at its end, so importing one of them directly still loads them in order."""
from app import main as _main  # noqa: F401
