"""Immutable domain model for a filling-line scheduling week and its output document.

All internal timestamps are stored as whole minutes from `origin` in UTC.
Converting through UTC ensures a daylight-saving transition changes the
rendered local offset without stretching or shrinking shift durations.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any, Literal, assert_never
from zoneinfo import ZoneInfo

DAY_NAMES = (
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
    "FRIDAY",
    "SATURDAY",
    "SUNDAY",
)

type CampaignsByLine = dict[str, tuple[Campaign, ...]]
type BandKind = Literal["work", "break", "gap", "closed"]


@dataclass(frozen=True, slots=True, order=True)
class TimeSpan:
    """Half-open interval [start, end) measured in whole minutes from horizon origin."""

    start: int
    end: int

    @property
    def minutes(self) -> int:
        return self.end - self.start

    def contains_minute(self, minute: int) -> bool:
        return self.start <= minute < self.end

    def contains_span(self, start: int, end: int) -> bool:
        return self.start <= start and end <= self.end

    def overlap_minutes(self, start: int, end: int) -> int:
        return max(0, min(self.end, end) - max(self.start, start))

    def clip(self, lower_bound: int, upper_bound: int) -> TimeSpan | None:
        start, end = max(self.start, lower_bound), min(self.end, upper_bound)
        return TimeSpan(start, end) if end > start else None


@dataclass(frozen=True, slots=True)
class Band:
    start: int
    end: int
    kind: BandKind


@dataclass(frozen=True, slots=True)
class Production:
    start: int
    end: int
    product: str
    quantity: int


@dataclass(frozen=True, slots=True)
class Changeover:
    start: int
    end: int
    from_product: str
    to_product: str
    duration_minutes: int


type Slot = Production | Changeover


@dataclass(frozen=True, slots=True)
class Line:
    id: str
    units_per_hour: Mapping[str, int]
    working_time: tuple[TimeSpan, ...]

    @property
    def working_minutes(self) -> int:
        return sum(span.minutes for span in self.working_time)

    def __post_init__(self) -> None:
        """The speed table is a mapping, not a dict a caller can edit after the line is built."""
        object.__setattr__(self, "units_per_hour", MappingProxyType(dict(self.units_per_hour)))

    def can_make(self, product: str) -> bool:
        return product in self.units_per_hour

    def minutes_to_make(self, product: str, quantity: int) -> int:
        return math.ceil(quantity * 60 / self.units_per_hour[product])

    def units_made_in(self, product: str, minutes: int) -> int:
        return self.units_per_hour[product] * minutes // 60


@dataclass(frozen=True, slots=True)
class Campaign:
    product: str
    quantity: int


@dataclass(frozen=True, slots=True)
class Week:
    lines: tuple[Line, ...]
    products: tuple[str, ...]
    demand: Mapping[str, int]
    changeover_windows: tuple[TimeSpan, ...]
    calendar_bands: tuple[Band, ...]
    time_zone_name: str
    time_zone: ZoneInfo
    horizon_start: datetime
    horizon_minutes: int
    fingerprint: str
    _changeover_minutes: Mapping[tuple[str, str], int]

    def __post_init__(self) -> None:
        """Demand and the changeover matrix stay fixed. `frozen` alone does not stop a dict write."""
        object.__setattr__(self, "demand", MappingProxyType(dict(self.demand)))
        object.__setattr__(self, "_changeover_minutes", MappingProxyType(dict(self._changeover_minutes)))

    def changeover_minutes(self, from_product: str, to_product: str) -> int:
        return self._changeover_minutes[(from_product, to_product)]

    def lines_that_can_make(self, product: str) -> tuple[Line, ...]:
        return tuple(line for line in self.lines if line.can_make(product))

    def line(self, line_id: str) -> Line:
        """The line with this id. A missing id is a programming error, not a refusal the planner can fix."""
        for line in self.lines:
            if line.id == line_id:
                return line
        raise KeyError(line_id)

    def demand_of(self, product: str) -> int:
        return self.demand[product]

    def products_to_make(self) -> tuple[str, ...]:
        return tuple(product for product in self.products if self.demand[product] > 0)

    def clock_time(self, minute: int) -> str:
        """Local clock in the plant zone.

        The offset is the zone's offset at that minute, so DST does not stretch the duration.
        """
        instant = self.horizon_start + timedelta(minutes=minute)
        return instant.astimezone(self.time_zone).isoformat(timespec="seconds")

    def minute_from_start(self, local: datetime) -> int:
        return int((local.astimezone(UTC) - self.horizon_start).total_seconds() // 60)


def fingerprint_for(
    *,
    time_zone_name: str,
    start: str,
    end: str,
    products: Sequence[str],
    demand: Mapping[str, int],
    lines: Sequence[str],
    units_per_hour: Mapping[tuple[str, str], int],
    changeover_minutes: Mapping[str, Mapping[str, int]],
    calendar: Mapping[str, Any],
) -> str:
    """SHA-256 of the fields that affect the schedule.

    Intentionally excludes `id`, `description`, and JSON key ordering so
    cosmetic edits produce the exact same cache key and `scheduleId`.
    """
    canonical_fields = {
        "timeZone": time_zone_name,
        "start": start,
        "end": end,
        "demand": [{"product": product, "quantityUnits": demand[product]} for product in products],
        "lines": [
            {
                "line": line,
                "eligibleProducts": [
                    {"product": product, "capacityUnitsPerHour": units_per_hour[(line, product)]}
                    for product in products
                    if (line, product) in units_per_hour
                ],
            }
            for line in lines
        ],
        "calendar": calendar,
        "changeoverMatrixMinutes": {
            from_product: {to_product: changeover_minutes[from_product][to_product] for to_product in products}
            for from_product in products
        },
    }
    canonical_json = json.dumps(canonical_fields, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical_json).hexdigest()


def schedule_id(week: Week) -> str:
    """Short id of this week. Same input, ignoring description and key order, keeps the same id."""
    return "s-" + week.fingerprint[:12]


def _serialize_slot(week: Week, slot: Slot) -> dict[str, object]:
    """One production or changeover slot in the schedule file, with clocks rendered in the plant zone."""
    match slot:
        case Production(start=start, end=end, product=product, quantity=quantity):
            return {
                "type": "production",
                "start": week.clock_time(start),
                "end": week.clock_time(end),
                "product": product,
                "quantityUnits": quantity,
            }
        case Changeover(
            start=start,
            end=end,
            from_product=from_product,
            to_product=to_product,
            duration_minutes=duration_minutes,
        ):
            return {
                "type": "changeover",
                "start": week.clock_time(start),
                "end": week.clock_time(end),
                "fromProduct": from_product,
                "toProduct": to_product,
                "durationMinutes": duration_minutes,
            }
        case _ as unreachable:
            assert_never(unreachable)


def to_document(
    week: Week,
    packed: Mapping[str, Sequence[Slot]],
    schedule_code: str,
) -> dict[str, object]:
    """The schedule file: one block of slots per line, and a summary counted from those same slots.

    Production slots add units and record which lines a product ran on. Changeover slots add minutes only.
    """
    lines_payload: list[dict[str, object]] = []
    produced = {product: 0 for product in week.products}
    changeover_minutes = 0
    slot_count = 0
    lines_by_product: dict[str, set[str]] = {product: set() for product in week.products}

    for line in week.lines:
        serialized_slots: list[dict[str, object]] = []
        for slot in packed.get(line.id, ()):
            serialized_slots.append(_serialize_slot(week, slot))
            match slot:
                case Production(product=product, quantity=quantity):
                    produced[product] += quantity
                    lines_by_product[product].add(line.id)
                case Changeover(duration_minutes=duration_minutes):
                    changeover_minutes += duration_minutes
                case _ as unreachable:
                    assert_never(unreachable)
        slot_count += len(serialized_slots)
        lines_payload.append({"line": line.id, "slots": serialized_slots})

    products_split_across_lines = sum(1 for product in week.products if len(lines_by_product[product]) > 1)
    return {
        "scheduleId": schedule_code,
        "timeZone": week.time_zone_name,
        "lines": lines_payload,
        "summary": {
            "producedByProduct": produced,
            "totalChangeoverMinutes": changeover_minutes,
            "productsSplitAcrossMultipleLines": products_split_across_lines,
            "slotCount": slot_count,
        },
    }
