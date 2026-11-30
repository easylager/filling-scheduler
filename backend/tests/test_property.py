from hypothesis import given, settings
from hypothesis import strategies as st

from filling.api.schemas import AssignmentInput
from filling.domain.calendar import week_from_input
from filling.domain.errors import InfeasibleError, NoSolutionError
from filling.solver.pipeline import plan_week


@given(
    demand_a=st.integers(min_value=0, max_value=400),
    demand_b=st.integers(min_value=0, max_value=400),
    units_per_hour=st.sampled_from([60, 120, 600]),
    changeover_minutes=st.sampled_from([0, 15, 30]),
)
@settings(max_examples=12, deadline=None)
def test_small_inputs_either_validate_or_explain(
    demand_a: int, demand_b: int, units_per_hour: int, changeover_minutes: int
) -> None:
    data = {
        "planningHorizon": {
            "start": "2026-08-17T08:00:00+07:00",
            "end": "2026-08-17T18:00:00+07:00",
            "timeZone": "Asia/Bangkok",
            "precisionMinutes": 1,
        },
        "demand": [
            {"product": "A", "quantityUnits": demand_a},
            {"product": "B", "quantityUnits": demand_b},
        ],
        "lines": [
            {
                "line": "L1",
                "eligibleProducts": [
                    {"product": "A", "capacityUnitsPerHour": units_per_hour},
                    {"product": "B", "capacityUnitsPerHour": units_per_hour},
                ],
            }
        ],
        "calendar": {
            "workingDays": ["MONDAY"],
            "shifts": [
                {
                    "code": "DAY",
                    "startTime": "08:00",
                    "endTime": "18:00",
                    "breaks": [{"startTime": "12:00", "endTime": "13:00"}],
                }
            ],
        },
        "changeoverMatrixMinutes": {
            "A": {"A": 0, "B": changeover_minutes},
            "B": {"A": changeover_minutes, "B": 0},
        },
    }
    try:
        solved = plan_week(week_from_input(AssignmentInput.model_validate(data)), time_limit_seconds=3)
    except (InfeasibleError, NoSolutionError) as exc:
        assert str(exc)
        return
    assert solved.report["validation"]["ok"] is True
