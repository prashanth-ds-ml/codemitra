import os
import sys
from pathlib import Path
import pytest

# Ensure src is on sys.path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from trip_splitter.utils import compute_aggregates, compute_balances, optimize_settlements
from trip_splitter.config import get_config


def test_compute_aggregates():
    participants = ["Alice", "Bob", "Charlie"]
    expenses = [
        {
            "amount": 300.0,
            "paid_by": "Alice",
            "category": "Food",
            "included": ["Alice", "Bob", "Charlie"],
        },
        {
            "amount": 100.0,
            "paid_by": "Bob",
            "category": "Fuel",
            "included": ["Bob", "Charlie"],
        },
    ]

    total, person_spent, person_owes, category_spent = compute_aggregates(expenses, participants)

    assert total == 400.0
    assert person_spent["Alice"] == 300.0
    assert person_spent["Bob"] == 100.0
    assert person_spent.get("Charlie", 0.0) == 0.0

    # Alice owes 100 from exp 1
    assert person_owes["Alice"] == 100.0
    # Bob owes 100 from exp 1 + 50 from exp 2 = 150
    assert person_owes["Bob"] == 150.0
    # Charlie owes 100 from exp 1 + 50 from exp 2 = 150
    assert person_owes["Charlie"] == 150.0

    assert category_spent["Food"] == 300.0
    assert category_spent["Fuel"] == 100.0


def test_compute_balances():
    participants = ["Alice", "Bob", "Charlie"]
    expenses = [
        {
            "amount": 300.0,
            "paid_by": "Alice",
            "category": "Food",
            "included": ["Alice", "Bob", "Charlie"],
        },
    ]
    total, balances, person_spent, person_owes, category_spent = compute_balances(expenses, participants)

    assert total == 300.0
    assert balances["Alice"] == 200.0
    assert balances["Bob"] == -100.0
    assert balances["Charlie"] == -100.0


def test_optimize_settlements():
    balances = {
        "Alice": 200.0,
        "Bob": -100.0,
        "Charlie": -100.0,
    }
    txns = optimize_settlements(balances)
    # Both Bob and Charlie should owe Alice 100
    assert len(txns) == 2
    recipients = {t[1] for t in txns}
    debtors = {t[0] for t in txns}
    assert recipients == {"Alice"}
    assert debtors == {"Bob", "Charlie"}
    for t in txns:
        assert t[2] == 100.0


def test_optimize_settlements_settled():
    balances = {"Alice": 0.0, "Bob": 0.0}
    txns = optimize_settlements(balances)
    assert txns == []


def test_config_nested_secrets():
    secrets = {
        "mongo": {
            "uri": "mongodb+srv://user:pass@test.mongodb.net/",
            "db_name": "TestTrips",
        }
    }
    cfg = get_config(secrets)
    assert cfg["mongo"]["uri"] == "mongodb+srv://user:pass@test.mongodb.net/"
    assert cfg["mongo"]["db_name"] == "TestTrips"


def test_config_flat_secrets():
    secrets = {
        "mongo_uri": "mongodb://localhost:27017",
        "mongo_db_name": "LocalTrips",
    }
    cfg = get_config(secrets)
    assert cfg["mongo"]["uri"] == "mongodb://localhost:27017"
    assert cfg["mongo"]["db_name"] == "LocalTrips"


def test_config_env_vars(monkeypatch):
    monkeypatch.setenv("MONGO_URI", "mongodb://env-host:27017")
    monkeypatch.setenv("MONGO_DB_NAME", "EnvTrips")
    cfg = get_config(None)
    assert cfg["mongo"]["uri"] == "mongodb://env-host:27017"
    assert cfg["mongo"]["db_name"] == "EnvTrips"


def test_config_missing_raises_runtime_error(monkeypatch):
    monkeypatch.delenv("MONGO_URI", raising=False)
    monkeypatch.delenv("MONGODB_URI", raising=False)
    with pytest.raises(RuntimeError) as exc_info:
        get_config(None)
    assert "MongoDB URI not found" in str(exc_info.value)
