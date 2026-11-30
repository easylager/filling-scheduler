"""Capacity-aware dispatch fallback used only when CP-SAT returns no plan.

Products with fewer eligible lines go first. Each additional product on a line
reserves the worst-case changeover duration so the greedy assignment stays
feasible when packed onto the calendar.
"""

from __future__ import annotations

from filling.domain.errors import InfeasibleError
from filling.domain.model import Campaign, CampaignsByLine, Line, Week
from filling.domain.precheck import refuse_if_demand_cannot_fit
from filling.solver.sequence import cheapest_product_order


class LinePlan:
    """Minutes still free on one line, with the worst-case changeover reserved before each extra campaign."""

    def __init__(self, line: Line) -> None:
        self._line = line
        self._minutes_left = line.working_minutes
        self._campaigns: list[Campaign] = []

    def remaining_minutes(self) -> int:
        return self._minutes_left

    def can_fit(self, product: str, quantity: int, incoming_changeover_minutes: int) -> bool:
        """True when production plus the reserved incoming changeover still fits in the minutes left on this line."""
        minutes_for_campaign = self._line.minutes_to_make(product, quantity) + incoming_changeover_minutes
        return minutes_for_campaign <= self._minutes_left

    def units_that_fit(self, product: str, incoming_changeover_minutes: int) -> int:
        """Units that fit after the incoming changeover is reserved.

        Zero when that changeover alone uses the rest of the line.
        """
        free_minutes = self._minutes_left - incoming_changeover_minutes
        if free_minutes <= 0:
            return 0
        return self._line.units_made_in(product, free_minutes)

    def append(self, product: str, quantity: int, incoming_changeover_minutes: int) -> None:
        """Book the campaign and the reserved changeover.

        The packer is what later turns that reservation into a slot.
        """
        minutes_for_campaign = self._line.minutes_to_make(product, quantity) + incoming_changeover_minutes
        self._campaigns.append(Campaign(product, quantity))
        self._minutes_left -= minutes_for_campaign

    def campaigns(self) -> tuple[Campaign, ...]:
        return tuple(self._campaigns)


def campaigns_when_search_fails(week: Week) -> CampaignsByLine:
    """Greedy assignment used when CP-SAT returns nothing the calendar can hold.

    Products with fewer eligible lines go first. One that fits entirely goes on the line
    that stays least loaded. Otherwise it is split onto the lines that can still make
    the most units, after the worst-case changeover is reserved.
    """
    refuse_if_demand_cannot_fit(week)
    longest_changeover_minutes = max(
        (
            week.changeover_minutes(from_product, to_product)
            for from_product in week.products
            for to_product in week.products
        ),
        default=0,
    )
    plans = {line.id: LinePlan(line) for line in week.lines}

    def incoming_changeover(plan: LinePlan) -> int:
        """Worst-case minutes reserved before this product. The first campaign on a line pays nothing."""
        return longest_changeover_minutes if plan.campaigns() else 0

    def priority(product: str) -> tuple[int, int]:
        """Fewer eligible lines first. A tie goes to the product that takes longest on its fastest line."""
        eligible_lines = week.lines_that_can_make(product)
        fastest_line_minutes = min(line.minutes_to_make(product, week.demand_of(product)) for line in eligible_lines)
        return (len(eligible_lines), -fastest_line_minutes)

    for product in sorted(week.products_to_make(), key=priority):
        quantity = week.demand_of(product)
        eligible_lines = week.lines_that_can_make(product)
        lines_that_fit = [
            (
                line.working_minutes
                - plans[line.id].remaining_minutes()
                + line.minutes_to_make(product, quantity)
                + incoming_changeover(plans[line.id]),
                line.id,
            )
            for line in eligible_lines
            if plans[line.id].can_fit(product, quantity, incoming_changeover(plans[line.id]))
        ]
        if lines_that_fit:
            _, line_id = min(lines_that_fit)
            plans[line_id].append(product, quantity, incoming_changeover(plans[line_id]))
            continue

        # One line cannot hold the product. Fill the lines that can still make the most units.
        for line in sorted(
            eligible_lines,
            key=lambda candidate_line: (
                -plans[candidate_line.id].units_that_fit(product, incoming_changeover(plans[candidate_line.id]))
            ),
        ):
            if quantity <= 0:
                break
            units_to_make = min(quantity, plans[line.id].units_that_fit(product, incoming_changeover(plans[line.id])))
            if units_to_make > 0:
                plans[line.id].append(product, units_to_make, incoming_changeover(plans[line.id]))
                quantity -= units_to_make
        if quantity > 0:
            raise InfeasibleError(f"heuristic: cannot fit {quantity} units of {product} (capacity exhausted)")

    campaigns_by_line: CampaignsByLine = {}
    for line_id, line_plan in plans.items():
        quantity_by_product = {campaign.product: campaign.quantity for campaign in line_plan.campaigns()}
        order = cheapest_product_order(week, list(quantity_by_product))
        campaigns_by_line[line_id] = tuple(Campaign(product, quantity_by_product[product]) for product in order)
    return campaigns_by_line
