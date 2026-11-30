"""Input contract for a scheduling assignment, validated at the system boundary.

These models belong to the domain layer so calendar construction and tests do
not depend on the HTTP adapter (`filling.api`).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

from filling.domain.model import DAY_NAMES

_CLOCK_PATTERN = re.compile(r"^\d{2}:\d{2}$")
_VALID_DAYS = frozenset(DAY_NAMES)


def _reject_bool(value: object) -> object:
    """JSON `true` is not a quantity. Pydantic would otherwise count it as 1."""
    if isinstance(value, bool):
        raise ValueError("must be an integer, not true or false")
    return value


Integer = Annotated[int, BeforeValidator(_reject_bool)]


def _validate_clock(value: str) -> str:
    """HH:MM on a 24-hour clock. `24:00` and a single-digit hour are refused here, not later in the calendar."""
    if not _CLOCK_PATTERN.match(value):
        raise ValueError("time must be formatted as HH:MM")
    hour, minute = int(value[:2]), int(value[3:])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("time must be between 00:00 and 23:59")
    return value


def _parse_iso_with_offset(value: str, field_name: str) -> datetime:
    """An ISO timestamp that carries an offset.

    A naive clock would make the horizon length depend on the server zone.
    """
    try:
        instant = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid ISO-8601 timestamp") from exc
    if instant.tzinfo is None:
        raise ValueError(f"{field_name} must include a timezone offset")
    return instant


class StrictModel(BaseModel):
    """Reject unknown fields so typos in input JSON fail loudly instead of silently."""

    model_config = ConfigDict(extra="forbid")


class Horizon(StrictModel):
    start: str
    end: str
    timeZone: str
    precisionMinutes: Literal[1]

    @field_validator("timeZone")
    @classmethod
    def valid_zone(cls, value: str) -> str:
        """The zone must be a real IANA name.

        An offset such as `+02:00` is not enough, because the calendar walks local dates.
        """
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
            raise ValueError(f"unknown IANA time zone: {value}") from exc
        return value

    @model_validator(mode="after")
    def valid_span(self) -> Horizon:
        """The horizon must have a positive length. Equal start and end would build a week with no working time."""
        start = _parse_iso_with_offset(self.start, "start")
        end = _parse_iso_with_offset(self.end, "end")
        if end <= start:
            raise ValueError("planningHorizon.end must be after planningHorizon.start")
        return self


class DemandItem(StrictModel):
    product: str = Field(min_length=1)
    quantityUnits: Integer = Field(ge=0)


class EligibleProduct(StrictModel):
    product: str = Field(min_length=1)
    capacityUnitsPerHour: Integer = Field(ge=0)


class LineInput(StrictModel):
    """One line as it arrives in the file: a name and the products it is allowed to run."""

    line: str = Field(min_length=1)
    eligibleProducts: list[EligibleProduct]

    @model_validator(mode="after")
    def unique_eligible(self) -> LineInput:
        """A product may be eligible on a line only once. A duplicate would otherwise hide which speed the week uses."""
        products_already_listed: set[str] = set()
        for item in self.eligibleProducts:
            if item.product in products_already_listed:
                raise ValueError(f"{self.line} lists product {item.product} more than once")
            products_already_listed.add(item.product)
        return self


class Break(StrictModel):
    startTime: str
    endTime: str
    startsNextDay: bool = False

    @field_validator("startTime", "endTime")
    @classmethod
    def valid_clock(cls, value: str) -> str:
        return _validate_clock(value)


class Shift(StrictModel):
    code: str = Field(min_length=1)
    startTime: str
    endTime: str
    endsNextDay: bool = False
    breaks: list[Break] = Field(default_factory=list)

    @field_validator("startTime", "endTime")
    @classmethod
    def valid_clock(cls, value: str) -> str:
        return _validate_clock(value)


class Calendar(StrictModel):
    workingDays: list[str]
    shifts: list[Shift]
    appliesToLines: list[str] | None = None

    @field_validator("workingDays")
    @classmethod
    def valid_days(cls, value: list[str]) -> list[str]:
        """Weekday names must be the uppercase English names. `Monday` would otherwise silently close that day."""
        unknown_days = [day for day in value if day not in _VALID_DAYS]
        if unknown_days:
            raise ValueError(f"unknown working day: {unknown_days[0]} (expected uppercase weekday name)")
        return value


class AssignmentInput(StrictModel):
    id: str | None = None
    description: str | None = None
    planningHorizon: Horizon
    demand: list[DemandItem]
    lines: list[LineInput]
    calendar: Calendar
    changeoverMatrixMinutes: dict[str, dict[str, Integer]]

    @model_validator(mode="after")
    def check_references_and_matrix(self) -> AssignmentInput:
        """Every product and line is named once, every matrix pair exists, and a line does not
        name a product the demand omitted.

        The diagonal must be zero: a product following itself is not a changeover.
        A negative entry would invent time.
        """
        products = [item.product for item in self.demand]
        if len(products) != len(set(products)):
            raise ValueError("demand product codes must be unique")

        line_names = [line.line for line in self.lines]
        if len(line_names) != len(set(line_names)):
            raise ValueError("line names must be unique")

        if self.calendar.appliesToLines is not None:
            known_lines = set(line_names)
            unknown_lines = [line_id for line_id in self.calendar.appliesToLines if line_id not in known_lines]
            if unknown_lines:
                raise ValueError(f"calendar.appliesToLines names unknown line {unknown_lines[0]}")

        products_missing_a_pair = [
            product
            for product in products
            if product not in self.changeoverMatrixMinutes
            or any(other_product not in self.changeoverMatrixMinutes[product] for other_product in products)
        ]
        if products_missing_a_pair:
            raise ValueError("changeover matrix is missing a pair for " + ", ".join(products_missing_a_pair))

        for from_product in products:
            minutes_by_product = self.changeoverMatrixMinutes[from_product]
            if minutes_by_product[from_product] != 0:
                raise ValueError(f"changeover matrix diagonal for {from_product} must be 0")
            for to_product in products:
                if minutes_by_product[to_product] < 0:
                    raise ValueError(f"changeover matrix entry {from_product}->{to_product} cannot be negative")

        demanded_products = set(products)
        for line in self.lines:
            unknown_products = [item.product for item in line.eligibleProducts if item.product not in demanded_products]
            if unknown_products:
                raise ValueError(f"{line.line} names unknown product {unknown_products[0]}")
        return self
