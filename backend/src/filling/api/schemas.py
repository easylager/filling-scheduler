"""HTTP request and response schemas.

Request models are the domain input. Response models are what OpenAPI publishes,
so a generated client does not have to restate the schedule by hand.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field
from pydantic.alias_generators import to_camel

from filling.domain.schemas import (
    AssignmentInput,
    Break,
    Calendar,
    DemandItem,
    EligibleProduct,
    Horizon,
    LineInput,
    Shift,
    StrictModel,
)


class ValidateBody(StrictModel):
    problem: AssignmentInput
    schedule: dict[str, object]


class CamelModel(StrictModel):
    """JSON uses camelCase. Python keeps snake_case, and either spelling fills the field."""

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


Slot = Annotated[ProductionSlot | ChangeoverSlot, Field(discriminator="type")]


class ScheduleLine(CamelModel):
    line: str
    slots: list[Slot]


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


class PlanResponse(CamelModel):
    schedule: ScheduleDocument
    report: ScheduleReport


class ValidateMetrics(CamelModel):
    changeover_minutes: int
    changeover_count: int
    products_split_across_multiple_lines: int
    fragmentation: int
    line_hours: dict[str, float]
    max_line_hours: float
    plan_end_minute: int | None
    plan_end: str | None


class ValidateResponse(StrictModel):
    ok: bool
    errors: list[str]
    metrics: ValidateMetrics


class HealthResponse(StrictModel):
    status: Literal["ok"]


__all__ = [
    "AssignmentInput",
    "Break",
    "Calendar",
    "DemandItem",
    "EligibleProduct",
    "HealthResponse",
    "Horizon",
    "LineInput",
    "PlanResponse",
    "Shift",
    "ValidateBody",
    "ValidateResponse",
]
