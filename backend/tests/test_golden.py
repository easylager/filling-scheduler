from filling.domain.model import schedule_id, to_document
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
    assert report["solverStatus"] == "OPTIMAL"
    assert report["solverStatusStage2"] == "OPTIMAL"
    assert report["changeoverMinutes"] == 210
    assert report["changeoverLowerBound"] == 210
    assert report["changeoverGap"] == 0
    assert report["productsSplitAcrossMultipleLines"] == 0
    assert report["fragmentation"] == 0
    assert report["changeoverMinutesInWorkingTime"] + report["changeoverMinutesInBreaksOrGaps"] == 210
    assert report["maxSimultaneousChangeovers"] <= 3
    assert report["busiestLineHours"] == 19.52
    assert report["planEnd"] == "2026-08-18T09:31:00+07:00"
    assert report["linesUsed"] == 13
    assert report["capacityMode"] == "conservative"
    assert report["minCampaignRelaxed"] is False
    assert report["validation"] == {"ok": True, "errors": []}


def test_heuristic_on_the_sample_costs_300() -> None:
    week = sample_week()
    slots = place_campaigns(week, campaigns_when_search_fails(week))
    document = to_document(week, slots, schedule_id(week))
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
    assert report["changeoverGap"] is None
    assert report["changeoverLowerBound"] is None
    assert report["solverStatus"] == "HEURISTIC"
