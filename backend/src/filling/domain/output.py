"""Output contract: the schedule document the assignment asks for, and the report the UI shows beside it.

The models live in the domain so the pipeline can build them without importing the HTTP adapter.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Annotated, Literal, assert_never

from pydantic import ConfigDict, Field
from pydantic.alias_generators import to_camel

from filling.domain.model import Changeover, Production, Slot, Week
from filling.domain.schemas import StrictModel


class CamelModel(StrictModel):
    """camelCase on the wire, snake_case in Python. Either spelling fills a field."""

    model_config = ConfigDict(extra="forbid", alias_generator=to_camel, populate_by_name=True)


class ProductionSlot(CamelModel):
    type: Literal["production"]
    start: str
    end: str
    product: str
    quantity_units: int


class ChangeoverSlot(CamelModel):
    type: Literal["changeover"]
    start: str
    end: str
    from_product: str
    to_product: str
    duration_minutes: int


SlotDocument = Annotated[ProductionSlot | ChangeoverSlot, Field(discriminator="type")]


class ScheduleLine(CamelModel):
    line: str
    slots: list[SlotDocument]


class ScheduleSummary(CamelModel):
    produced_by_product: dict[str, int]
    total_changeover_minutes: int
    products_split_across_multiple_lines: int
    slot_count: int


class ScheduleDocument(CamelModel):
    schedule_id: str
    time_zone: str
    lines: list[ScheduleLine]
    summary: ScheduleSummary


class ValidationBlock(CamelModel):
    ok: bool
    errors: list[str]


class CalendarBand(CamelModel):
    start: str
    end: str
    kind: Literal["work", "break", "gap", "closed"]


class ScheduleReport(CamelModel):
    solver_status: str
    solver_status_stage2: str | None
    changeover_minutes: int
    changeover_lower_bound: int | None
    changeover_gap: float | None
    changeover_count: int
    changeover_minutes_in_working_time: int
    changeover_minutes_in_breaks_or_gaps: int
    products_split_across_multiple_lines: int
    fragmentation: int
    max_simultaneous_changeovers: int
    plan_end: str | None
    busiest_line_hours: float
    lines_used: int
    line_count: int
    line_hours: dict[str, float]
    capacity_mode: str
    min_campaign_relaxed: bool
    fallback: str | None
    solve_seconds: float
    has_spare_capacity: bool
    validation: ValidationBlock
    bands: list[CalendarBand]


def to_document(week: Week, packed: Mapping[str, Sequence[Slot]], schedule_code: str) -> ScheduleDocument:
    """The schedule file. The summary is counted from the same slots that are written out."""
    lines: list[ScheduleLine] = []
    produced = {product: 0 for product in week.products}
    lines_by_product: dict[str, set[str]] = {product: set() for product in week.products}
    changeover_minutes = 0

    for line in week.lines:
        line_slots = packed.get(line.id, ())
        for slot in line_slots:
            match slot:
                case Production(product=product, quantity=quantity):
                    produced[product] += quantity
                    lines_by_product[product].add(line.id)
                case Changeover(duration_minutes=duration_minutes):
                    changeover_minutes += duration_minutes
                case _ as unreachable:
                    assert_never(unreachable)
        lines.append(ScheduleLine(line=line.id, slots=[_slot_document(week, slot) for slot in line_slots]))

    return ScheduleDocument(
        schedule_id=schedule_code,
        time_zone=week.time_zone_name,
        lines=lines,
        summary=ScheduleSummary(
            produced_by_product=produced,
            total_changeover_minutes=changeover_minutes,
            products_split_across_multiple_lines=sum(1 for used in lines_by_product.values() if len(used) > 1),
            slot_count=sum(len(block.slots) for block in lines),
        ),
    )


def _slot_document(week: Week, slot: Slot) -> ProductionSlot | ChangeoverSlot:
    match slot:
        case Production():
            return ProductionSlot(
                type="production",
                start=week.clock_time(slot.start),
                end=week.clock_time(slot.end),
                product=slot.product,
                quantity_units=slot.quantity,
            )
        case Changeover():
            return ChangeoverSlot(
                type="changeover",
                start=week.clock_time(slot.start),
                end=week.clock_time(slot.end),
                from_product=slot.from_product,
                to_product=slot.to_product,
                duration_minutes=slot.duration_minutes,
            )
        case _ as unreachable:
            assert_never(unreachable)
