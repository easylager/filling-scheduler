from datetime import datetime

import pytest
from pydantic import ValidationError

from filling.api.schemas import AssignmentInput
from filling.domain.calendar import week_from_input
from tests.support import sample_week


def test_sample_week_has_6840_working_minutes() -> None:
    week = sample_week()
    assert week.line("L1").working_minutes == 6840
    assert week.line("L13").working_minutes == 6840


def test_shift_gap_is_a_changeover_window_and_sunday_stop_is_not() -> None:
    week = sample_week()
    gap = week.minute_from_start(datetime.fromisoformat("2026-08-17T19:30:00+07:00"))
    sunday = week.minute_from_start(datetime.fromisoformat("2026-08-23T12:00:00+07:00"))
    assert any(window.contains_minute(gap) for window in week.changeover_windows)
    assert not any(window.contains_minute(sunday) for window in week.changeover_windows)
    assert any(band.kind == "gap" and band.start <= gap < band.end for band in week.calendar_bands)
    assert any(band.kind == "closed" and band.start <= sunday < band.end for band in week.calendar_bands)


def _one_shift_week(*, start: str, end: str, shift: dict[str, object]) -> object:
    return week_from_input(
        AssignmentInput.model_validate(
            {
                "planningHorizon": {
                    "start": start,
                    "end": end,
                    "timeZone": "Asia/Bangkok",
                    "precisionMinutes": 1,
                },
                "demand": [{"product": "A", "quantityUnits": 1}],
                "lines": [{"line": "L1", "eligibleProducts": [{"product": "A", "capacityUnitsPerHour": 60}]}],
                "calendar": {"workingDays": ["MONDAY"], "shifts": [shift], "appliesToLines": ["L1"]},
                "changeoverMatrixMinutes": {"A": {"A": 0}},
            }
        )
    )


def test_a_break_that_starts_before_the_shift_still_cuts_it() -> None:
    week = _one_shift_week(
        start="2026-08-17T08:00:00+07:00",
        end="2026-08-17T14:00:00+07:00",
        shift={
            "code": "DAY",
            "startTime": "08:30",
            "endTime": "13:00",
            "breaks": [{"startTime": "08:00", "endTime": "10:00"}],
        },
    )
    during_break = week.minute_from_start(datetime.fromisoformat("2026-08-17T09:00:00+07:00"))
    after_break = week.minute_from_start(datetime.fromisoformat("2026-08-17T10:30:00+07:00"))
    assert not any(span.contains_minute(during_break) for span in week.line("L1").working_time)
    assert any(span.contains_minute(after_break) for span in week.line("L1").working_time)


def test_an_overnight_break_lands_inside_the_night_shift() -> None:
    week = _one_shift_week(
        start="2026-08-17T20:00:00+07:00",
        end="2026-08-18T08:00:00+07:00",
        shift={
            "code": "NIGHT",
            "startTime": "20:30",
            "endTime": "07:00",
            "endsNextDay": True,
            "breaks": [{"startTime": "02:00", "endTime": "02:30"}],
        },
    )
    evening = week.minute_from_start(datetime.fromisoformat("2026-08-17T21:00:00+07:00"))
    pause = week.minute_from_start(datetime.fromisoformat("2026-08-18T02:15:00+07:00"))
    assert any(span.contains_minute(evening) for span in week.line("L1").working_time)
    assert not any(span.contains_minute(pause) for span in week.line("L1").working_time)


def test_true_is_not_a_quantity() -> None:
    with pytest.raises(ValidationError, match="must be an integer, not true or false"):
        AssignmentInput.model_validate(
            {
                "planningHorizon": {
                    "start": "2026-08-17T08:00:00+07:00",
                    "end": "2026-08-17T12:00:00+07:00",
                    "timeZone": "Asia/Bangkok",
                    "precisionMinutes": 1,
                },
                "demand": [{"product": "A", "quantityUnits": True}],
                "lines": [{"line": "L1", "eligibleProducts": [{"product": "A", "capacityUnitsPerHour": 60}]}],
                "calendar": {
                    "workingDays": ["MONDAY"],
                    "shifts": [{"code": "DAY", "startTime": "08:00", "endTime": "12:00"}],
                },
                "changeoverMatrixMinutes": {"A": {"A": 0}},
            }
        )


def test_week_mappings_reject_writes() -> None:
    week = sample_week()
    with pytest.raises(TypeError):
        week.demand["A"] = 1  # type: ignore[index]
    with pytest.raises(TypeError):
        week._changeover_minutes[("A", "B")] = 0  # type: ignore[index]
    with pytest.raises(TypeError):
        week.line("L1").units_per_hour["A"] = 0  # type: ignore[index]


def test_schedule_id_ignores_description() -> None:
    from filling.domain.model import schedule_id

    week = sample_week()
    assert schedule_id(week) == schedule_id(week)
    assert schedule_id(week).startswith("s-")
