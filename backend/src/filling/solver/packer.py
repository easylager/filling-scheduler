"""Place an already ordered line plan onto the plant calendar.

The solver chooses the SKU, the line, and the campaign order. This module only
answers "when": each campaign starts as soon as the line is free, a changeover
begins the minute the previous run ends, and production never spills into a
break. The packer does not idle a line just to reach a lunch break.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from filling.domain.errors import InfeasibleError
from filling.domain.model import Campaign, Changeover, Line, Production, Slot, TimeSpan, Week


def place_campaigns(week: Week, plan: Mapping[str, Sequence[Campaign]]) -> dict[str, list[Slot]]:
    return {line.id: _pack_line(week, line, plan.get(line.id, ())) for line in week.lines}


def _pack_line(week: Week, line: Line, campaigns: Sequence[Campaign]) -> list[Slot]:
    """Campaigns in the given order, each starting the minute the line is free.

    A zero quantity is skipped and does not force a changeover against the next product.
    """
    slots: list[Slot] = []
    ready_at = 0
    previous_product: str | None = None
    for campaign in campaigns:
        if campaign.quantity <= 0:
            continue
        if _needs_changeover(week, previous_product, campaign.product):
            ready_at = _append_changeover(week, line.id, previous_product, campaign.product, ready_at, slots)
        ready_at = _append_production(line, campaign.product, campaign.quantity, ready_at, slots)
        previous_product = campaign.product
    return slots


def _needs_changeover(week: Week, previous_product: str | None, product: str) -> bool:
    """A later campaign needs a changeover only when the matrix time from the previous product is above zero."""
    return (
        previous_product is not None
        and previous_product != product
        and week.changeover_minutes(previous_product, product) > 0
    )


def _append_changeover(
    week: Week,
    line_id: str,
    previous_product: str | None,
    product: str,
    ready_at: int,
    slots: list[Slot],
) -> int:
    """Append the changeover and return the minute production may start.

    No allowed window before the horizon end refuses the line.
    """
    assert previous_product is not None
    duration_minutes = week.changeover_minutes(previous_product, product)
    start = _earliest_changeover_start(week.changeover_windows, ready_at, duration_minutes)
    if start is None:
        raise InfeasibleError(f"{line_id}: no changeover window for {previous_product}->{product} before horizon end")
    slots.append(
        Changeover(
            start=start,
            end=start + duration_minutes,
            from_product=previous_product,
            to_product=product,
            duration_minutes=duration_minutes,
        )
    )
    return start + duration_minutes


def _earliest_changeover_start(windows: tuple[TimeSpan, ...], ready_at: int, duration_minutes: int) -> int | None:
    """First minute at or after `ready_at` where the whole cleanout fits in one allowed window.

    Changeovers may cross a break or the gap between two shifts on consecutive
    working days. They may not cross a multi-day stop such as Sunday.
    """
    openings = (
        max(ready_at, window.start)
        for window in windows
        if max(ready_at, window.start) + duration_minutes <= window.end
    )
    return min(openings, default=None)


def _append_production(
    line: Line,
    product: str,
    quantity: int,
    ready_at: int,
    slots: list[Slot],
) -> int:
    """Book production across working windows and return the minute the line is free again.

    A window too short for one unit is skipped. The same product continues after the break with no changeover.
    """
    units_per_hour = line.units_per_hour[product]
    remaining_quantity = quantity
    current_time = ready_at
    while remaining_quantity > 0:
        window = _next_work_window(line, current_time)
        if window is None:
            raise InfeasibleError(
                f"{line.id}: horizon overflow while producing {product} ({remaining_quantity} units left)"
            )
        minutes_and_units = _slice_that_fits(units_per_hour, remaining_quantity, window.minutes)
        if minutes_and_units is None:
            current_time = window.end
            continue
        minutes, produced_quantity = minutes_and_units
        slots.append(
            Production(
                start=window.start,
                end=window.start + minutes,
                product=product,
                quantity=produced_quantity,
            )
        )
        remaining_quantity -= produced_quantity
        current_time = window.start + minutes
    return current_time


def _slice_that_fits(units_per_hour: int, remaining_quantity: int, available_minutes: int) -> tuple[int, int] | None:
    """Minutes to book in this window, and the units those minutes actually produce.

    A line slower than 60 units/hour needs more than one minute per unit. A shift
    tail shorter than that is left empty; the same campaign continues after the break
    without a changeover. Returns None when even one unit does not fit.
    """
    minutes = min(math.ceil(remaining_quantity * 60 / units_per_hour), available_minutes)
    produced_quantity = min(remaining_quantity, units_per_hour * minutes // 60)
    if produced_quantity > 0:
        return minutes, produced_quantity

    minutes_for_one_unit = math.ceil(60 / units_per_hour)
    if minutes_for_one_unit > available_minutes:
        return None
    produced_quantity = min(remaining_quantity, units_per_hour * minutes_for_one_unit // 60)
    return (minutes_for_one_unit, produced_quantity) if produced_quantity > 0 else None


def _next_work_window(line: Line, current_time: int) -> TimeSpan | None:
    """The working span that still contains this minute, or the next one. None when no work remains in the horizon."""
    for span in line.working_time:
        if current_time < span.end:
            return TimeSpan(max(current_time, span.start), span.end)
    return None
