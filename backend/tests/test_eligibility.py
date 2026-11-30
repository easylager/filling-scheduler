from filling.api.schemas import AssignmentInput
from filling.domain.calendar import week_from_input
from filling.domain.model import Production
from filling.solver.pipeline import plan_week


def _two_lines() -> dict[str, object]:
    products = ["A", "B"]
    return {
        "planningHorizon": {
            "start": "2026-08-17T08:00:00+07:00",
            "end": "2026-08-17T12:00:00+07:00",
            "timeZone": "Asia/Bangkok",
            "precisionMinutes": 1,
        },
        "demand": [
            {"product": "A", "quantityUnits": 60},
            {"product": "B", "quantityUnits": 60},
        ],
        "lines": [
            {"line": "L1", "eligibleProducts": [{"product": "A", "capacityUnitsPerHour": 60}]},
            {"line": "L2", "eligibleProducts": [{"product": "B", "capacityUnitsPerHour": 60}]},
        ],
        "calendar": {
            "workingDays": ["MONDAY"],
            "shifts": [{"code": "DAY", "startTime": "08:00", "endTime": "12:00"}],
            "appliesToLines": ["L1", "L2"],
        },
        "changeoverMatrixMinutes": {
            product: {other: 0 if product == other else 30 for other in products} for product in products
        },
    }


def test_solver_never_places_a_product_on_a_line_that_cannot_make_it() -> None:
    week = week_from_input(AssignmentInput.model_validate(_two_lines()))
    solved = plan_week(week, time_limit_seconds=10)
    placed = [
        (line_id, slot.product)
        for line_id, slots in solved.slots.items()
        for slot in slots
        if isinstance(slot, Production)
    ]
    assert placed
    for line_id, product in placed:
        assert week.line(line_id).can_make(product), f"{line_id} made {product}"
    assert {product for _, product in placed} == {"A", "B"}
