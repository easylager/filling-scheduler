"""Independent schedule validator.

`validate_schedule` checks a packed calendar: demand, eligibility, working time,
capacity, changeovers, overlaps, and fragmented runs. `validate` is the JSON
entry point used by `POST /api/validate`: it parses the document, then runs the
same checks, then checks the summary block.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TypedDict, assert_never

from filling.domain.model import Changeover, Production, Slot, Week


class ValidationMetrics(TypedDict):
    changeover_minutes: int
    changeover_count: int
    products_split_across_multiple_lines: int
    fragmentation: int
    line_hours: dict[str, float]
    max_line_hours: float
    plan_end_minute: int | None
    plan_end: str | None


@dataclass
class _State:
    """Units and changeover minutes actually found in the slots, plus the errors so far."""

    produced: dict[str, int]
    lines_of: dict[str, set[str]]
    errors: list[str] = field(default_factory=list)
    changeover_minutes: int = 0
    changeover_count: int = 0
    fragmentation: int = 0
    line_hours: dict[str, float] = field(default_factory=dict)
    finish_minute: dict[str, int] = field(default_factory=dict)


@dataclass
class _LineTimeline:
    """One line's timeline while the validator walks its slots.

    That is the last slot, the last product, and a changeover still waiting for the next run.
    """

    line: str
    previous_slot_end_minute: int | None = None
    previous_product: str | None = None
    changeover_before_next_run: Changeover | None = None
    product_runs: list[str] = field(default_factory=list)
    production_minutes: int = 0


def validate_schedule(week: Week, slots: Mapping[str, Sequence[Slot]]) -> tuple[list[str], ValidationMetrics]:
    """Check slots we built ourselves: demand, eligibility, shifts, changeovers, and no A-B-A run."""
    state = _check(week, slots)
    return state.errors, _metrics(week, state)


def validate(week: Week, document: dict[str, object]) -> tuple[list[str], ValidationMetrics]:
    """Check an uploaded schedule JSON: parse it, run the same slot rules, then match its summary."""
    parsed, errors = _parse_document(week, document)
    if parsed is None:
        return errors, _empty_metrics()
    state = _check(week, parsed)
    errors.extend(state.errors)
    _check_summary(week, document, state, errors)
    return errors, _metrics(week, state)


def _check(week: Week, slots: Mapping[str, Sequence[Slot]]) -> _State:
    """Walk every line from the start of the horizon and record what the slots actually did."""
    state = _State(
        produced={product: 0 for product in week.products},
        lines_of={product: set() for product in week.products},
    )
    lines_already_checked: set[str] = set()
    known_lines = {line.id for line in week.lines}
    for line, line_slots in slots.items():
        if line not in known_lines:
            state.errors.append(f"unknown line {line}")
            continue
        if line in lines_already_checked:
            state.errors.append(f"duplicate line {line}")
            continue
        lines_already_checked.add(line)
        line_timeline = _LineTimeline(line=line)
        for index, slot in enumerate(line_slots):
            _check_slot(week, line_timeline, index, slot, state)
        if line_timeline.changeover_before_next_run is not None:
            state.errors.append(f"{line} trailing changeover")
        # Two visits of the same product with something else between them is A-B-A.
        # A lunch between the same product is one run.
        for product, visits in Counter(line_timeline.product_runs).items():
            if visits > 1:
                state.fragmentation += visits - 1
                state.errors.append(f"{line}: product {product} appears in two non-adjacent runs")
        state.line_hours[line] = line_timeline.production_minutes / 60
    for product in week.products:
        if state.produced[product] != week.demand[product]:
            state.errors.append(f"{product} produced {state.produced[product]} != demand {week.demand[product]}")
    return state


def _check_slot(week: Week, line_timeline: _LineTimeline, index: int, slot: Slot, state: _State) -> None:
    """Reject a slot that ends before it starts, leaves the horizon, or overlaps the previous one."""
    line = line_timeline.line
    if slot.end <= slot.start:
        state.errors.append(f"{line}#{index} non-positive duration")
    if slot.start < 0 or slot.end > week.horizon_minutes:
        state.errors.append(f"{line}#{index} outside horizon")
    if line_timeline.previous_slot_end_minute is not None and slot.start < line_timeline.previous_slot_end_minute:
        state.errors.append(f"{line}#{index} overlap/out of order")
    line_timeline.previous_slot_end_minute = slot.end
    match slot:
        case Production():
            _check_production(week, line_timeline, index, slot, state)
        case Changeover():
            _check_changeover(week, line_timeline, index, slot, state)
        case _ as unreachable:
            assert_never(unreachable)


def _check_production(
    week: Week,
    line_timeline: _LineTimeline,
    index: int,
    slot: Production,
    state: _State,
) -> None:
    """A production slot must be eligible, sit inside working time, and not outrun the line's speed."""
    line = line_timeline.line
    plant_line = week.line(line)
    if not plant_line.can_make(slot.product):
        state.errors.append(f"{line}#{index} {slot.product} not eligible")
        return

    fits_in_shift = any(window.contains_span(slot.start, slot.end) for window in plant_line.working_time)
    if not fits_in_shift:
        state.errors.append(f"{line}#{index} production outside working time/in break")
    minutes = slot.end - slot.start
    if slot.quantity <= 0 or slot.quantity > plant_line.units_made_in(slot.product, minutes):
        state.errors.append(f"{line}#{index} capacity exceeded {slot.quantity} in {minutes}min")

    _check_changeover_pairing(week, line_timeline, index, slot.product, state)

    if not line_timeline.product_runs or line_timeline.product_runs[-1] != slot.product:
        line_timeline.product_runs.append(slot.product)
    state.produced[slot.product] += slot.quantity
    state.lines_of[slot.product].add(line)
    state.finish_minute[line] = slot.end
    line_timeline.previous_product = slot.product
    line_timeline.changeover_before_next_run = None
    line_timeline.production_minutes += minutes


