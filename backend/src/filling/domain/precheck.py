"""Capacity checks that run before the search and name the product that cannot fit."""

from __future__ import annotations

from filling.domain.errors import InfeasibleError
from filling.domain.model import Week

_OVER_CAPACITY_MESSAGE = "Demand does not fit the lines that can make it."


def refuse_if_demand_cannot_fit(week: Week) -> None:
    """Refuse before search when a product cannot be made even if it owns every eligible line.

    Zero demand is skipped. A product with no eligible line, and demand above that exclusive
    ceiling, are reported together. Negative demand cannot arrive here: the file schema rejects it.
    """
    details: list[dict[str, object]] = []
    for product in week.products:
        quantity = week.demand_of(product)
        if quantity == 0:
            continue
        eligible_lines = week.lines_that_can_make(product)
        if not eligible_lines:
            details.append(
                {"loc": ["demand", product], "msg": "no line can make this product"},
            )
            continue

        max_producible = sum(line.units_made_in(product, line.working_minutes) for line in eligible_lines)
        if quantity > max_producible:
            details.append(
                {
                    "loc": ["demand", product],
                    "msg": (
                        f"needs {quantity} units, but its lines can make at most {max_producible} "
                        "in this horizon, even running only this product"
                    ),
                },
            )
    if details:
        raise InfeasibleError(_OVER_CAPACITY_MESSAGE, code="over_capacity", details=details)
