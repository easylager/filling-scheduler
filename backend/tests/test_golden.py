from filling.domain.model import schedule_id
from filling.domain.output import ValidationBlock, to_document
from filling.report import summarize_schedule
from filling.solver.heuristic import campaigns_when_search_fails
from filling.solver.packer import place_campaigns
from filling.solver.pipeline import plan_week
from filling.validation.validate import validate
from tests.support import sample_week


def test_sample_schedule_is_the_proved_210_minute_plan() -> None:
    week = sample_week()
    solved = plan_week(week)
    report = solved.report
    assert report.solver_status == "OPTIMAL"
    assert report.solver_status_stage2 == "OPTIMAL"
    assert report.changeover_minutes == 210
    assert report.changeover_lower_bound == 210
    assert report.changeover_gap == 0
    assert report.products_split_across_multiple_lines == 0
    assert report.fragmentation == 0
    assert report.changeover_minutes_in_working_time + report.changeover_minutes_in_breaks_or_gaps == 210
    assert report.max_simultaneous_changeovers <= 3
    assert report.busiest_line_hours == 19.52
    assert report.plan_end == "2026-08-18T09:31:00+07:00"
    assert report.lines_used == 13
    assert report.capacity_mode == "conservative"
    assert report.min_campaign_relaxed is False
    assert report.validation == ValidationBlock(ok=True, errors=[])


def test_heuristic_on_the_sample_costs_300() -> None:
    week = sample_week()
    slots = place_campaigns(week, campaigns_when_search_fails(week))
    document = to_document(week, slots, schedule_id(week)).model_dump(by_alias=True)
    errors, metrics = validate(week, document)
    assert errors == []
    assert metrics["changeover_minutes"] == 300
    assert metrics["products_split_across_multiple_lines"] == 0
    report = summarize_schedule(
        week,
        slots,
        None,
        capacity_mode="heuristic",
        seconds=0.0,
        fallback="the search hit the time limit",
    )
    assert report.changeover_gap is None
    assert report.changeover_lower_bound is None
    assert report.solver_status == "HEURISTIC"