def _check_changeover_pairing(
    week: Week,
    line_timeline: _LineTimeline,
    index: int,
    product: str,
    state: _State,
) -> None:
    """The changeover sitting in front of this run must be exactly the one the matrix requires."""
    line = line_timeline.line
    previous_product = line_timeline.previous_product
    waiting_changeover = line_timeline.changeover_before_next_run
    if previous_product is not None and previous_product != product:
        minutes_required = week.changeover_minutes(previous_product, product)
        if minutes_required == 0:
            if waiting_changeover is not None:
                state.errors.append(f"{line}#{index} changeover where the matrix says 0")
        elif waiting_changeover is None:
            state.errors.append(f"{line}#{index} missing changeover {previous_product}->{product}")
        elif (waiting_changeover.from_product, waiting_changeover.to_product) != (previous_product, product):
            state.errors.append(f"{line}#{index} changeover from/to mismatch")
    elif waiting_changeover is not None:
        state.errors.append(f"{line}#{index} changeover without product switch")


def _check_changeover(
    week: Week,
    line_timeline: _LineTimeline,
    index: int,
    slot: Changeover,
    state: _State,
) -> None:
    """A changeover must name the previous product, last exactly as long as the matrix, and sit in an allowed window."""
    line = line_timeline.line
    if line_timeline.changeover_before_next_run is not None:
        state.errors.append(f"{line}#{index} double changeover")
    if line_timeline.previous_product != slot.from_product:
        state.errors.append(f"{line}#{index} changeover fromProduct != previous product")
    try:
        minutes_on_matrix = week.changeover_minutes(slot.from_product, slot.to_product)
    except KeyError:
        pair = f"{slot.from_product}->{slot.to_product}"
        state.errors.append(f"{line}#{index} changeover names unknown product pair {pair}")
        return
    minutes = slot.end - slot.start
    if slot.duration_minutes != minutes_on_matrix or minutes != slot.duration_minutes:
        state.errors.append(
            f"{line}#{index} changeover duration {minutes}/{slot.duration_minutes} != matrix {minutes_on_matrix}"
        )
    fits_in_changeover_window = any(window.contains_span(slot.start, slot.end) for window in week.changeover_windows)
    if not fits_in_changeover_window:
        state.errors.append(f"{line}#{index} changeover in non-allowed window (e.g. Sunday)")
    state.changeover_minutes += slot.duration_minutes
    state.changeover_count += 1
    line_timeline.changeover_before_next_run = slot


