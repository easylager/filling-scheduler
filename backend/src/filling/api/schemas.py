"""HTTP request and response envelopes.

The schedule document and the report are the domain output contract. This module only wraps them,
so OpenAPI publishes one definition and a generated client does not restate it.
"""

from __future__ import annotations

from typing import Literal

from filling.domain.output import CamelModel, ScheduleDocument, ScheduleReport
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
