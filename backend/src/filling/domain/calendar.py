"""Expand the shift calendar into minute spans: working time, changeover windows, and the bands the UI draws."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

from filling.domain.model import DAY_NAMES, Band, BandKind, Line, TimeSpan, Week, fingerprint_for
from filling.domain.schemas import AssignmentInput, Break, Calendar, Shift


@dataclass(frozen=True, slots=True, order=True)
class _ShiftWindow:
    span: TimeSpan
    start_date: date


def week_from_input(assignment: AssignmentInput) -> Week:
    """The week the solver and the validator read.

    A line left out of `appliesToLines` has no working time. Without that list, every line follows the calendar.
    """
    horizon = assignment.planningHorizon
    time_zone = ZoneInfo(horizon.timeZone)
    horizon_start = datetime.fromisoformat(horizon.start).astimezone(UTC)
    horizon_end = datetime.fromisoformat(horizon.end).astimezone(UTC)
    horizon_minutes = int((horizon_end - horizon_start).total_seconds() // 60)

    products = [item.product for item in assignment.demand]
    demand = {item.product: item.quantityUnits for item in assignment.demand}
    line_ids = [item.line for item in assignment.lines]

    # A speed of zero means the line cannot make that product.
    units_per_hour = {
        (item.line, eligible.product): eligible.capacityUnitsPerHour
        for item in assignment.lines
        for eligible in item.eligibleProducts
        if eligible.capacityUnitsPerHour > 0
    }
    changeover_minutes = {
        from_product: dict(minutes_by_product)
        for from_product, minutes_by_product in assignment.changeoverMatrixMinutes.items()
    }

    work_spans, changeover_windows, calendar_bands = _expand_calendar(
        horizon_start, horizon_minutes, time_zone, assignment.calendar
    )

    covered_lines = (
        set(assignment.calendar.appliesToLines) if assignment.calendar.appliesToLines is not None else set(line_ids)
    )
    lines = tuple(
        Line(
            id=line_id,
            units_per_hour={
                product: units_each_hour
                for (speed_line, product), units_each_hour in units_per_hour.items()
                if speed_line == line_id
            },
            working_time=work_spans if line_id in covered_lines else (),
        )
        for line_id in line_ids
    )

    fingerprint = fingerprint_for(
        time_zone_name=horizon.timeZone,
        start=_format_iso(horizon_start, time_zone, 0),
        end=_format_iso(horizon_start, time_zone, horizon_minutes),
        products=products,
        demand=demand,
        lines=line_ids,
        units_per_hour=units_per_hour,
        changeover_minutes=changeover_minutes,
        calendar=assignment.calendar.model_dump(exclude_none=True),
    )
    return Week(
        lines=lines,
        products=tuple(products),
        demand=demand,
        changeover_windows=changeover_windows,
        calendar_bands=calendar_bands,
        time_zone_name=horizon.timeZone,
        time_zone=time_zone,
        horizon_start=horizon_start,
        horizon_minutes=horizon_minutes,
        fingerprint=fingerprint,
        _changeover_minutes={
            (from_product, to_product): minutes
            for from_product, row in changeover_minutes.items()
            for to_product, minutes in row.items()
        },
    )


def _expand_calendar(
    horizon_start: datetime,
    horizon_minutes: int,
    time_zone: ZoneInfo,
    calendar: Calendar,
) -> tuple[tuple[TimeSpan, ...], tuple[TimeSpan, ...], tuple[Band, ...]]:
    """The walk starts one local day early, so a night shift that began before the horizon is clipped in."""
    working_days = set(calendar.workingDays)
    work_spans: list[TimeSpan] = []
    break_spans: list[TimeSpan] = []
    shift_windows: list[_ShiftWindow] = []

    day = horizon_start.astimezone(time_zone).date() - timedelta(days=1)
    last_day = (horizon_start + timedelta(minutes=horizon_minutes)).astimezone(time_zone).date()
    while day <= last_day:
        if DAY_NAMES[day.weekday()] in working_days:
            for shift in calendar.shifts:
                shift_span = _shift_to_span(day, shift, horizon_start, time_zone)
                raw_breaks = _break_spans_for_shift(day, shift, shift_span, horizon_start, time_zone)
                shift_work, shift_breaks = _subtract_breaks(shift_span, raw_breaks, horizon_minutes)
                shift_windows.append(_ShiftWindow(span=shift_span, start_date=day))
                work_spans.extend(shift_work)
                break_spans.extend(shift_breaks)
        day += timedelta(days=1)

    changeover_windows, daily_gaps = _collect_changeover_windows(shift_windows, horizon_minutes)
    bands = _build_timeline_bands(horizon_minutes, work_spans, break_spans, daily_gaps)
    return _merge_overlapping_spans(work_spans), _merge_overlapping_spans(changeover_windows), bands


def _shift_to_span(day: date, shift: Shift, horizon_start: datetime, time_zone: ZoneInfo) -> TimeSpan:
    """`endsNextDay`, or an end clock not after the start clock, puts the end on the next date."""
    start_clock = _parse_clock_time(shift.startTime)
    end_clock = _parse_clock_time(shift.endTime)
    end_day = day + timedelta(days=1) if shift.endsNextDay or end_clock <= start_clock else day
    return TimeSpan(
        start=_to_horizon_minute(datetime.combine(day, start_clock, time_zone), horizon_start),
        end=_to_horizon_minute(datetime.combine(end_day, end_clock, time_zone), horizon_start),
    )


def _break_spans_for_shift(
    day: date,
    shift: Shift,
    shift_span: TimeSpan,
    horizon_start: datetime,
    time_zone: ZoneInfo,
) -> list[TimeSpan]:
    break_spans: list[TimeSpan] = []
    for break_window in shift.breaks:
        break_spans.append(_break_span(day, shift_span, break_window, horizon_start, time_zone))
    return break_spans


def _break_span(
    day: date,
    shift_span: TimeSpan,
    break_window: Break,
    horizon_start: datetime,
    time_zone: ZoneInfo,
) -> TimeSpan:
    start_clock = _parse_clock_time(break_window.startTime)
    end_clock = _parse_clock_time(break_window.endTime)

    def on(break_day: date) -> TimeSpan:
        end_day = break_day + timedelta(days=1) if end_clock <= start_clock else break_day
        return TimeSpan(
            start=_to_horizon_minute(datetime.combine(break_day, start_clock, time_zone), horizon_start),
            end=_to_horizon_minute(datetime.combine(end_day, end_clock, time_zone), horizon_start),
        )

    if break_window.startsNextDay:
        return on(day + timedelta(days=1))
    same_day = on(day)
    if _overlaps(same_day, shift_span):
        return same_day
    next_day = on(day + timedelta(days=1))
    if _overlaps(next_day, shift_span):
        return next_day
    return same_day


def _overlaps(left: TimeSpan, right: TimeSpan) -> bool:
    return left.start < right.end and right.start < left.end


def _subtract_breaks(
    shift_span: TimeSpan,
    raw_breaks: list[TimeSpan],
    horizon_minutes: int,
) -> tuple[list[TimeSpan], list[TimeSpan]]:
    """Working pieces and break pieces of one shift, both clipped to the horizon."""
    work_spans: list[TimeSpan] = []
    break_spans: list[TimeSpan] = []
    current_time = shift_span.start

    for break_window in sorted(raw_breaks):
        if break_window.start > current_time:
            work_piece = TimeSpan(current_time, break_window.start).clip(0, horizon_minutes)
            if work_piece is not None:
                work_spans.append(work_piece)
        # A break written wider than its shift must not paint time outside the shift.
        inside_shift = TimeSpan(
            max(break_window.start, shift_span.start),
            min(break_window.end, shift_span.end),
        )
        clipped_break = inside_shift.clip(0, horizon_minutes)
        if clipped_break is not None:
            break_spans.append(clipped_break)
        current_time = max(current_time, break_window.end)

    if shift_span.end > current_time:
        tail_piece = TimeSpan(current_time, shift_span.end).clip(0, horizon_minutes)
        if tail_piece is not None:
            work_spans.append(tail_piece)
    return work_spans, break_spans


def _collect_changeover_windows(
    shift_windows: list[_ShiftWindow],
    horizon_minutes: int,
) -> tuple[list[TimeSpan], list[TimeSpan]]:
    """Each shift with its breaks, plus the gap to the next shift within a day. Sunday is not a window."""
    ordered = sorted(shift_windows)
    changeover_windows: list[TimeSpan] = []
    daily_gaps: list[TimeSpan] = []

    for window in ordered:
        clipped = window.span.clip(0, horizon_minutes)
        if clipped is not None:
            changeover_windows.append(clipped)

    for current, following in pairwise(ordered):
        is_consecutive_workday = (following.start_date - current.start_date).days <= 1
        if is_consecutive_workday and following.span.start >= current.span.end:
            gap = TimeSpan(current.span.end, following.span.start).clip(0, horizon_minutes)
            if gap is not None:
                changeover_windows.append(gap)
                daily_gaps.append(gap)
    return changeover_windows, daily_gaps


def _build_timeline_bands(
    horizon_minutes: int,
    work_spans: list[TimeSpan],
    break_spans: list[TimeSpan],
    daily_gaps: list[TimeSpan],
) -> tuple[Band, ...]:
    """Contiguous bands over the horizon. Minutes no shift claims are `closed`."""
    labeled_spans: list[tuple[int, int, BandKind]] = (
        [(span.start, span.end, "work") for span in work_spans]
        + [(span.start, span.end, "break") for span in break_spans]
        + [(span.start, span.end, "gap") for span in daily_gaps]
    )
    labeled_spans.sort()

    bands: list[Band] = []
    current_time = 0
    for start, end, kind in labeled_spans:
        if start > current_time:
            bands.append(Band(current_time, start, "closed"))
        if end > start:
            bands.append(Band(start, end, kind))
        current_time = max(current_time, end)
    if current_time < horizon_minutes:
        bands.append(Band(current_time, horizon_minutes, "closed"))
    return tuple(bands)


def _format_iso(horizon_start: datetime, time_zone: ZoneInfo, minute: int) -> str:
    return (horizon_start + timedelta(minutes=minute)).astimezone(time_zone).isoformat(timespec="seconds")


def _parse_clock_time(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def _to_horizon_minute(local: datetime, horizon_start: datetime) -> int:
    return int((local.astimezone(UTC) - horizon_start).total_seconds() // 60)


def _merge_overlapping_spans(spans: list[TimeSpan]) -> tuple[TimeSpan, ...]:
    """Join touching spans, so a slot that crosses the shared endpoint still fits one window."""
    merged: list[TimeSpan] = []
    for span in sorted(spans):
        if merged and span.start <= merged[-1].end:
            merged[-1] = TimeSpan(merged[-1].start, max(merged[-1].end, span.end))
        else:
            merged.append(span)
    return tuple(merged)