def _parse_document(
    week: Week,
    document: dict[str, object],
) -> tuple[dict[str, list[Slot]] | None, list[str]]:
    """Turn uploaded line blocks into slots. A slot that cannot be read is an error and is left out."""
    errors: list[str] = []
    if document.get("timeZone") != week.time_zone_name:
        errors.append("timeZone mismatch")
    raw_lines = document.get("lines", [])
    if not isinstance(raw_lines, list):
        return None, ["lines must be a list"]

    parsed: dict[str, list[Slot]] = {}
    seen: set[str] = set()
    for line_block in raw_lines:
        line, line_slots, line_errors = _parse_line(week, line_block, seen)
        errors.extend(line_errors)
        if line is not None and line_slots is not None:
            parsed[line] = line_slots
    return parsed, errors


def _parse_line(
    week: Week,
    line_block: object,
    lines_already_seen: set[str],
) -> tuple[str | None, list[Slot] | None, list[str]]:
    """Read one `{line, slots}` object. Unknown or repeated line ids are refused before any slot is trusted."""
    errors: list[str] = []
    if not isinstance(line_block, dict):
        return None, None, ["line block must be an object"]
    line = str(line_block.get("line"))
    raw_slots = line_block.get("slots", [])
    if line not in {item.id for item in week.lines}:
        return None, None, [f"unknown line {line}"]
    if line in lines_already_seen:
        return None, None, [f"duplicate line {line}"]
    lines_already_seen.add(line)
    if not isinstance(raw_slots, list):
        return None, None, [f"{line} slots must be a list"]

    slots: list[Slot] = []
    for index, slot_json in enumerate(raw_slots):
        slot, slot_errors = _parse_slot(week, line, index, slot_json)
        errors.extend(slot_errors)
        if slot is not None:
            slots.append(slot)
    return line, slots, errors


def _parse_slot(
    week: Week,
    line: str,
    index: int,
    slot_json: object,
) -> tuple[Slot | None, list[str]]:
    """Read one production or changeover object. A bad timestamp drops the slot and keeps the error."""
    if not isinstance(slot_json, dict):
        return None, [f"{line}#{index} slot must be an object"]
    errors: list[str] = []
    start = _parse_minute(week, slot_json.get("start"), f"{line}#{index}.start", errors)
    end = _parse_minute(week, slot_json.get("end"), f"{line}#{index}.end", errors)
    if start is None or end is None:
        return None, errors

    slot_type = slot_json.get("type")
    if slot_type == "production":
        quantity = _as_int(slot_json.get("quantityUnits"))
        if quantity is None:
            errors.append(f"{line}#{index} quantityUnits must be an integer")
            return None, errors
        return Production(start, end, str(slot_json.get("product")), quantity), errors
    if slot_type == "changeover":
        duration = _as_int(slot_json.get("durationMinutes"))
        if duration is None:
            errors.append(f"{line}#{index} durationMinutes must be an integer")
            return None, errors
        slot = Changeover(
            start=start,
            end=end,
            from_product=str(slot_json.get("fromProduct")),
            to_product=str(slot_json.get("toProduct")),
            duration_minutes=duration,
        )
        return slot, errors
    errors.append(f"{line}#{index} unknown type")
    return None, errors


