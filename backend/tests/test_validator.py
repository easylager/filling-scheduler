from filling.domain.model import Campaign, schedule_id
from filling.domain.output import to_document
from filling.solver.packer import place_campaigns
from filling.validation.validate import validate
from tests.factories import single_day


def _document() -> tuple[object, dict[str, object]]:
    week = single_day(quantity=60, units_per_hour=60)
    packed = place_campaigns(week, {"L1": (Campaign("A", 60),)})
    return week, to_document(week, packed, schedule_id(week)).model_dump(by_alias=True)


def test_a_legal_run_passes() -> None:
    week, document = _document()
    errors, _ = validate(week, document)
    assert errors == []


def test_dropped_changeover_is_caught() -> None:
    week = single_day(quantity=30, units_per_hour=60, second="B", second_quantity=30)
    packed = place_campaigns(week, {"L1": (Campaign("A", 30), Campaign("B", 30))})
    document = to_document(week, packed, schedule_id(week)).model_dump(by_alias=True)
    lines = document["lines"]
    assert isinstance(lines, list)
    slots = lines[0]["slots"]
    assert isinstance(slots, list)
    lines[0]["slots"] = [slot for slot in slots if slot["type"] != "changeover"]
    errors, _ = validate(week, document)
    assert any("missing changeover" in error for error in errors)


def test_extra_unit_is_caught() -> None:
    week, document = _document()
    lines = document["lines"]
    assert isinstance(lines, list)
    slots = lines[0]["slots"]
    assert isinstance(slots, list)
    slots[0]["quantityUnits"] = int(slots[0]["quantityUnits"]) + 1
    errors, _ = validate(week, document)
    assert any("capacity exceeded" in error or "produced" in error for error in errors)


def test_a_product_split_only_by_lunch_is_one_run() -> None:
    week = single_day(quantity=150, units_per_hour=60)
    packed = place_campaigns(week, {"L1": (Campaign("A", 150),)})
    document = to_document(week, packed, schedule_id(week)).model_dump(by_alias=True)
    errors, metrics = validate(week, document)
    assert errors == []
    assert metrics["fragmentation"] == 0


def test_non_adjacent_runs_are_rejected() -> None:
    week = single_day(quantity=40, units_per_hour=60, second="B", second_quantity=20)
    packed = place_campaigns(week, {"L1": (Campaign("A", 20), Campaign("B", 20), Campaign("A", 20))})
    document = to_document(week, packed, schedule_id(week)).model_dump(by_alias=True)
    errors, metrics = validate(week, document)
    assert "L1: product A appears in two non-adjacent runs" in errors
    assert metrics["fragmentation"] == 1


def test_production_inside_a_break_is_caught() -> None:
    week, document = _document()
    lines = document["lines"]
    assert isinstance(lines, list)
    slots = lines[0]["slots"]
    assert isinstance(slots, list)
    slots[0]["start"] = "2026-08-17T10:00:00+07:00"
    slots[0]["end"] = "2026-08-17T10:30:00+07:00"
    errors, _ = validate(week, document)
    assert any("outside working time" in error for error in errors)
