# A validator beside the solver

## Context

I do not grade a plan by the search that built it. The check reads the finished slots: demand, eligibility, working time, capacity, changeover duration and windows, overlaps, offsets, the summary, and fragmented runs.

## Decision

Two non-adjacent runs of one product on a line are an error. A break between two slots of that product is one run. test_validator.py and POST /api/validate use this check, and a plan the pipeline just packed that fails it is a bug, not a 422.

## Consequences

The validator reads the same Week that domain/calendar.py built, so a bug in that expansion would not be caught by it. Calendar expansion is covered by test_sample_week_has_6840_working_minutes, test_shift_gap_is_a_changeover_window_and_sunday_stop_is_not, test_a_break_that_starts_before_the_shift_still_cuts_it, and test_an_overnight_break_lands_inside_the_night_shift.