def _check_summary(week: Week, document: dict[str, object], state: _State, errors: list[str]) -> None:
    """The summary block must describe the same schedule as the slots in this file.

    Produced units, changeover minutes, and how many products run on more than one
    line are taken from slots that parsed. `slotCount` is not: it counts every slot
    object written in the file, including ones we could not read.
    """
    claimed = document.get("summary", {})
    if not isinstance(claimed, dict):
        errors.append("summary missing")
        return
    if claimed.get("producedByProduct") != state.produced:
        errors.append("summary.producedByProduct mismatch")
    if claimed.get("totalChangeoverMinutes") != state.changeover_minutes:
        errors.append("summary.totalChangeoverMinutes mismatch")

    products_split_across_lines = sum(1 for product in week.products if len(state.lines_of[product]) > 1)
    if claimed.get("productsSplitAcrossMultipleLines") != products_split_across_lines:
        errors.append("summary.split mismatch")

    # A slot that failed to parse must still count. Otherwise it vanishes from
    # slotCount and the summary looks consistent with a schedule we never accepted.
    uploaded_lines = document.get("lines", [])
    slots_written_in_file = 0
    if isinstance(uploaded_lines, list):
        for line_block in uploaded_lines:
            slots_in_this_line = line_block.get("slots") if isinstance(line_block, dict) else None
            if isinstance(slots_in_this_line, list):
                slots_written_in_file += len(slots_in_this_line)
    if claimed.get("slotCount") != slots_written_in_file:
        errors.append("summary.slotCount mismatch")


def _metrics(week: Week, state: _State) -> ValidationMetrics:
    """Numbers the API returns alongside the errors: changeovers, splits, hours, and when the plan ends."""
    products_split_across_lines = sum(1 for product in week.products if len(state.lines_of[product]) > 1)
    plan_end_minute = max(state.finish_minute.values()) if state.finish_minute else None
    line_hours = {line: round(hours, 2) for line, hours in state.line_hours.items()}
    return {
        "changeover_minutes": state.changeover_minutes,
        "changeover_count": state.changeover_count,
        "products_split_across_multiple_lines": products_split_across_lines,
        "fragmentation": state.fragmentation,
        "line_hours": line_hours,
        "max_line_hours": round(max(line_hours.values()), 2) if line_hours else 0.0,
        "plan_end_minute": plan_end_minute,
        "plan_end": week.clock_time(plan_end_minute) if plan_end_minute is not None else None,
    }


def _empty_metrics() -> ValidationMetrics:
    """Zeros returned when the uploaded document cannot be parsed far enough to measure a schedule."""
    return {
        "changeover_minutes": 0,
        "changeover_count": 0,
        "products_split_across_multiple_lines": 0,
        "fragmentation": 0,
        "line_hours": {},
        "max_line_hours": 0.0,
        "plan_end_minute": None,
        "plan_end": None,
    }


def _parse_minute(week: Week, text: object, label: str, errors: list[str]) -> int | None:
    """Minutes from the horizon start. The offset must be the plant zone's offset at that instant."""
    if not isinstance(text, str):
        errors.append(f"{label}: timestamp is not a string")
        return None
    try:
        instant = datetime.fromisoformat(text)
    except ValueError:
        errors.append(f"{label}: invalid ISO-8601 timestamp {text!r}")
        return None
    if instant.tzinfo is None:
        errors.append(f"{label}: timestamp {text!r} is missing a timezone offset")
        return None
    expected = instant.astimezone(week.time_zone).utcoffset()
    if instant.utcoffset() != expected:
        errors.append(f"{text}: offset != {week.time_zone_name} offset at that instant")
    return int((instant.astimezone(UTC) - week.horizon_start).total_seconds() // 60)


def _as_int(value: object) -> int | None:
    """A real integer. `True` is an `int` in Python and is not a quantity."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value
