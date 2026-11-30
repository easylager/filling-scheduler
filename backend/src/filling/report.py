"""KPIs derived from a finished schedule. The UI renders this directly without recomputing calendars."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from filling.domain.model import Changeover, Slot, Week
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
) -> dict[str, object]:
    """Numbers the schedule page shows beside the Gantt.

    The changeover gap is the distance from the proved lower bound. It is null when the
    heuristic ran, because there is no bound and a zero would look like a proof. It is
    zero when the plan has no changeovers. Spare capacity means a working span still
    starts at or after the last production minute.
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
    if changeover_lower_bound is None:
        changeover_gap = None
    elif changeover_minutes == 0:
        changeover_gap = 0.0
    else:
        changeover_gap = (changeover_minutes - changeover_lower_bound) / changeover_minutes
    line_hours = {line: round(value, 2) for line, value in metrics["line_hours"].items()}
    return {
        "solverStatus": solver_stats.status if solver_stats else "HEURISTIC",
        "solverStatusStage2": solver_stats.status_stage2 if solver_stats else None,
        "changeoverMinutes": changeover_minutes,
        "changeoverLowerBound": changeover_lower_bound,
        "changeoverGap": changeover_gap,
        "changeoverCount": metrics["changeover_count"],
        "changeoverMinutesInWorkingTime": changeover_minutes_in_working_time,
        "changeoverMinutesInBreaksOrGaps": changeover_minutes_total - changeover_minutes_in_working_time,
        "productsSplitAcrossMultipleLines": metrics["products_split_across_multiple_lines"],
        "fragmentation": metrics["fragmentation"],
        "maxSimultaneousChangeovers": _peak_simultaneous_changeovers([(start, end) for _, start, end in changeovers]),
        "planEnd": metrics["plan_end"],
        "busiestLineHours": round(metrics["max_line_hours"], 2),
        "linesUsed": sum(1 for hours_on_line in line_hours.values() if hours_on_line > 0),
        "lineCount": len(week.lines),
        "lineHours": line_hours,
        "capacityMode": capacity_mode,
        "minCampaignRelaxed": bool(solver_stats and solver_stats.min_campaign_relaxed),
        "fallback": fallback,
        "solveSeconds": round(seconds, 2),
        "hasSpareCapacity": has_spare_capacity,
        "validation": {"ok": not errors, "errors": errors},
        "bands": [
            {"start": week.clock_time(band.start), "end": week.clock_time(band.end), "kind": band.kind}
            for band in week.calendar_bands
        ],
    }


def _changeover_minutes_inside_working_time(line_id: str, start: int, end: int, week: Week) -> int:
    """Minutes of this changeover that sit inside the line's working time. The rest falls in a break or a daily gap."""
    return sum(window.overlap_minutes(start, end) for window in week.line(line_id).working_time)


def _peak_simultaneous_changeovers(changeover_spans: list[tuple[int, int]]) -> int:
    """Peak number of changeovers open at the same minute.

    An end and a start on the same minute are not simultaneous: the end sorts first,
    so a handoff is not two crews at once.
    """
    events = [(start, 1) for start, _ in changeover_spans] + [(end, -1) for _, end in changeover_spans]
    events.sort()
    open_changeovers = 0
    peak = 0
    for _, change_in_open_count in events:
        open_changeovers += change_in_open_count
        peak = max(peak, open_changeovers)
    return peak
