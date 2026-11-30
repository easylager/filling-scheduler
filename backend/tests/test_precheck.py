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
    with pytest.raises(InfeasibleError, match="product U: no eligible line"):
        refuse_if_demand_cannot_fit(broken)


def test_demand_above_one_line_names_both_quantities() -> None:
    from dataclasses import replace

    week = sample_week()
    broken = replace(week, demand={**week.demand, "G": 4320 * 114 + 1000})
    with pytest.raises(InfeasibleError, match=r"product G: demand \d+ > max producible \d+"):
        refuse_if_demand_cannot_fit(broken)
