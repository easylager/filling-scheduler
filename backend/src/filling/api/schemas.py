"""HTTP request schemas. Re-exports domain input models so API callers import from one place."""

from __future__ import annotations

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


__all__ = [
    "AssignmentInput",
    "Break",
    "Calendar",
    "DemandItem",
    "EligibleProduct",
    "Horizon",
    "LineInput",
    "Shift",
    "ValidateBody",
]
