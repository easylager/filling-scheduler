"""Fast, explainable feasibility checks executed before launching the solver.

Running these O(products x lines) checks upfront gives a planner an immediate,
human-readable capacity deficit instead of waiting seconds for CP-SAT to return
an opaque INFEASIBLE status.
"""

from __future__ import annotations

from filling.domain.errors import InfeasibleError
from filling.domain.model import Week


def refuse_if_demand_cannot_fit(week: Week) -> None:
    """Refuse before search when a product cannot be made even if it owns every eligible line.

    Zero demand is skipped. A product with no eligible line, and demand above that exclusive
    ceiling, are reported together. Negative demand cannot arrive here: the file schema rejects it.
    """
    messages: list[str] = []
    for product in week.products:
        quantity = week.demand_of(product)
        if quantity == 0:
            continue
        eligible_lines = week.lines_that_can_make(product)
        if not eligible_lines:
            messages.append(f"product {product}: no eligible line")
            continue

        # Upper bound assuming every eligible line runs this product exclusively with zero changeovers.
        max_producible = sum(line.units_made_in(product, line.working_minutes) for line in eligible_lines)
        if quantity > max_producible:
            messages.append(
                f"product {product}: demand {quantity} > max producible {max_producible} "
                "even using all eligible lines exclusively"
            )
    if messages:
        raise InfeasibleError("; ".join(messages))
