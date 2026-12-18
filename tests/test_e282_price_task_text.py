"""E-282: the price-parser benchmark task must name every input its hidden check uses."""
from app.core import skill_tasks


def test_the_price_parser_task_names_every_case_its_hidden_check_uses():
    task = next(t for t in skill_tasks.VERIFY if t.id.endswith("/price-parser"))
    for case in ("' ₹ 12,345 '", "'Rs.0.75'", "'INR 2,50,000.25'"):
        assert case in task.test and case in task.prompt, case
