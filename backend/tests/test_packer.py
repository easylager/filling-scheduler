from filling.domain.model import Campaign, Changeover, Production, schedule_id
from filling.domain.output import to_document
from filling.solver.packer import place_campaigns
from filling.validation.validate import validate
from tests.factories import single_day


def test_a_break_splits_a_run_without_a_changeover() -> None:
    week = single_day(quantity=150, units_per_hour=60)
    packed = place_campaigns(week, {"L1": (Campaign("A", 150),)})
    slots = packed["L1"]
    assert [type(slot) for slot in slots] == [Production, Production]
    assert isinstance(slots[0], Production) and isinstance(slots[1], Production)
    assert slots[0].quantity + slots[1].quantity == 150
    assert slots[1].start > slots[0].end


def test_changeover_runs_into_the_break_without_idle() -> None:
    week = single_day(quantity=110, units_per_hour=60, second="B", second_quantity=10)
    packed = place_campaigns(week, {"L1": (Campaign("A", 110), Campaign("B", 10))})
    changeover = next(slot for slot in packed["L1"] if isinstance(slot, Changeover))
    assert changeover.duration_minutes == 30
    assert changeover.start == 110
    production = [slot for slot in packed["L1"] if isinstance(slot, Production) and slot.product == "B"]
    assert production[0].start == 180


def test_slow_rate_still_finishes() -> None:
    week = single_day(quantity=1, units_per_hour=30)
    packed = place_campaigns(week, {"L1": (Campaign("A", 1),)})
    slot = packed["L1"][0]
    assert isinstance(slot, Production)
    assert slot.quantity == 1
    assert slot.end - slot.start == 2
    document = to_document(week, packed, schedule_id(week)).model_dump(by_alias=True)
    errors, _ = validate(week, document)
    assert errors == []
