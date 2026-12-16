"""D-109 C6 (Mingbird LRAB): the specbench milestone score is the mean of tasks passed, criteria passed (partial
credit) and the process share, not the task share alone."""
from bench import specbench as S

CRIT = [{"id": "AC-1", "status": "passed"}, {"id": "AC-2", "status": "failed"}, {"id": "AC-3", "status": "passed"},
        {"id": "AC-4", "status": "you"}]


def test_criteria_give_partial_credit_and_yours_do_not_count():
    assert S.criteria_share({"criteria": CRIT}) == round(2 / 3, 3)
    assert S.criteria_share({"criteria_line": "AC-1 ✓ · AC-2 ✗ · AC-3 ✗ · AC-4 yours: yes"}) == round(1 / 3, 3)
    assert S.criteria_share({}) is None and S.criteria_share({"criteria_line": ""}) is None


def test_milestones_are_the_mean_of_tasks_criteria_and_process():
    result = {"passed_tasks": 1, "total_tasks": 2, "criteria": CRIT}
    assert S.milestones(result, False, 1.0) == round((0.5 + 2 / 3 + 1.0) / 3, 3)
    assert S.milestones({"passed_tasks": 1, "total_tasks": 2}, False, 2 / 3) == round((0.5 + 2 / 3) / 2, 3)
    assert S.milestones({}, False, 1 / 3) == round((0 + 1 / 3) / 2, 3)   # failed, but it started: not zero
    assert S.milestones({"passed_tasks": 2, "total_tasks": 3}, False) == round(2 / 3, 3)  # the old call still works
