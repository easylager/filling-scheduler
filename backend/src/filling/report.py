"""KPIs derived from a finished schedule, so the UI never recomputes the calendar."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from filling.domain.model import Changeover, Slot, Week
from filling.domain.output import CalendarBand, ScheduleReport, ValidationBlock
from filling.solver.cpsat import SolverStats
from filling.validation.validate import ValidationMetrics, validate_schedule


def summarize_schedule(
    week: Week,
    slots: Mapping[str, Sequence[Slot]],
    solver_stats: SolverStats | None,
    *,
    capacity_mode: str,
    seconds: float,
    fallback: str | None,
    validated: tuple[list[str], ValidationMetrics] | None = None,
) -> ScheduleReport:
    """The report shown beside the Gantt.

    The changeover gap is null after the heuristic: it has no lower bound, and a zero would read as a proof.
    """
    errors, metrics = validated if validated is not None else validate_schedule(week, slots)
    changeovers = [
        (line, slot.start, slot.end)
        for line, line_slots in slots.items()
        for slot in line_slots
        if isinstance(slot, Changeover)
    ]
    changeover_minutes_in_working_time = sum(
        _changeover_minutes_inside_working_time(line, start, end, week) for line, start, end in changeovers
    )
    changeover_minutes_total = sum(end - start for _, start, end in changeovers)
    plan_end_minute = metrics["plan_end_minute"]
    has_spare_capacity = plan_end_minute is not None and any(
        span.start >= plan_end_minute for line in week.lines for span in line.working_time
    )
    changeover_lower_bound = solver_stats.changeover_bound if solver_stats is not None else None
    changeover_minutes = metrics["changeover_minutes"]
    changeover_gap: float | None
    if changeover_lower_bound is None:
        changeover_gap = None
    elif changeover_minutes == 0:
        changeover_gap = 0.0
    else:
        changeover_gap = (changeover_minutes - changeover_lower_bound) / changeover_minutes
    line_hours = {line: round(value, 2) for line, value in metrics["line_hours"].items()}
    return ScheduleReport(
        solver_status=solver_stats.status if solver_stats else "HEURISTIC",
        solver_status_stage2=solver_stats.status_stage2 if solver_stats else None,
        changeover_minutes=changeover_minutes,
        changeover_lower_bound=changeover_lower_bound,
        changeover_gap=changeover_gap,
        changeover_count=metrics["changeover_count"],
        changeover_minutes_in_working_time=changeover_minutes_in_working_time,
        changeover_minutes_in_breaks_or_gaps=changeover_minutes_total - changeover_minutes_in_working_time,
        products_split_across_multiple_lines=metrics["products_split_across_multiple_lines"],
        fragmentation=metrics["fragmentation"],
        max_simultaneous_changeovers=_peak_simultaneous_changeovers([(start, end) for _, start, end in changeovers]),
        plan_end=metrics["plan_end"],
        busiest_line_hours=round(metrics["max_line_hours"], 2),
        lines_used=sum(1 for hours_on_line in line_hours.values() if hours_on_line > 0),
        line_count=len(week.lines),
        line_hours=line_hours,
        capacity_mode=capacity_mode,
        min_campaign_relaxed=bool(solver_stats and solver_stats.min_campaign_relaxed),
        fallback=fallback,
        solve_seconds=round(seconds, 2),
        has_spare_capacity=has_spare_capacity,
        validation=ValidationBlock(ok=not errors, errors=errors),
        bands=[
            CalendarBand(start=week.clock_time(band.start), end=week.clock_time(band.end), kind=band.kind)
            for band in week.calendar_bands
        ],
    )


def _changeover_minutes_inside_working_time(line_id: str, start: int, end: int, week: Week) -> int:
    return sum(window.overlap_minutes(start, end) for window in week.line(line_id).working_time)


def _peak_simultaneous_changeovers(changeover_spans: list[tuple[int, int]]) -> int:
    """Peak number of changeovers open at the same minute.

    An end sorts before a start on the same minute, so a handoff does not count as two crews at once.
    """
    events = [(start, 1) for start, _ in changeover_spans] + [(end, -1) for _, end in changeover_spans]
    events.sort()
    open_changeovers = 0
    peak = 0
    for _, change_in_open_count in events:
        open_changeovers += change_in_open_count
        peak = max(peak, open_changeovers)
    return peak
