# A reference solution, run in a fresh copy by `python -m bench.specbench selftest`: the hidden check must pass on it.
from pathlib import Path

u = Path("src/trip_splitter/utils.py")
u.write_text(u.read_text(encoding="utf-8") + '''

def settlements_to_csv(txns):
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\\n")
    w.writerow(["from", "to", "amount"])
    for d, c, amt in txns:
        w.writerow([d, c, f"{float(amt):.2f}"])
    return buf.getvalue()


def person_summary(expenses, participants):
    participants = list(participants)
    _, balances, spent, owes, _ = compute_balances(expenses, participants)
    return [{"name": p, "spent": round(spent.get(p, 0.0), 2), "owes": round(owes.get(p, 0.0), 2),
             "balance": balances[p]} for p in participants]
''', encoding="utf-8")

c = Path("src/trip_splitter/cli.py")
c.write_text(c.read_text(encoding="utf-8") + '''

@app.command()
def summary(expenses_file: Path, out: Path = typer.Option(..., "--out")) -> None:
    """Print a per-person summary and write the settlements CSV."""
    import json

    from trip_splitter.utils import compute_balances, optimize_settlements, person_summary, settlements_to_csv
    data = json.loads(Path(expenses_file).read_text(encoding="utf-8"))
    people, expenses = data["participants"], data["expenses"]
    for r in person_summary(expenses, people):
        typer.echo(f"{r['name']}: spent {r['spent']:.2f}, owes {r['owes']:.2f}, balance {r['balance']:+.2f}")
    _, balances, _, _, _ = compute_balances(expenses, people)
    Path(out).write_text(settlements_to_csv(optimize_settlements(balances)), encoding="utf-8")
''', encoding="utf-8")
