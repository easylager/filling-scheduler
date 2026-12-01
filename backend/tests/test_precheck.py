import pytest

from filling.domain.errors import InfeasibleError
from filling.domain.precheck import refuse_if_demand_cannot_fit
from tests.support import sample_week


def test_product_without_a_line_names_the_product() -> None:
    from dataclasses import replace

    week = sample_week()
    broken = replace(
        week,
        products=week.products + ("U",),
        demand={**week.demand, "U": 10000},
    )
    with pytest.raises(InfeasibleError) as raised:
        refuse_if_demand_cannot_fit(broken)
    assert raised.value.code == "over_capacity"
    assert raised.value.details == [{"loc": ["demand", "U"], "msg": "no line can make this product"}]


def test_demand_above_one_line_names_both_quantities() -> None:
    from dataclasses import replace

    week = sample_week()
    quantity = 4320 * 114 + 1000
    broken = replace(week, demand={**week.demand, "G": quantity})
    with pytest.raises(InfeasibleError) as raised:
        refuse_if_demand_cannot_fit(broken)
    assert raised.value.code == "over_capacity"
    detail = raised.value.details
    assert detail is not None and len(detail) == 1
    assert detail[0]["loc"] == ["demand", "G"]
    assert str(detail[0]["msg"]).startswith(f"needs {quantity} units,")
