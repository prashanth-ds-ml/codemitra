from pathlib import Path

u = Path("src/trip_splitter/utils.py")
s = u.read_text(encoding="utf-8")
s = s.replace('''    for e in expenses:
        amount = float(e["amount"])
        total += amount''', '''    for e in expenses:
        errors = validate_expense(e, participants)
        if errors:
            raise ValueError(errors[0])
        amount = float(e["amount"])
        total += amount''', 1)
s += '''

def validate_expense(expense, participants):
    participants = list(participants)
    errors = []
    amount = expense.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
        errors.append(f"amount must be a number above 0, got {amount!r}")
    if expense.get("paid_by") not in participants:
        errors.append(f"paid_by {expense.get('paid_by')!r} is not on the trip")
    if "included" in expense:
        inc = expense["included"]
        if not inc:
            errors.append("included must not be empty")
        elif any(p not in participants for p in inc):
            errors.append(f"included has people who are not on the trip: {inc!r}")
    return errors
'''
u.write_text(s, encoding="utf-8")
