from filling.api.schemas import AssignmentInput
from filling.domain.calendar import week_from_input
from filling.domain.model import Week


def single_day(
    *,
    quantity: int,
    units_per_hour: int,
    second: str | None = None,
    second_quantity: int = 0,
) -> Week:
    products = ["A"] if second is None else ["A", second]
    demand = [{"product": "A", "quantityUnits": quantity}]
    if second is not None:
        demand.append({"product": second, "quantityUnits": second_quantity})
    matrix = {
        from_product: {to_product: 0 if from_product == to_product else 30 for to_product in products}
        for from_product in products
    }
    eligible_products = [{"product": product, "capacityUnitsPerHour": units_per_hour} for product in products]
    data = {
        "planningHorizon": {
            "start": "2026-08-17T08:00:00+07:00",
            "end": "2026-08-17T13:00:00+07:00",
            "timeZone": "Asia/Bangkok",
            "precisionMinutes": 1,
        },
        "demand": demand,
        "lines": [{"line": "L1", "eligibleProducts": eligible_products}],
        "calendar": {
            "workingDays": ["MONDAY"],
            "shifts": [
                {
                    "code": "DAY",
                    "startTime": "08:00",
                    "endTime": "13:00",
                    "breaks": [{"startTime": "10:00", "endTime": "11:00"}],
                }
            ],
            "appliesToLines": ["L1"],
        },
        "changeoverMatrixMinutes": matrix,
    }
    return week_from_input(AssignmentInput.model_validate(data))
