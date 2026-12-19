import pytest

from campaigns.core.runtime.budget import ExecutionBudget


def test_budget_parses_protocol_bounds_and_time_formats() -> None:
    budget = ExecutionBudget.from_controls(
        {"resource_budget": {"max_duration_seconds": 600, "max_cost_usd": 2}},
        budget_usd=3,
    )
    assert budget.max_duration_seconds == 600
    assert budget.max_cost_usd == 2
    assert budget.bounded_duration("8:00") == 480
    assert budget.bounded_duration("8m") == 480
    long_budget = ExecutionBudget(max_duration_seconds=7200)
    assert long_budget.bounded_duration("1.5h") == 5400


def test_budget_rejects_request_above_protocol_bound() -> None:
    budget = ExecutionBudget(max_duration_seconds=600)
    with pytest.raises(ValueError, match="exceeds eval max_duration_seconds"):
        budget.bounded_duration(601)
