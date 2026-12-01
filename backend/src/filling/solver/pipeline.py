"""Precheck, CP-SAT with a capacity ladder, then the heuristic if the search finds nothing."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from filling.domain.errors import InfeasibleError, NoSolutionError, ProvenInfeasibleError
from filling.domain.model import CampaignsByLine, Slot, Week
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
CAPACITY_SLACK_FOR_PACKER_BREAK = 0.01
CAPACITY_SLACK_FOR_RETRY = 0.03

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Attempt:
    name: str
    unused_working_time_fraction: float
    changeovers_may_use_breaks: bool
    min_campaign_minutes: int


def _ladder(min_campaign_minutes: int) -> tuple[Attempt, ...]:
    """Tried in order for one campaign floor.

    conservative — production and changeovers both fit in working minutes.
    optimistic — production fits in working minutes; changeovers may use breaks and gaps.
    slack — same as conservative, but a little working time is held back so a campaign
    can still land when the packer has to step around a break.
    """
    return (
        Attempt("conservative", 0.0, False, min_campaign_minutes),
        Attempt("optimistic", 0.0, True, min_campaign_minutes),
        Attempt("slack-1%", CAPACITY_SLACK_FOR_PACKER_BREAK, False, min_campaign_minutes),
        Attempt("slack-3%", CAPACITY_SLACK_FOR_RETRY, False, min_campaign_minutes),
    )


@dataclass(frozen=True, slots=True)
class PlannedWeek:
    slots: dict[str, tuple[Slot, ...]]
    report: dict[str, object]


@dataclass(frozen=True, slots=True)
class _Solved:
    assignment: CampaignsByLine
    stats: SolverStats | None
    capacity_mode: str
    fallback: str | None
    seconds: float


@dataclass(frozen=True, slots=True)
class _LadderResult:
    solved: _Solved | None


def plan_week(week: Week, *, time_limit_seconds: float = TIME_LIMIT_SECONDS) -> PlannedWeek:
    """Search, pack, and validate one week. A plan that packs but fails validation is a bug, not an infeasible file.

    The capacity ladder runs first. If nothing it finds fits the calendar, the heuristic assignment is packed instead.
    """
    refuse_if_demand_cannot_fit(week)
    started = time.perf_counter()
    ladder_result = assign_with_capacity_ladder(week, started + time_limit_seconds, started)
    solved = ladder_result.solved
    if solved is None:
        solved = _heuristic_assignment(
            week,
            started,
            "the optimized plan did not fit the calendar",
            "ladder exhausted",
            time_limit_failure=False,
        )
    schedule = {line_id: tuple(line_slots) for line_id, line_slots in place_campaigns(week, solved.assignment).items()}
    errors, metrics = validate_schedule(week, schedule)
    if errors:
        raise RuntimeError("packed plan failed validation: " + "; ".join(errors[:6]))
    report = summarize_schedule(
        week,
        schedule,
        solved.stats,
        capacity_mode=solved.capacity_mode,
        seconds=solved.seconds,
        fallback=solved.fallback,
        validated=(errors, metrics),
    )
    return PlannedWeek(schedule, report)


def assign_with_capacity_ladder(week: Week, deadline: float, started: float) -> _LadderResult:
    """Keep the 30-minute campaign floor until that ladder is proved infeasible, then lift it.

    A search that runs out of time, or that finds no incumbent, returns the heuristic
    assignment. Proof on the optimistic model after the floor is lifted raises.
    """
    for min_campaign_minutes in (MIN_CAMPAIGN_MINUTES, 0):
        solved, proved_impossible = _try_campaign_floor(
            week,
            min_campaign_minutes,
            deadline,
            started,
        )
        if solved is not None:
            return _LadderResult(solved)
        if proved_impossible and min_campaign_minutes == 0:
            raise InfeasibleError(PROVED_OVER_CAPACITY_MESSAGE, code="over_capacity")
    return _LadderResult(None)


def _try_campaign_floor(
    week: Week,
    min_campaign_minutes: int,
    deadline: float,
    started: float,
) -> tuple[_Solved | None, bool]:
    """One pass of the ladder at a fixed minimum campaign length.

    Time running out, or stage 1 finding no incumbent, returns the heuristic and does not
    prove the week impossible. Only the optimistic attempt, where changeovers may use
    breaks, can set that proof.
    """
    for attempt in _ladder(min_campaign_minutes):
        seconds_remaining = deadline - time.perf_counter()
        if seconds_remaining <= MIN_SEARCH_SECONDS:
            solved = _heuristic_assignment(
                week,
                started,
                "the search hit the time limit",
                f"{attempt.name} time budget",
                time_limit_failure=True,
            )
            return solved, False
        try:
            assignment, stats = assign_products_to_lines(
                week,
                time_limit=seconds_remaining,
                unused_working_time_fraction=attempt.unused_working_time_fraction,
                changeovers_may_use_breaks=attempt.changeovers_may_use_breaks,
                min_campaign_minutes=attempt.min_campaign_minutes,
            )
            elapsed_seconds = time.perf_counter() - started
            place_campaigns(week, assignment)
        except NoSolutionError as exc:
            logger.warning("%s: %s", attempt.name, exc)
            solved = _heuristic_assignment(
                week,
                started,
                "the search found no plan",
                f"{attempt.name} no solution",
                time_limit_failure=False,
            )
            return solved, False
        except ProvenInfeasibleError as exc:
            logger.warning("%s: %s", attempt.name, exc)
            if attempt.changeovers_may_use_breaks:
                return None, True
            continue
        except InfeasibleError as exc:
            logger.warning("%s: %s", attempt.name, exc)
            continue
        return (
            _Solved(assignment, stats, attempt.name, None, elapsed_seconds),
            False,
        )
    return None, False


def _heuristic_assignment(
    week: Week,
    started: float,
    fallback: str,
    attempt_name: str,
    *,
    time_limit_failure: bool,
) -> _Solved:
    """Pack the greedy assignment. If that also fails, return a plain refusal for the planner."""
    try:
        assignment = campaigns_when_search_fails(week)
        elapsed_seconds = time.perf_counter() - started
        place_campaigns(week, assignment)
    except InfeasibleError as exc:
        logger.warning("%s: %s", attempt_name, exc)
        message = NO_PLAN_TIME if time_limit_failure else NO_PLAN_CALENDAR
        raise InfeasibleError(message, code="no_plan") from None
    return _Solved(assignment, None, "heuristic", fallback, elapsed_seconds)
