"""Precheck, CP-SAT with a capacity ladder, then the heuristic if the search finds nothing."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from filling.domain.errors import InfeasibleError, NoSolutionError, ProvenInfeasibleError
from filling.domain.model import CampaignsByLine, Slot, Week
from filling.domain.output import ScheduleReport
from filling.domain.precheck import refuse_if_demand_cannot_fit
from filling.report import summarize_schedule
from filling.solver.cpsat import MIN_CAMPAIGN_MINUTES, MIN_SEARCH_SECONDS, SolverStats, assign_products_to_lines
from filling.solver.heuristic import campaigns_when_search_fails
from filling.solver.packer import place_campaigns
from filling.validation.validate import validate_schedule

TIME_LIMIT_SECONDS = 30.0
NO_PLAN_CALENDAR = (
    "No schedule fits this calendar. Changeovers start as soon as a run ends, so they use working time. "
    "Add working time or reduce demand."
)
NO_PLAN_TIME = "No schedule was found within the 30-second limit."
PROVED_OVER_CAPACITY_MESSAGE = (
    "Demand and changeovers do not fit the working time of the lines, even with changeovers in breaks and "
    "shift gaps. Reduce demand or add working time."
)
FALLBACK_TIME_LIMIT = "the search hit the time limit"
FALLBACK_NO_INCUMBENT = "the search found no plan"
FALLBACK_NOT_PACKED = "the optimized plan did not fit the calendar"
CAPACITY_SLACK_FOR_PACKER_BREAK = 0.01
CAPACITY_SLACK_FOR_RETRY = 0.03

logger = logging.getLogger(__name__)

type LineSlots = dict[str, tuple[Slot, ...]]


@dataclass(frozen=True, slots=True)
class Attempt:
    name: str
    unused_working_time_fraction: float
    changeovers_may_use_breaks: bool
    min_campaign_minutes: int


@dataclass(frozen=True, slots=True)
class PlannedWeek:
    slots: LineSlots
    report: ScheduleReport


@dataclass(frozen=True, slots=True)
class _Packed:
    """A plan already placed on the calendar, and where it came from."""

    slots: LineSlots
    stats: SolverStats | None
    capacity_mode: str
    fallback: str | None
    seconds: float


class _SearchStopped(Exception):
    """The search ran out of time or stopped without a plan, so the heuristic takes over."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _ladder(min_campaign_minutes: int) -> tuple[Attempt, ...]:
    """Capacity models tried in order for one campaign floor.

    conservative: production and changeovers both fit in working minutes.
    optimistic: changeovers may also use breaks and gaps. Only this model can prove the week impossible.
    slack: conservative with some working time held back, for when the packer steps around a break.
    """
    return (
        Attempt("conservative", 0.0, False, min_campaign_minutes),
        Attempt("optimistic", 0.0, True, min_campaign_minutes),
        Attempt("slack-1%", CAPACITY_SLACK_FOR_PACKER_BREAK, False, min_campaign_minutes),
        Attempt("slack-3%", CAPACITY_SLACK_FOR_RETRY, False, min_campaign_minutes),
    )


def plan_week(week: Week, *, time_limit_seconds: float = TIME_LIMIT_SECONDS) -> PlannedWeek:
    """Search, pack, and validate one week. A packed plan that fails validation is a bug, not a bad file."""
    refuse_if_demand_cannot_fit(week)
    started = time.perf_counter()
    try:
        packed = _search_capacity_ladder(week, started=started, deadline=started + time_limit_seconds)
        fallback, refusal = FALLBACK_NOT_PACKED, NO_PLAN_CALENDAR
    except _SearchStopped as stopped:
        packed = None
        fallback, refusal = stopped.reason, NO_PLAN_TIME
    if packed is None:
        packed = _pack_heuristic(week, started=started, fallback=fallback, refusal=refusal)

    errors, metrics = validate_schedule(week, packed.slots)
    if errors:
        raise RuntimeError("packed plan failed validation: " + "; ".join(errors[:6]))
    report = summarize_schedule(
        week,
        packed.slots,
        packed.stats,
        capacity_mode=packed.capacity_mode,
        seconds=packed.seconds,
        fallback=packed.fallback,
        validated=(errors, metrics),
    )
    return PlannedWeek(packed.slots, report)


def _search_capacity_ladder(week: Week, *, started: float, deadline: float) -> _Packed | None:
    """The first CP-SAT plan that packs, or None when no attempt packs.

    The 30-minute campaign floor is lifted only after the optimistic model proves it impossible.
    The same proof with no floor means the week cannot be scheduled at all.
    """
    for min_campaign_minutes in (MIN_CAMPAIGN_MINUTES, 0):
        for attempt in _ladder(min_campaign_minutes):
            try:
                return _solve_and_pack(week, attempt, started=started, deadline=deadline)
            except ProvenInfeasibleError as exc:
                logger.warning("%s: %s", attempt.name, exc)
                if not attempt.changeovers_may_use_breaks:
                    continue
                if min_campaign_minutes == 0:
                    raise InfeasibleError(PROVED_OVER_CAPACITY_MESSAGE, code="over_capacity") from None
                break
            except InfeasibleError as exc:
                logger.warning("%s: %s", attempt.name, exc)
    return None


def _solve_and_pack(week: Week, attempt: Attempt, *, started: float, deadline: float) -> _Packed:
    """One CP-SAT attempt, placed on the calendar. The packer raises InfeasibleError when the plan does not fit."""
    seconds_remaining = deadline - time.perf_counter()
    if seconds_remaining <= MIN_SEARCH_SECONDS:
        raise _SearchStopped(FALLBACK_TIME_LIMIT)
    try:
        campaigns, stats = assign_products_to_lines(
            week,
            time_limit=seconds_remaining,
            unused_working_time_fraction=attempt.unused_working_time_fraction,
            changeovers_may_use_breaks=attempt.changeovers_may_use_breaks,
            min_campaign_minutes=attempt.min_campaign_minutes,
        )
    except NoSolutionError as exc:
        logger.warning("%s: %s", attempt.name, exc)
        raise _SearchStopped(FALLBACK_NO_INCUMBENT) from exc
    seconds = time.perf_counter() - started
    return _Packed(_place(week, campaigns), stats, attempt.name, None, seconds)


def _pack_heuristic(week: Week, *, started: float, fallback: str, refusal: str) -> _Packed:
    """The greedy plan, placed on the calendar. When that fails too, the planner gets `refusal`."""
    try:
        campaigns = campaigns_when_search_fails(week)
        seconds = time.perf_counter() - started
        slots = _place(week, campaigns)
    except InfeasibleError as exc:
        logger.warning("heuristic after %s: %s", fallback, exc)
        raise InfeasibleError(refusal, code="no_plan") from None
    return _Packed(slots, None, "heuristic", fallback, seconds)


def _place(week: Week, campaigns: CampaignsByLine) -> LineSlots:
    return {line_id: tuple(line_slots) for line_id, line_slots in place_campaigns(week, campaigns).items()}
